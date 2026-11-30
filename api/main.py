"""Right Account API — thin FastAPI wrapper over core. Run: uvicorn api.main:app --port 8000"""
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
from core.llm import PROVIDERS, LLMConfig  # noqa: E402
from core.logsetup import setup_logging  # noqa: E402
from core.models import ReconciliationResult  # noqa: E402
from core.pipeline import DEFAULT_RATES, InputError, reconcile, reconcile_demo  # noqa: E402
from core.rates import load_rates  # noqa: E402
from core.report import discrepancies_csv  # noqa: E402
from core import churn as churn_mod, crosssell as crosssell_mod  # noqa: E402
from connectors.email_inbox import message_from_raw  # noqa: E402

setup_logging()
log = logging.getLogger("rightaccount.api")

MAX_FILE_BYTES = 10 * 1024 * 1024
MAX_REQUEST_BYTES = int(os.environ.get("CC_MAX_REQUEST_MB", "20")) * 1024 * 1024
MAX_STATEMENTS = 30
MAX_CONCURRENT_RUNS = int(os.environ.get("CC_MAX_CONCURRENT_RUNS", "4"))
RUN_TIMEOUT_S = 60
ALLOWED_EXT = (".pdf", ".xlsx", ".xlsm", ".csv")
VERSION = "1.0.0"

_PROD = os.environ.get("CC_ENV", "").lower() == "production"
app = FastAPI(title="Right Account API", version=VERSION,
              description="Reconcilia extratos de comissões das seguradoras com os recibos cobrados.",
              docs_url=None if _PROD else "/docs", redoc_url=None, openapi_url=None if _PROD else "/openapi.json")
# No CORS middleware on purpose: the Streamlit app calls the API server-side, browsers never need cross-origin access.
_RUN_SLOTS = asyncio.Semaphore(MAX_CONCURRENT_RUNS)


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
        over = False
        replaced = False

        async def recv():
            nonlocal seen, over
            if over:
                return {"type": "http.request", "body": b"", "more_body": False}
            msg = await receive()
            if msg["type"] == "http.request":
                seen += len(msg.get("body", b""))
                if seen > limit:
                    # end the stream here (nothing more is read or spooled); the response is replaced by a 413
                    over = True
                    return {"type": "http.request", "body": b"", "more_body": False}
            return msg

        async def snd(msg):
            nonlocal replaced
            if over:
                if not replaced:
                    replaced = True
                    await _send_413(send)
                return
            await send(msg)

        await self.app(scope, recv, snd)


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


def _pick_ctx():
    """never fork() the threaded server (a child can inherit a held lock and deadlock).
    forkserver (Linux) forks from a clean single-threaded server process with core preloaded; spawn elsewhere
    (macOS/Windows default). Job callables must be module-level (picklable)."""
    methods = mp.get_all_start_methods()
    forced = os.environ.get("CC_MP_START", "")
    if forced in ("spawn", "forkserver") and forced in methods:
        return mp.get_context(forced) if forced == "spawn" else _forkserver(mp.get_context("forkserver"))
    if "forkserver" in methods:
        return _forkserver(mp.get_context("forkserver"))
    return mp.get_context("spawn")


def _forkserver(ctx):
    try:
        ctx.set_forkserver_preload(["core.pipeline", "core.extract", "core.crosssell", "core.churn", "pdfplumber", "openpyxl"])
    except Exception:  # pragma: no cover
        pass
    return ctx


_MP_CTX = _pick_ctx()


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
    """Run fn in a child process from _MP_CTX so a timeout really stops the work (threads can't be killed)."""
    parent, child = _MP_CTX.Pipe(duplex=False)
    p = _MP_CTX.Process(target=_child, args=(child, fn, args), daemon=True)
    p.start()
    child.close()
    try:
        if parent.poll(timeout):
            return parent.recv()
        return ("timeout", None)
    except EOFError:  # child died without answering
        return ("err", "ChildDied")
    finally:
        if p.is_alive():
            p.kill()
        p.join(2)
        parent.close()


async def _run(fn, *args) -> ReconciliationResult:
    return await _run_model(ReconciliationResult, fn, *args)


async def _run_model(model, fn, *args):
    async with _RUN_SLOTS:
        status, payload = await asyncio.to_thread(_run_killable, fn, args, RUN_TIMEOUT_S)
    if status == "timeout":
        raise HTTPException(504, f"Processamento excedeu {RUN_TIMEOUT_S}s e foi cancelado. Tente com menos ficheiros.")
    if status == "input":
        raise HTTPException(422, payload)
    if status == "err":
        log.error("%s failed: %s", getattr(fn, "__module__", "job"), payload)
        raise HTTPException(500, "Erro interno ao processar. Tente novamente ou use os dados de demonstração.")
    return model.model_validate(payload)


