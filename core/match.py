"""Matching of statement lines to receipts and discrepancy detection (SPEC 'Matching rules')."""
from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Optional

from rapidfuzz import fuzz
from rapidfuzz.utils import default_process

from .models import CommissionLine, Discrepancy, FuzzyMatch, MatchStats, Receipt, money
from .normalize import norm_insurer, norm_policy, norm_text
from .rates import RateTable

EXACT_PREMIUM_TOL = Decimal("0.01")
PREMIUM_PCT_TOL = Decimal("0.01")  # 1%
RATE_TOL = Decimal("0.0005")
AMOUNT_TOL = Decimal("0.02")
NAME_SIM_MIN = 85


def fmt_eur(d: Optional[Decimal]) -> str:
    """PT format: 1.234,56 €"""
    if d is None:
        return "—"
    d = money(d)
    sign = "-" if d < 0 else ""
    whole, frac = f"{abs(d):.2f}".split(".")
    whole = f"{int(whole):,}".replace(",", ".")
    return f"{sign}{whole},{frac} €"


def fmt_pct(r: Optional[Decimal]) -> str:
    if r is None:
        return "—"
    s = f"{(r * 100).quantize(Decimal('0.01'))}".rstrip("0").rstrip(".")
    return s.replace(".", ",") + "%"


def name_similarity(a: str, b: str) -> float:
    return float(fuzz.token_sort_ratio(norm_text(a), norm_text(b), processor=default_process))


def within_pct(a: Decimal, b: Decimal, pct: Decimal) -> bool:
    if b == 0:
        return a == 0
    return abs(a - b) <= abs(b) * pct


def severity_for(delta: Decimal, kind: str) -> str:
    a = abs(delta)
    if kind in ("missing_commission",) and a > 0:
        return "high" if a >= 20 else "medium"
    if a >= 50:
        return "high"
    if a >= 10 or kind in ("duplicate_line", "unknown_policy", "premium_mismatch"):
        return "medium"
    return "low"


@dataclass
class MatchOutput:
    discrepancies: list[Discrepancy]
    stats: MatchStats
    fuzzy: list[FuzzyMatch]
    pairs: list[tuple[CommissionLine, Receipt, bool]]  # (line, receipt, is_fuzzy)
    expected_by_insurer: dict[str, Decimal] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)


def _did(kind: str, *parts: str) -> str:
    h = hashlib.sha1("|".join([kind, *parts]).encode()).hexdigest()[:8]
    return f"{kind[:3].upper()}-{h}"


