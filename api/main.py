"""Conta Certa API — thin FastAPI wrapper over core. Run: uvicorn api.main:app --port 8000"""
from __future__ import annotations

import asyncio
import logging
import multiprocessing as mp
import os
import sys
import tempfile
import time
from collections import OrderedDict
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.extract import llm_enabled  # noqa: E402
from core.logsetup import setup_logging  # noqa: E402
from core.models import ReconciliationResult  # noqa: E402
from core.pipeline import DEFAULT_RATES, InputError, reconcile, reconcile_demo  # noqa: E402
from core.rates import load_rates  # noqa: E402
from core.report import discrepancies_csv  # noqa: E402

setup_logging()
log = logging.getLogger("contacerta.api")

MAX_FILE_BYTES = 10 * 1024 * 1024
MAX_REQUEST_BYTES = int(os.environ.get("CC_MAX_REQUEST_MB", "20")) * 1024 * 1024
MAX_STATEMENTS = 30
MAX_CONCURRENT_RUNS = int(os.environ.get("CC_MAX_CONCURRENT_RUNS", "4"))
RUN_TIMEOUT_S = 60
ALLOWED_EXT = (".pdf", ".xlsx", ".xlsm", ".csv")
VERSION = "1.0.0"

_PROD = os.environ.get("CC_ENV", "").lower() == "production"
app = FastAPI(title="Conta Certa API", version=VERSION,
              description="Reconcilia extratos de comissões das seguradoras com os recibos cobrados.",
              docs_url=None if _PROD else "/docs", redoc_url=None, openapi_url=None if _PROD else "/openapi.json")
# No CORS middleware on purpose: the Streamlit app calls the API server-side, browsers never need cross-origin access.
_RUN_SLOTS = asyncio.Semaphore(MAX_CONCURRENT_RUNS)


class _TooLarge(Exception):
    pass


class BodySizeLimit:
    """Pure-ASGI guard: rejects requests whose body exceeds MAX_REQUEST_BYTES, by Content-Length up front or by
    counting streamed chunks (chunked uploads), before anything is spooled to disk."""

    def __init__(self, app_):
        self.app = app_

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        limit = MAX_REQUEST_BYTES
        for k, v in scope.get("headers", []):
            if k == b"content-length" and v.isdigit() and int(v) > limit:
                return await _send_413(send)
        seen = 0
        started = False

        async def recv():
            nonlocal seen
            msg = await receive()
            if msg["type"] == "http.request":
                seen += len(msg.get("body", b""))
                if seen > limit:
                    raise _TooLarge()
            return msg

        async def snd(msg):
            nonlocal started
            if msg["type"] == "http.response.start":
                started = True
            await send(msg)

        try:
            await self.app(scope, recv, snd)
        except _TooLarge:
            if not started:
                await _send_413(send)


