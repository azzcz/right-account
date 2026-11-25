"""Conta Certa API — thin FastAPI wrapper over core. Run: uvicorn api.main:app --port 8000"""
from __future__ import annotations

import asyncio
import logging
import sys
import tempfile
import time
from collections import OrderedDict
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, File, HTTPException, Request, UploadFile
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
MAX_STATEMENTS = 30
RUN_TIMEOUT_S = 60
ALLOWED_EXT = (".pdf", ".xlsx", ".xlsm", ".csv")
VERSION = "1.0.0"

app = FastAPI(title="Conta Certa API", version=VERSION,
              description="Reconcilia extratos de comissões das seguradoras com os recibos cobrados.")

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
    except Exception:
        log.exception("unhandled error on %s %s", request.method, request.url.path)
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


async def _run(fn, *args) -> ReconciliationResult:
    try:
        return await asyncio.wait_for(asyncio.to_thread(fn, *args), timeout=RUN_TIMEOUT_S)
    except asyncio.TimeoutError:
        raise HTTPException(504, f"Processamento excedeu {RUN_TIMEOUT_S}s. Tente com menos ficheiros.")
    except InputError as e:
        raise HTTPException(422, str(e))


@app.post("/reconcile", response_model=ReconciliationResult)
async def reconcile_endpoint(statements: list[UploadFile] = File(...), receipts: UploadFile = File(...),
                             rates: Optional[UploadFile] = File(None)):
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

        def job() -> ReconciliationResult:
            stm = [(p.name.split("_", 1)[1], p.read_bytes()) for p in stm_paths]
            return reconcile(stm, (rec_name, rec_path.read_bytes()), rate_table)

        res = await _run(job)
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