def reconcile_lines(lines: list[CommissionLine], receipts: list[Receipt], rates: RateTable) -> MatchOutput:
    """Deterministic: same inputs (same order) -> same output."""
    warnings: list[str] = []
    discrepancies: list[Discrepancy] = []
    fuzzy_list: list[FuzzyMatch] = []
    pairs: list[tuple[CommissionLine, Receipt, bool]] = []

    statement_insurers = {norm_insurer(l.insurer) for l in lines}
    display_name: dict[str, str] = {}
    for l in lines:
        display_name.setdefault(norm_insurer(l.insurer), l.insurer)
    for r in receipts:
        display_name.setdefault(norm_insurer(r.insurer), r.insurer)

    # --- receipt indexes (only for insurers that sent a statement) ---
    by_recno: dict[tuple[str, str], list[int]] = {}
    by_recno_norm: dict[tuple[str, str], list[int]] = {}
    by_policy: dict[tuple[str, str], list[int]] = {}
    by_policy_norm: dict[tuple[str, str], list[int]] = {}
    for i, r in enumerate(receipts):
        k = norm_insurer(r.insurer)
        if r.receipt_number:
            by_recno.setdefault((k, r.receipt_number.strip().upper()), []).append(i)
            by_recno_norm.setdefault((k, norm_policy(r.receipt_number)), []).append(i)
        by_policy.setdefault((k, r.policy_number.strip().upper()), []).append(i)
        by_policy_norm.setdefault((k, norm_policy(r.policy_number)), []).append(i)
    used: set[int] = set()

    def first_free(cands: list[int], pred=lambda i: True) -> Optional[int]:
        for i in cands:
            if i not in used and pred(i):
                return i
        return None

    def agreed_rate(line: Optional[CommissionLine], rec: Optional[Receipt]) -> Optional[Decimal]:
        lob_candidates = []
        if line is not None and line.line_of_business != "other":
            lob_candidates.append(line.line_of_business)
        if rec is not None:
            lob_candidates.append(rec.line_of_business)
        ins = (line or rec).insurer
        for lob in lob_candidates or ["other"]:
            r = rates.get(ins, lob)
            if r is not None:
                return r
        return None

    seen_keys: dict[tuple, CommissionLine] = {}
    pending: list[CommissionLine] = []
    expected_by_ins: dict[str, Decimal] = {}
    stats = MatchStats()

    for line in lines:
        k = norm_insurer(line.insurer)
        # ---- duplicates ----
        if line.receipt_number:
            dkey = (k, "R", line.receipt_number.strip().upper())
        else:
            dkey = (k, "P", norm_policy(line.policy_number), money(line.premium), money(line.commission_amount))
        if dkey in seen_keys:
            first = seen_keys[dkey]
            amt = money(line.commission_amount)
            discrepancies.append(
                Discrepancy(
                    id=_did("duplicate_line", k, line.policy_number, line.receipt_number or "", line.source_ref),
                    type="duplicate_line",
                    insurer=display_name[k],
                    policy_number=line.policy_number,
                    receipt_number=line.receipt_number,
                    client_name=line.client_name,
                    expected=Decimal("0.00"),
                    actual=amt,
                    delta=-amt,
                    explanation_pt=(
                        f"Linha duplicada: o recibo {line.receipt_number or line.policy_number} aparece mais de uma vez "
                        f"no extrato. A comissão de {fmt_eur(amt)} foi paga em duplicado (a favor da seguradora)."
                    ),
                    explanation_en=(
                        f"Duplicate line: receipt {line.receipt_number or line.policy_number} appears more than once in "
                        f"the statement. Commission of {fmt_eur(amt)} was paid twice (in the insurer's favour)."
                    ),
                    evidence=[f"1.ª ocorrência: {first.source_ref}", f"Duplicado: {line.source_ref}"],
                    severity=severity_for(-amt, "duplicate_line"),
                )
            )
            continue
        seen_keys[dkey] = line

        pending.append(line)

    # ---- pass 1: exact receipt number (so formatting-noise lines can't steal a receipt) ----
    assigned: dict[int, tuple[int, bool, str, float]] = {}  # id(line) -> (receipt idx, fuzzy, how, score)
    for line in pending:
        k = norm_insurer(line.insurer)
        if line.receipt_number:
            idx = first_free(by_recno.get((k, line.receipt_number.strip().upper()), []))
            if idx is None:
                idx = first_free(by_recno_norm.get((k, norm_policy(line.receipt_number)), []))
            if idx is not None:
                used.add(idx)
                assigned[id(line)] = (idx, False, "n.º de recibo", 100.0)

    # ---- pass 2: policy + premium (exact) ----
    for line in pending:
        if id(line) in assigned:
            continue
        k = norm_insurer(line.insurer)
        idx = first_free(
            by_policy.get((k, line.policy_number.strip().upper()), []),
            lambda i, line=line: abs(receipts[i].premium - line.premium) <= EXACT_PREMIUM_TOL,
        )
        if idx is not None:
            used.add(idx)
            assigned[id(line)] = (idx, False, "apólice + prémio", 100.0)

    # ---- pass 3: fuzzy (normalised policy + client name >= 85 + premium within 1%) ----
    for line in pending:
        if id(line) in assigned:
            continue
        k = norm_insurer(line.insurer)

        def fuzzy_ok(i: int, line=line) -> bool:
            r = receipts[i]
            return within_pct(line.premium, r.premium, PREMIUM_PCT_TOL) and (
                name_similarity(line.client_name, r.client_name) >= NAME_SIM_MIN
            )

        idx = first_free(by_policy_norm.get((k, norm_policy(line.policy_number)), []), fuzzy_ok)
        if idx is not None:
            used.add(idx)
            assigned[id(line)] = (idx, True, "aproximação (apólice normalizada + nome)",
                                  name_similarity(line.client_name, receipts[idx].client_name))

    # ---- pass 4: same normalised policy, exactly one open receipt -> pair to expose premium differences ----
    for line in pending:
        if id(line) in assigned:
            continue
        k = norm_insurer(line.insurer)
        cands = [i for i in by_policy_norm.get((k, norm_policy(line.policy_number)), []) if i not in used]
        if len(cands) == 1:
            idx = cands[0]
            used.add(idx)
            fz = receipts[idx].policy_number.strip().upper() != line.policy_number.strip().upper()
            assigned[id(line)] = (idx, fz, "apólice", name_similarity(line.client_name, receipts[idx].client_name))

    for line in pending:
        k = norm_insurer(line.insurer)
        hit = assigned.get(id(line))
        idx, is_fuzzy, how, score = hit if hit else (None, False, "", 0.0)
        if idx is None:
            stats.unmatched_lines += 1
            amt = money(line.commission_amount)
            discrepancies.append(
                Discrepancy(
                    id=_did("unknown_policy", k, line.policy_number, line.receipt_number or "", line.source_ref),
                    type="unknown_policy",
                    insurer=display_name[k],
                    policy_number=line.policy_number,
                    receipt_number=line.receipt_number,
                    client_name=line.client_name,
                    expected=Decimal("0.00"),
                    actual=amt,
                    delta=-amt,
                    explanation_pt=(
                        f"A apólice {line.policy_number} ({line.client_name}) consta do extrato com comissão de "
                        f"{fmt_eur(amt)}, mas não existe recibo cobrado correspondente no seu sistema. "
                        "Comissão paga sem cobrança: é provável um estorno pela seguradora — confirme antes de faturar."
                    ),
                    explanation_en=(
                        f"Policy {line.policy_number} ({line.client_name}) is on the statement with a commission of "
                        f"{fmt_eur(amt)}, but there is no matching collected receipt in your system. Commission paid "
                        "without a collection is likely to be clawed back by the insurer; confirm before invoicing."
                    ),
                    evidence=[f"Extrato: {line.source_ref}", "Recibos: sem correspondência"],
                    severity=severity_for(amt, "unknown_policy"),
                )
            )
            continue
        rec = receipts[idx]
        pairs.append((line, rec, is_fuzzy))
        if is_fuzzy:
            stats.fuzzy_matched += 1
            fuzzy_list.append(
                FuzzyMatch(
                    insurer=display_name[k],
                    line_policy=line.policy_number,
                    receipt_policy=rec.policy_number,
                    receipt_number=rec.receipt_number,
                    name_score=round(score, 1),
                    source_ref=line.source_ref,
                )
            )
        else:
            stats.matched += 1

        rate = agreed_rate(line, rec)
        amt = money(line.commission_amount)
        evidence = [f"Extrato: {line.source_ref}", f"Recibo: {rec.source_ref}", f"Correspondência por {how}"]
        if rate is None:
            warnings.append(
                f"Sem taxa acordada para {display_name[k]} / {rec.line_of_business}: apólice {line.policy_number} não verificada"
            )
            continue
        expected = money(rec.premium * rate)
        expected_by_ins[k] = expected_by_ins.get(k, Decimal("0")) + expected
        delta = expected - amt
        base = dict(
            insurer=display_name[k],
            policy_number=line.policy_number,
            receipt_number=line.receipt_number or rec.receipt_number,
            client_name=line.client_name or rec.client_name,
            expected=expected,
            actual=amt,
            delta=delta,
        )
        ev_rate = f"Taxa acordada: {fmt_pct(rate)}"

        if not within_pct(line.premium, rec.premium, PREMIUM_PCT_TOL):
            discrepancies.append(
                Discrepancy(
                    id=_did("premium_mismatch", k, line.policy_number, rec.receipt_number, line.source_ref),
                    type="premium_mismatch",
                    explanation_pt=(
                        f"O prémio no extrato ({fmt_eur(line.premium)}) difere do prémio cobrado ({fmt_eur(rec.premium)}). "
                        f"Comissão devida sobre o prémio cobrado à taxa de {fmt_pct(rate)}: {fmt_eur(expected)}; "
                        f"paga: {fmt_eur(amt)}."
                    ),
                    explanation_en=(
                        f"Statement premium ({fmt_eur(line.premium)}) differs from the collected premium "
                        f"({fmt_eur(rec.premium)}). Commission due on the collected premium at {fmt_pct(rate)}: "
                        f"{fmt_eur(expected)}; paid: {fmt_eur(amt)}."
                    ),
                    evidence=evidence + [ev_rate],
                    severity=severity_for(delta, "premium_mismatch"),
                    **base,
                )
            )
        elif line.commission_rate is not None and abs(line.commission_rate - rate) > RATE_TOL:
            discrepancies.append(
                Discrepancy(
                    id=_did("rate_mismatch", k, line.policy_number, rec.receipt_number, line.source_ref),
                    type="rate_mismatch",
                    explanation_pt=(
                        f"Taxa aplicada {fmt_pct(line.commission_rate)} em vez da taxa acordada {fmt_pct(rate)} "
                        f"sobre o prémio de {fmt_eur(rec.premium)}. Devido: {fmt_eur(expected)}; pago: {fmt_eur(amt)}."
                    ),
                    explanation_en=(
                        f"Rate applied {fmt_pct(line.commission_rate)} instead of the agreed {fmt_pct(rate)} on a "
                        f"premium of {fmt_eur(rec.premium)}. Due: {fmt_eur(expected)}; paid: {fmt_eur(amt)}."
                    ),
                    evidence=evidence + [ev_rate, f"Taxa no extrato: {fmt_pct(line.commission_rate)}"],
                    severity=severity_for(delta, "rate_mismatch"),
                    **base,
                )
            )
        else:
            used_rate = line.commission_rate if line.commission_rate is not None else rate
            calc = money(line.premium * used_rate)
            if abs(amt - calc) > AMOUNT_TOL:
                discrepancies.append(
                    Discrepancy(
                        id=_did("amount_mismatch", k, line.policy_number, rec.receipt_number, line.source_ref),
                        type="amount_mismatch",
                        explanation_pt=(
                            f"Comissão paga {fmt_eur(amt)} não corresponde a {fmt_pct(used_rate)} × "
                            f"{fmt_eur(line.premium)} = {fmt_eur(expected)}."
                        ),
                        explanation_en=(
                            f"Commission paid {fmt_eur(amt)} does not equal {fmt_pct(used_rate)} × "
                            f"{fmt_eur(line.premium)} = {fmt_eur(expected)}."
                        ),
                        evidence=evidence + [ev_rate],
                        severity=severity_for(delta, "amount_mismatch"),
                        **base,
                    )
                )

    # ---- receipts with no statement line ----
    no_statement: dict[str, int] = {}
    for i, r in enumerate(receipts):
        if i in used:
            continue
        k = norm_insurer(r.insurer)
        if k not in statement_insurers:
            no_statement[k] = no_statement.get(k, 0) + 1
            continue
        stats.unmatched_receipts += 1
        rate = agreed_rate(None, r)
        if rate is None:
            warnings.append(f"Sem taxa acordada para {display_name[k]} / {r.line_of_business}: recibo {r.receipt_number}")
            continue
        expected = money(r.premium * rate)
        expected_by_ins[k] = expected_by_ins.get(k, Decimal("0")) + expected
        discrepancies.append(
            Discrepancy(
                id=_did("missing_commission", k, r.policy_number, r.receipt_number, r.source_ref),
                type="missing_commission",
                insurer=display_name[k],
                policy_number=r.policy_number,
                receipt_number=r.receipt_number,
                client_name=r.client_name,
                expected=expected,
                actual=Decimal("0.00"),
                delta=expected,
                explanation_pt=(
                    f"Recibo {r.receipt_number} (apólice {r.policy_number}, {r.client_name}) cobrado em "
                    f"{r.collected_date.strftime('%d/%m/%Y')} com prémio de {fmt_eur(r.premium)}, mas não aparece no "
                    f"extrato. Comissão em falta: {fmt_pct(rate)} × {fmt_eur(r.premium)} = {fmt_eur(expected)}."
                ),
                explanation_en=(
                    f"Receipt {r.receipt_number} (policy {r.policy_number}, {r.client_name}) collected on "
                    f"{r.collected_date.isoformat()} with premium {fmt_eur(r.premium)} is not on the statement. "
                    f"Missing commission: {fmt_pct(rate)} × {fmt_eur(r.premium)} = {fmt_eur(expected)}."
                ),
                evidence=[f"Recibo: {r.source_ref}", "Extrato: sem linha correspondente", f"Taxa acordada: {fmt_pct(rate)}"],
                severity=severity_for(expected, "missing_commission"),
            )
        )
    for k, n in sorted(no_statement.items()):
        warnings.append(
            f"{display_name[k]}: {n} recibo(s) cobrado(s) mas nenhum extrato carregado para esta seguradora — não verificados."
        )

    order = {t: i for i, t in enumerate(
        ["missing_commission", "rate_mismatch", "amount_mismatch", "premium_mismatch", "duplicate_line", "unknown_policy"])}
    discrepancies.sort(key=lambda d: (d.insurer, order[d.type], d.policy_number, d.receipt_number or "", d.id))
    return MatchOutput(discrepancies, stats, fuzzy_list, pairs, expected_by_ins, warnings)
