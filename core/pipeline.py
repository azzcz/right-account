"""End-to-end reconciliation: files in -> ReconciliationResult out. Shared by the API and the Streamlit fallback."""
from __future__ import annotations

import hashlib
import logging
import time
import uuid
from collections import Counter
from pathlib import Path
from typing import Optional

from .extract import ExtractionError, extract_statement, llm_enabled
from .llm import LLMConfig
from .match import reconcile_lines
from .models import CommissionLine, ReconciliationResult, Timings, money
from .normalize import norm_insurer
from .rates import RateTable, load_rates
from .receipts import ReceiptsError, parse_receipts
from .report import build_summaries

log = logging.getLogger("rightaccount.pipeline")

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
              rates: Optional[RateTable] = None, allow_llm: bool = False,
              llm_config: Optional[LLMConfig] = None, llm_transport=None) -> ReconciliationResult:
    """Run the whole reconciliation. Guards against silent wrong answers:
    identical/re-uploaded statements are skipped, receipts outside the statement period are excluded,
    an insurer whose statement period has no receipts (or that has no receipts at all) is not reconciled,
    and statement rows that could not be read never become 'missing commission' claims."""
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
        log.warning("receipts unreadable: %s", type(e).__name__)
        raise InputError(f"{receipts_file[0]}: ficheiro de recibos ilegível. Exporte-o de novo em CSV ou Excel.") from e
    warnings.extend(rw)
    periods = Counter(r.period for r in receipts if r.period)
    default_period = periods.most_common(1)[0][0] if periods else ""

    lines: list[CommissionLine] = []
    unreadable: list[dict] = []
    files_by_insurer: dict[str, list[str]] = {}
    period_by_insurer: dict[str, str] = {}
    methods: dict[str, str] = {}
    seen_hashes: dict[str, str] = {}
    seen_recnos: dict[str, set[str]] = {}
    known = rates.insurers() + sorted({r.insurer for r in receipts})
    for name, data in statements:
        digest = hashlib.sha256(data).hexdigest()
        if data and digest in seen_hashes:
            warnings.append(f"{name}: ficheiro repetido (idêntico a {seen_hashes[digest]}) — ignorado para não "
                            "contar as comissões duas vezes.")
            methods[name] = "repetido"
            continue
        seen_hashes[digest] = name
        try:
            res = extract_statement(data, name, known, default_period, allow_llm=allow_llm,
                                    llm_config=llm_config, llm_transport=llm_transport)
        except ExtractionError as e:
            warnings.append(str(e))
            warnings.extend(getattr(e, "ai_notes", []))
            methods[name] = "erro"
            continue
        except Exception as e:  # per-file isolation: never crash the run
            log.warning("unexpected extraction failure for %s: %s", name, type(e).__name__)
            warnings.append(f"{name}: erro inesperado ao ler o ficheiro; ficheiro ignorado.")
            methods[name] = "erro"
            continue
        # align insurer naming with the receipts export / rates table — PER LINE (a combined file may hold
        # several insurers in a 'Seguradora' column)
        def canon_of(name_: str) -> Optional[str]:
            return rates.canonical_name(name_) or next(
                (r.insurer for r in receipts if norm_insurer(r.insurer) == norm_insurer(name_)), None)

        groups: dict[str, list[CommissionLine]] = {}
        unknown_ins: Counter = Counter()
        for l in res.lines:
            c = canon_of(l.insurer)
            if c is None and l.insurer == res.insurer:
                c = res.insurer  # file-level insurer not in rates/receipts: keep (warned later by matching)
            if c is None:
                unknown_ins[l.insurer] += 1
                continue
            groups.setdefault(c, []).append(l if l.insurer == c else l.model_copy(update={"insurer": c}))
        for u, n in sorted(unknown_ins.items()):
            warnings.append(f"{name}: seguradora '{u}' desconhecida (não está nas taxas nem nos recibos) — "
                            f"{n} linha(s) ignorada(s).")
        warnings.extend(res.warnings)
        used_file = False
        for canon, glines in groups.items():
            k = norm_insurer(canon)
            # same insurer statement uploaded again under another export (different bytes, same receipts)
            keys = {(l.receipt_number.strip().upper(), money(l.commission_amount)) for l in glines if l.receipt_number}
            recnos = {r for r, _ in keys}
            prev_keys = seen_recnos.get(k, set())
            prev = {r for r, _ in prev_keys}
            overlap = recnos & prev
            if recnos and prev and len(overlap) >= 0.5 * len(recnos):
                same_amounts = {kk for kk in keys if kk[0] in overlap} <= prev_keys
                if same_amounts:
                    warnings.append(f"{name}: o extrato de {canon} já foi carregado ({', '.join(files_by_insurer[k])}) — "
                                    f"{len(overlap)} recibos repetidos. Ficheiro ignorado (extrato duplicado).")
                    continue
                # overlapping receipts with different amounts -> correction statement; keep new/changed lines
                glines = [l for l in glines if not l.receipt_number or
                          (l.receipt_number.strip().upper(), money(l.commission_amount)) not in prev_keys]
                warnings.append(f"{name}: parece um extrato retificativo de {canon} — {len(glines)} linha(s) nova(s) "
                                "ou alterada(s) incluída(s); as linhas iguais ao extrato principal foram ignoradas.")
            seen_recnos.setdefault(k, set()).update(keys)
            if k in period_by_insurer and res.period and period_by_insurer[k] != res.period:
                warnings.append(f"{name}: extrato de {canon} de período diferente ({res.period}) de outro extrato "
                                f"da mesma seguradora ({period_by_insurer[k]}) — ficheiro ignorado.")
                continue
            period_by_insurer.setdefault(k, res.period or default_period)
            lines.extend(glines)
            unreadable.extend({**u, "insurer": canon} for u in res.unreadable
                              if canon_of(u["insurer"]) in (canon, None))
            files_by_insurer.setdefault(k, []).append(name)
            used_file = True
        methods[name] = res.method if used_file else "repetido"
    t_extract = time.perf_counter()

    if not lines and statements:
        warnings.append("Nenhum extrato pôde ser lido. Verifique os ficheiros carregados.")

    # ---- period guard: match against ALL receipts; the period only decides which UNMATCHED receipts can
    # be claimed as missing (done in reconcile_lines), and blocks an insurer whose statement period has no receipts.
    ref_period = {norm_insurer(r.insurer): period_by_insurer.get(norm_insurer(r.insurer), default_period) for r in receipts}
    blocked: set[str] = set()
    rec_count = Counter(norm_insurer(r.insurer) for r in receipts
                        if not (r.period and ref_period.get(norm_insurer(r.insurer)) and
                                r.period != ref_period[norm_insurer(r.insurer)]))
    any_rec = Counter(norm_insurer(r.insurer) for r in receipts)
    for k, files in files_by_insurer.items():
        if rec_count[k] == 0:
            blocked.add(k)
            name = next(l.insurer for l in lines if norm_insurer(l.insurer) == k)
            p = period_by_insurer.get(k, "")
            if any_rec[k]:
                warnings.append(f"{name}: o extrato é de {p or 'período desconhecido'} mas os recibos cobrados são de "
                                f"outro período — seguradora NÃO conferida. Carregue o extrato ou os recibos certos.")
            else:
                warnings.append(f"{name}: não há nenhum recibo cobrado desta seguradora no ficheiro de recibos — "
                                "seguradora NÃO conferida (confirme se exportou todas as seguradoras).")
    if blocked:
        lines = [l for l in lines if norm_insurer(l.insurer) not in blocked]
        unreadable = [u for u in unreadable if norm_insurer(u["insurer"]) not in blocked]
        for k in blocked:
            for f in files_by_insurer.pop(k, []):
                methods[f] = "não conferido"
    kept_receipts = [r for r in receipts if norm_insurer(r.insurer) not in blocked]
    period_of = {k: v for k, v in ref_period.items() if v}
    if default_period:
        period_of.setdefault("*", default_period)
    m = reconcile_lines(lines, kept_receipts, rates, unreadable, period_of)
    warnings.extend(m.warnings)
    period = default_period or (lines[0].statement_period if lines else "")
    summaries, totals = build_summaries(period, lines, kept_receipts, m, files_by_insurer)
    t_match = time.perf_counter()

    result = ReconciliationResult(
        run_id=uuid.uuid4().hex[:12],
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
        llm_enabled=allow_llm and llm_enabled(llm_config),
        input_hash=run_id_for(list(statements) + [receipts_file]),
    )
    log.info("run %s: %d lines, %d receipts, %d discrepancies, %.0f ms", result.run_id, len(lines),
             len(kept_receipts), len(result.discrepancies), result.timings_ms.total)
    return result


def is_receipts_name(name: str) -> bool:
    n = name.lower()
    return any(h in n for h in RECEIPTS_HINTS) and n.endswith((".csv", ".xlsx"))


def demo_files() -> tuple[list[tuple[str, bytes]], tuple[str, bytes]]:
    files = sorted(p for p in DATA_RAW.iterdir() if p.is_file() and not p.name.startswith("."))
    rec = [p for p in files if is_receipts_name(p.name)]
    if not rec:
        raise InputError("Dados de demonstração não encontrados (data/raw sem ficheiro de recibos).")
    from .book import looks_like_book  # the policy-book export (Cross-sell / Retention) is not a statement
    stm = [(p.name, p.read_bytes()) for p in files if p not in rec and p.suffix.lower() in (".pdf", ".csv", ".xlsx")
           and not looks_like_book(p.read_bytes(), p.name)]
    return stm, (rec[0].name, rec[0].read_bytes())


def reconcile_demo() -> ReconciliationResult:
    stm, rec = demo_files()
    return reconcile(stm, rec, load_rates(DEFAULT_RATES), allow_llm=False)