@app.post("/reconcile", response_model=ReconciliationResult)
async def reconcile_endpoint(statements: list[UploadFile] = File(...), receipts: UploadFile = File(...),
                             rates: Optional[UploadFile] = File(None), allow_llm: bool = Form(False),
                             ai_provider: str = Form(""), ai_model: str = Form(""), ai_key: str = Form(""),
                             ai_base_url: str = Form("")):
    """allow_llm: explicit per-request opt-in to the AI reader (only used for files the deterministic readers can't
    parse). ai_provider (anthropic | openai | gemini | openai_compatible), ai_model, ai_key, ai_base_url: per-request
    AI settings; the key is used for this request only and never logged or stored. Without them the server-side env
    key (if any) is used. Default allow_llm=False: no data leaves the server."""
    llm_config = None
    if ai_provider:
        if ai_provider not in PROVIDERS:
            raise HTTPException(422, f"ai_provider must be one of: {', '.join(PROVIDERS)}.")
        llm_config = LLMConfig(ai_provider, ai_model.strip(), ai_key.strip(), ai_base_url.strip())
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
    with tempfile.TemporaryDirectory(prefix="rightaccount_") as tmp:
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
        res = await _run(reconcile, stm, (rec_name, rec_path.read_bytes()), rate_table, bool(allow_llm), llm_config)
    res.warnings = pre_warnings + res.warnings
    _remember(res)
    return res


@app.post("/reconcile/demo", response_model=ReconciliationResult)
async def reconcile_demo_endpoint():
    res = await _run(reconcile_demo)
    _remember(res)
    return res


# ------------------------------------------------------------------ Cross-sell and Retention
MAX_EMAILS = 200
MAX_EMAIL_BYTES = 1024 * 1024
BOOK_EXT = (".csv", ".xlsx", ".xlsm")


def _ai_from_form(allow_llm: bool, provider: str, model: str, key: str, base: str):
    if not allow_llm:
        return None
    if provider:
        if provider not in PROVIDERS:
            raise HTTPException(422, f"ai_provider must be one of: {', '.join(PROVIDERS)}.")
        return LLMConfig(provider, model.strip(), key.strip(), base.strip())
    from core.llm import config_from_env
    return config_from_env()


async def _book_inputs(portfolio: UploadFile, emails: Optional[list[UploadFile]]):
    """Size/type caps; returns (name, bytes, messages). Unreadable emails are skipped (counted, never echoed)."""
    name = _safe_name(portfolio.filename)
    if not name.lower().endswith(BOOK_EXT):
        raise HTTPException(422, f"{name}: the portfolio export must be CSV or XLSX.")
    data = await _read_limited(portfolio)
    if len(data) > MAX_FILE_BYTES:
        raise HTTPException(413, f"{name}: portfolio export larger than 10 MB.")
    if not data:
        raise HTTPException(422, f"{name}: empty portfolio export.")
    msgs: list[dict] = []
    for f in (emails or [])[:MAX_EMAILS]:
        raw = await f.read(MAX_EMAIL_BYTES + 1)
        await f.close()
        if 0 < len(raw) <= MAX_EMAIL_BYTES:
            m = message_from_raw(raw)
            if m:
                msgs.append(m)
    return name, data, msgs


@app.post("/crosssell", response_model=crosssell_mod.CrossSellResult)
async def crosssell_endpoint(portfolio: UploadFile = File(...), emails: Optional[list[UploadFile]] = File(None),
                             allow_llm: bool = Form(False), ai_provider: str = Form(""), ai_model: str = Form(""),
                             ai_key: str = Form(""), ai_base_url: str = Form("")):
    """portfolio: the management system's policy-book export (CSV/XLSX). emails: optional client emails (.eml) used
    for the 'retain first' exclusion. AI fields (optional, per request, key never stored) only affect the email
    classification. Message drafts are always the deterministic templates here."""
    ai = _ai_from_form(allow_llm, ai_provider, ai_model, ai_key, ai_base_url)
    name, data, msgs = await _book_inputs(portfolio, emails)
    return await _run_model(crosssell_mod.CrossSellResult, crosssell_mod.run_job, data, name, msgs, ai)


@app.post("/crosssell/demo", response_model=crosssell_mod.CrossSellResult)
async def crosssell_demo_endpoint():
    return await _run_model(crosssell_mod.CrossSellResult, crosssell_mod.run_job, None, "", None, None)


@app.post("/churn", response_model=churn_mod.ChurnResult)
async def churn_endpoint(portfolio: UploadFile = File(...), emails: Optional[list[UploadFile]] = File(None),
                         allow_llm: bool = Form(False), ai_provider: str = Form(""), ai_model: str = Form(""),
                         ai_key: str = Form(""), ai_base_url: str = Form("")):
    """Churn-risk scores (0-100, every point explained). With allow_llm the AI classifies email intent (method is
    reported per email); otherwise a deterministic PT+EN keyword classifier."""
    ai = _ai_from_form(allow_llm, ai_provider, ai_model, ai_key, ai_base_url)
    name, data, msgs = await _book_inputs(portfolio, emails)
    return await _run_model(churn_mod.ChurnResult, churn_mod.run_job, data, name, msgs, ai)


@app.post("/churn/demo", response_model=churn_mod.ChurnResult)
async def churn_demo_endpoint():
    return await _run_model(churn_mod.ChurnResult, churn_mod.run_job, None, "", None, None)


@app.get("/export/{run_id}.csv")
def export_csv(run_id: str):
    res = _RUNS.get(run_id)
    if res is None:
        raise HTTPException(404, "Execução não encontrada (expirou ou o servidor reiniciou). Volte a processar.")
    body = discrepancies_csv(res.discrepancies).encode("utf-8-sig")
    return Response(body, media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="right_account_{res.period}_{run_id}.csv"'})