async def _send_413(send):
    body = ('{"detail":"Pedido demasiado grande (máximo %d MB no total, 10 MB por ficheiro)."}'
            % (MAX_REQUEST_BYTES // (1024 * 1024))).encode()
    await send({"type": "http.response.start", "status": 413,
                "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(body)).encode())]})
    await send({"type": "http.response.body", "body": body})


app.add_middleware(BodySizeLimit)


@app.exception_handler(RequestValidationError)
async def _validation_error(request: Request, exc: RequestValidationError):
    """Never echo request content (it may contain client data) — only field locations and messages."""
    detail = [{"loc": [str(x) for x in e.get("loc", [])], "msg": e.get("msg", ""), "type": e.get("type", "")}
              for e in exc.errors()]
    return JSONResponse({"detail": detail}, status_code=422)

_RUNS: "OrderedDict[str, ReconciliationResult]" = OrderedDict()
_RUNS_MAX = 50


def _remember(res: ReconciliationResult) -> None:
    _RUNS[res.run_id] = res
    _RUNS.move_to_end(res.run_id)
    while len(_RUNS) > _RUNS_MAX:
        _RUNS.popitem(last=False)


@app.middleware("http")
async def access_log(request: Request, call_next):
    t = time.perf_counter()
    try:
        resp = await call_next(request)
    except _TooLarge:
        raise
    except Exception as e:
        log.error("unhandled error on %s %s: %s", request.method, request.url.path, type(e).__name__)
        return JSONResponse({"detail": "Erro interno. Tente novamente ou use os dados de demonstração."}, 500)
    log.info("%s %s -> %s (%.0f ms)", request.method, request.url.path, resp.status_code, (time.perf_counter() - t) * 1000)
    return resp


@app.get("/health")
def health():
    return {"status": "ok", "version": VERSION, "llm_enabled": llm_enabled(), "rates_file": DEFAULT_RATES.exists()}


async def _read_limited(f: UploadFile) -> bytes:
    data = await f.read(MAX_FILE_BYTES + 1)
    await f.close()
    return data


def _safe_name(name: Optional[str]) -> str:
    return Path(name or "ficheiro").name[:120] or "ficheiro"


def _child(conn, fn, args):
    try:
        res = fn(*args)
        conn.send(("ok", res.model_dump(mode="json")))
    except InputError as e:
        conn.send(("input", str(e)))
    except Exception as e:  # noqa: BLE001
        conn.send(("err", type(e).__name__))
    finally:
        conn.close()


def _run_killable(fn, args, timeout: float):
    """Run fn in a forked child process so a timeout really stops the work (threads can't be killed).
    Falls back to in-thread execution where fork is unavailable."""
    try:
        ctx = mp.get_context("fork")
    except ValueError:  # pragma: no cover - non-POSIX
        return ("ok", fn(*args).model_dump(mode="json"))
    parent, child = ctx.Pipe(duplex=False)
    p = ctx.Process(target=_child, args=(child, fn, args), daemon=True)
    p.start()
    child.close()
    try:
        if parent.poll(timeout):
            return parent.recv()
        return ("timeout", None)
    finally:
        if p.is_alive():
            p.kill()
        p.join(1)
        parent.close()


async def _run(fn, *args) -> ReconciliationResult:
    async with _RUN_SLOTS:
        status, payload = await asyncio.to_thread(_run_killable, fn, args, RUN_TIMEOUT_S)
    if status == "timeout":
        raise HTTPException(504, f"Processamento excedeu {RUN_TIMEOUT_S}s e foi cancelado. Tente com menos ficheiros.")
    if status == "input":
        raise HTTPException(422, payload)
    if status == "err":
        log.error("reconciliation failed: %s", payload)
        raise HTTPException(500, "Erro interno ao processar. Tente novamente ou use os dados de demonstração.")
    return ReconciliationResult.model_validate(payload)


@app.post("/reconcile", response_model=ReconciliationResult)
async def reconcile_endpoint(statements: list[UploadFile] = File(...), receipts: UploadFile = File(...),
                             rates: Optional[UploadFile] = File(None), allow_llm: bool = Form(False)):
    """allow_llm: explicit per-request opt-in to the LLM extractor (only used if ANTHROPIC_API_KEY is set and the
    deterministic parsers fail). Default False: no data leaves the server."""
    if len(statements) > MAX_STATEMENTS:
        raise HTTPException(413, f"Máximo de {MAX_STATEMENTS} extratos por pedido.")
    pre_warnings: list[str] = []
    rec_name = _safe_name(receipts.filename)
    rec_bytes = await _read_limited(receipts)
    if len(rec_bytes) > MAX_FILE_BYTES:
        raise HTTPException(413, f"{rec_name}: ficheiro de recibos excede 10 MB.")
    if not rec_bytes:
        raise HTTPException(422, f"{rec_name}: ficheiro de recibos vazio.")
    rate_table = None
    if rates is not None and rates.filename:
        raw = await _read_limited(rates)
        try:
            if len(raw) > MAX_FILE_BYTES:
                raise ValueError("too big")
            rate_table = load_rates(raw)
            if len(rate_table) == 0:
                raise ValueError("empty")
        except Exception:
            pre_warnings.append(f"{_safe_name(rates.filename)}: tabela de taxas inválida — usadas as taxas por defeito.")
            rate_table = None
    if rate_table is None:
        rate_table = load_rates(DEFAULT_RATES)

    # Files are written to a private temp dir for the duration of the run and deleted afterwards.
    with tempfile.TemporaryDirectory(prefix="contacerta_") as tmp:
        tmpdir = Path(tmp)
        stm_paths: list[Path] = []
        for i, f in enumerate(statements):
            name = _safe_name(f.filename)
            data = await _read_limited(f)
            if len(data) > MAX_FILE_BYTES:
                pre_warnings.append(f"{name}: ficheiro excede 10 MB e foi ignorado.")
                continue
            if not name.lower().endswith(ALLOWED_EXT):
                pre_warnings.append(f"{name}: tipo de ficheiro não suportado (use PDF, XLSX ou CSV); ignorado.")
                continue
            p = tmpdir / f"{i:02d}_{name}"
            p.write_bytes(data)
            stm_paths.append(p)
        rec_path = tmpdir / f"recibos_{rec_name}"
        rec_path.write_bytes(rec_bytes)

        stm = [(p.name.split("_", 1)[1], p.read_bytes()) for p in stm_paths]
        res = await _run(reconcile, stm, (rec_name, rec_path.read_bytes()), rate_table, bool(allow_llm))
    res.warnings = pre_warnings + res.warnings
    _remember(res)
    return res


@app.post("/reconcile/demo", response_model=ReconciliationResult)
async def reconcile_demo_endpoint():
    res = await _run(reconcile_demo)
    _remember(res)
    return res


@app.get("/export/{run_id}.csv")
def export_csv(run_id: str):
    res = _RUNS.get(run_id)
    if res is None:
        raise HTTPException(404, "Execução não encontrada (expirou ou o servidor reiniciou). Volte a processar.")
    body = discrepancies_csv(res.discrepancies).encode("utf-8-sig")
    return Response(body, media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="conta_certa_{res.period}_{run_id}.csv"'})
