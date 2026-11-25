"""End-to-end reconciliation: files in -> ReconciliationResult out. Shared by the API and the Streamlit fallback."""
from __future__ import annotations

import hashlib
import logging
import time
from collections import Counter
from pathlib import Path
from typing import Optional

from .extract import ExtractionError, extract_statement, llm_enabled
from .match import reconcile_lines
from .models import CommissionLine, ReconciliationResult, Timings
from .normalize import norm_insurer
from .rates import RateTable, load_rates
from .receipts import ReceiptsError, parse_receipts
from .report import build_summaries

log = logging.getLogger("contacerta.pipeline")

ROOT = Path(__file__).resolve().parent.parent
DATA_RAW = ROOT / "data" / "raw"
DEFAULT_RATES = ROOT / "data" / "agreed_rates.json"
RECEIPTS_HINTS = ("recibo", "cobrad", "receipt")


class InputError(ValueError):
    """Unrecoverable input problem (e.g. receipts file unreadable). Shown to the user, never a stack trace."""


def run_id_for(files: list[tuple[str, bytes]]) -> str:
    h = hashlib.sha256()
    for name, data in sorted(files, key=lambda f: f[0]):
        h.update(name.encode())
        h.update(hashlib.sha256(data).digest())
    return h.hexdigest()[:12]


def reconcile(statements: list[tuple[str, bytes]], receipts_file: tuple[str, bytes],
              rates: Optional[RateTable] = None, allow_llm: bool = True) -> ReconciliationResult:
    t0 = time.perf_counter()
    warnings: list[str] = []
    rates = rates if rates is not None else load_rates(DEFAULT_RATES)
    if len(rates) == 0:
        warnings.append("Tabela de taxas acordadas vazia ou inválida: não é possível calcular comissões esperadas.")

    try:
        receipts, rw = parse_receipts(receipts_file[1], receipts_file[0])
    except ReceiptsError as e:
        raise InputError(str(e)) from e
    except Exception as e:
        raise InputError(f"{receipts_file[0]}: ficheiro de recibos ilegível ({type(e).__name__})") from e
    warnings.extend(rw)
    periods = Counter(r.period for r in receipts if r.period)
    default_period = periods.most_common(1)[0][0] if periods else ""

    lines: list[CommissionLine] = []
    files_by_insurer: dict[str, list[str]] = {}
    methods: dict[str, str] = {}
    known = rates.insurers() + sorted({r.insurer for r in receipts})
    for name, data in statements:
        try:
            res = extract_statement(data, name, known, default_period, allow_llm=allow_llm)
        except ExtractionError as e:
            warnings.append(str(e))
            methods[name] = "erro"
            continue
        except Exception as e:  # per-file isolation: never crash the run
            log.exception("unexpected extraction failure for %s", name)
            warnings.append(f"{name}: erro inesperado ao ler o ficheiro ({type(e).__name__}); ficheiro ignorado.")
            methods[name] = "erro"
            continue
        # align insurer naming with the receipts export / rates table
        canon = rates.canonical_name(res.insurer) or next(
            (r.insurer for r in receipts if norm_insurer(r.insurer) == norm_insurer(res.insurer)), res.insurer)
        if canon != res.insurer:
            res.lines = [l.model_copy(update={"insurer": canon}) for l in res.lines]
        if res.period and default_period and res.period != default_period:
            warnings.append(f"{name}: período do extrato ({res.period}) diferente do dos recibos ({default_period}).")
        lines.extend(res.lines)
        files_by_insurer.setdefault(norm_insurer(canon), []).append(name)
        methods[name] = res.method
        warnings.extend(res.warnings)
    t_extract = time.perf_counter()

    if not lines and statements:
        warnings.append("Nenhum extrato pôde ser lido. Verifique os ficheiros carregados.")
    m = reconcile_lines(lines, receipts, rates)
    warnings.extend(m.warnings)
    period = default_period or (lines[0].statement_period if lines else "")
    summaries, totals = build_summaries(period, lines, receipts, m, files_by_insurer)
    t_match = time.perf_counter()

    result = ReconciliationResult(
        run_id=run_id_for(list(statements) + [receipts_file]),
        period=period,
        insurers=summaries,
        discrepancies=m.discrepancies,
        totals=totals,
        match_stats=m.stats,
        timings_ms=Timings(extract=round((t_extract - t0) * 1000, 1), match=round((t_match - t_extract) * 1000, 1),
                           total=round((t_match - t0) * 1000, 1)),
        warnings=warnings,
        fuzzy_matches=m.fuzzy,
        extraction_methods=methods,
        llm_enabled=allow_llm and llm_enabled(),
    )
    log.info("run %s: %d lines, %d receipts, %d discrepancies, owed %s, %.0f ms", result.run_id, len(lines),
             len(receipts), len(result.discrepancies), totals.owed_to_broker, result.timings_ms.total)
    return result


def is_receipts_name(name: str) -> bool:
    n = name.lower()
    return any(h in n for h in RECEIPTS_HINTS) and n.endswith((".csv", ".xlsx"))


def demo_files() -> tuple[list[tuple[str, bytes]], tuple[str, bytes]]:
    files = sorted(p for p in DATA_RAW.iterdir() if p.is_file() and not p.name.startswith("."))
    rec = [p for p in files if is_receipts_name(p.name)]
    if not rec:
        raise InputError("Dados de demonstração não encontrados (data/raw sem ficheiro de recibos).")
    stm = [(p.name, p.read_bytes()) for p in files if p not in rec and p.suffix.lower() in (".pdf", ".csv", ".xlsx")]
    return stm, (rec[0].name, rec[0].read_bytes())


def reconcile_demo() -> ReconciliationResult:
    stm, rec = demo_files()
    return reconcile(stm, rec, load_rates(DEFAULT_RATES), allow_llm=False)
