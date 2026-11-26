"""Matching of statement lines to receipts and discrepancy detection (SPEC 'Matching rules')."""
from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Optional

from rapidfuzz import fuzz
from rapidfuzz.utils import default_process

from . import fmt as _fmt
from .models import CommissionLine, Discrepancy, FuzzyMatch, MatchStats, Receipt, money
from .normalize import norm_insurer, norm_policy, norm_text
from .rates import RateTable

EXACT_PREMIUM_TOL = Decimal("0.01")
PREMIUM_PCT_TOL = Decimal("0.01")  # 1%
RATE_TOL = Decimal("0.0005")
AMOUNT_TOL = Decimal("0.02")
NAME_SIM_MIN = 85


def fmt_eur(d: Optional[Decimal]) -> str:
    """PT format: 1.234,56 € (single formatter lives in core.fmt)."""
    return _fmt.eur(money(d)) if d is not None else "—"


def fmt_pct(r: Optional[Decimal]) -> str:
    return _fmt.pct(r)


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


def _clawback_collected(k: str, insurer: str, line: CommissionLine, delta: Decimal, expected: Decimal,
                        amt: Decimal, evidence: list[str], rec: Optional[Receipt] = None,
                        rate: Optional[Decimal] = None, reversed_amt: Optional[Decimal] = None) -> Discrepancy:
    """Net shortfall on a receipt the broker COLLECTED, caused by an estorno (negative line): the reversal is not
    justified by the collection, so the shortfall is owed back to the broker (delta > 0). Only used with a matched
    receipt (BE-R3-03). `amt` = net commission paid on the receipt; `reversed_amt` = estorno total (positive)."""
    rev = money(reversed_amt if reversed_amt is not None else -amt)
    return Discrepancy(
        id=_did("clawback", k, line.policy_number, line.receipt_number or "", line.source_ref),
        type="amount_mismatch", insurer=insurer, policy_number=line.policy_number,
        receipt_number=line.receipt_number or (rec.receipt_number if rec else None),
        client_name=line.client_name or (rec.client_name if rec else ""),
        expected=expected, actual=amt, delta=money(delta), is_clawback=True, reversed_amount=rev,
        statement_premium=line.premium, receipt_premium=rec.premium if rec else None, agreed_rate=rate,
        explanation_pt=(f"Estorno de {fmt_eur(rev)} num recibo que consta como cobrado por si. Comissão devida: "
                        f"{fmt_eur(expected)}; paga (líquida, após o estorno): {fmt_eur(amt)}. A anulação não se "
                        f"justifica: a pedir a reposição de {fmt_eur(delta)} (a seu favor)."),
        explanation_en=(f"Clawback of {_fmt.eur(rev, 'en')} on a receipt you collected. Commission due: "
                        f"{_fmt.eur(expected, 'en')}; paid (net, after the clawback): {_fmt.eur(amt, 'en')}. The "
                        f"reversal is not justified: ask for {_fmt.eur(delta, 'en')} back (in your favour)."),
        evidence=evidence, severity=severity_for(delta, "amount_mismatch"))


def _net_per_receipt(lines: list[CommissionLine]) -> tuple[list[CommissionLine], dict[int, dict]]:
    """BE-R3-02..04: all statement lines of one (insurer, receipt no.) are netted into one line before any rule runs
    (insurer corrections/'acertos', pay-and-reverse pairs, refunds). Groups of IDENTICAL positive lines are left as
    they are, so the duplicate rule still reports them. Returns (lines, info by id(netted line))."""
    groups: dict[tuple, list[CommissionLine]] = {}
    order: list = []
    by_policy: dict[tuple, list[tuple]] = {}  # (insurer, norm policy) -> group keys
    loose_neg: list[CommissionLine] = []
    review: set[int] = set()
    for l in lines:
        if not l.receipt_number:
            if l.commission_amount < 0:
                loose_neg.append(l)  # decided below: attach to its receipt's group if unambiguous
            order.append(l)
            continue
        # BE-R4-01: receipt numbers normalised like policy numbers ('011459661' == '11459661')
        key = (norm_insurer(l.insurer), norm_policy(l.receipt_number))
        if key not in groups:
            groups[key] = []
            order.append(key)
            by_policy.setdefault((key[0], norm_policy(l.policy_number)), []).append(key)
        groups[key].append(l)
    attached: set[int] = set()
    for l in loose_neg:
        cands = by_policy.get((norm_insurer(l.insurer), norm_policy(l.policy_number)), [])
        same_prem = [k for k in cands
                     if any(within_pct(abs(x.premium), abs(l.premium), PREMIUM_PCT_TOL) for x in groups[k])]
        if len(same_prem) == 1:  # BE-F-01: only an unambiguous (insurer, policy, |premium|) pairing is netted
            groups[same_prem[0]].append(l)
            attached.add(id(l))
        elif cands:
            review.add(id(l))  # reversal on a policy with paid receipts but no clear pairing -> needs review
    order = [o for o in order if not (isinstance(o, CommissionLine) and id(o) in attached)]
    out: list[CommissionLine] = []
    info: dict[int, dict] = {}
    for item in order:
        if isinstance(item, CommissionLine):
            out.append(item)
            continue
        g = groups[item]
        amts = {money(l.commission_amount) for l in g}
        if len(g) == 1 or (len(amts) == 1 and next(iter(amts)) > 0):
            out.extend(g)  # single line, or exact duplicates (reported by the duplicate rule)
            continue
        pos = [l for l in g if l.commission_amount > 0]
        base = max(pos, key=lambda l: l.commission_amount) if pos else g[0]
        net = money(sum((l.commission_amount for l in g), Decimal("0")))
        neg = money(-sum((l.commission_amount for l in g if l.commission_amount < 0), Decimal("0")))
        refs = [l.source_ref for l in g]
        nl = base.model_copy(update={"commission_amount": net, "source_ref": " + ".join(refs)})
        info[id(nl)] = {"has_neg": neg > 0, "reversed": neg, "refs": refs, "n": len(g)}
        out.append(nl)
    for l in out:
        if id(l) in review:
            info[id(l)] = {"review": True}
    return out, info


def reconcile_lines(lines: list[CommissionLine], receipts: list[Receipt], rates: RateTable,
                    unreadable: Optional[list[dict]] = None,
                    period_of: Optional[dict[str, str]] = None) -> MatchOutput:
    """Deterministic: same inputs (same order) -> same output.

    `unreadable`: statement rows that exist but could not be read (see extract.RowMeta). Their receipts are set
    aside (warning) instead of being reported as missing commissions.
    `period_of`: insurer key -> statement period ("*" = default). Receipts of another period are still matched (late
    receipts paid this month are fine) but are never claimed as missing commission."""
    period_of = period_of or {}

    def other_period(r: Receipt) -> bool:
        ref = period_of.get(norm_insurer(r.insurer), period_of.get("*", ""))
        return bool(r.period and ref and r.period != ref)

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
    # BE-R3-01: with a multi-month receipts export, in-period receipts are always tried first
    for idx_map in (by_recno, by_recno_norm, by_policy, by_policy_norm):
        for key_ in idx_map:
            idx_map[key_].sort(key=lambda i: (other_period(receipts[i]), i))
    used: set[int] = set()

    def first_free(cands: list[int], pred=lambda i: True) -> Optional[int]:
        for i in cands:
            if i not in used and pred(i):
                return i
        return None

    def agreed_rate(line: Optional[CommissionLine], rec: Optional[Receipt]) -> Optional[Decimal]:
        """The broker's own receipt LOB decides the agreed rate; the insurer's ramo is only a fallback."""
        lob_candidates = []
        if rec is not None and rec.line_of_business != "other":
            lob_candidates.append(rec.line_of_business)
        if line is not None and line.line_of_business != "other":
            lob_candidates.append(line.line_of_business)
        ins = (line or rec).insurer
        for lob in lob_candidates or ["other"]:
            r = rates.get(ins, lob)
            if r is not None:
                return r
        return None

    for u in unreadable or []:
        k = norm_insurer(u["insurer"])
        idx = None
        if u.get("receipt_number"):
            idx = first_free(by_recno.get((k, str(u["receipt_number"]).strip().upper()), []))
        if idx is None and u.get("policy_number"):
            c = [i for i in by_policy_norm.get((k, norm_policy(u["policy_number"])), []) if i not in used]
            idx = c[0] if len(c) == 1 else None
        if idx is not None:
            used.add(idx)
            warnings.append(f"Recibo {receipts[idx].receipt_number} ({receipts[idx].policy_number}): a linha "
                            f"correspondente do extrato está ilegível ({u['source_ref']}) — não conferido, verifique à mão.")

    seen_keys: dict[tuple, CommissionLine] = {}
    pending: list[CommissionLine] = []
    expected_by_ins: dict[str, Decimal] = {}
    stats = MatchStats()

    lines, netinfo = _net_per_receipt(lines)
    for line in lines:
        k = norm_insurer(line.insurer)
        if netinfo.get(id(line), {}).get("review"):
            stats.unmatched_lines += 1
            warnings.append(f"{display_name[k]}: estorno de {fmt_eur(line.commission_amount)} sem n.º de recibo na apólice "
                            f"{line.policy_number} ({line.source_ref}) — confirme a que recibo corresponde. A rever: "
                            "não incluído na reclamação nem no email.")
            continue
        # ---- duplicates ----
        if not line.receipt_number:
            pending.append(line)  # no-receipt-no. duplicates are decided after matching (monthly instalments)
            continue
        dkey = (k, "R", line.receipt_number.strip().upper())
        if dkey in seen_keys:
            first = seen_keys[dkey]
            amt = money(line.commission_amount)
            if amt < 0 and first.commission_amount > 0:
                # BE-R-03: estorno of a receipt the statement itself paid (and the broker collected): ask for it back
                discrepancies.append(_clawback_collected(k, display_name[k], line, -amt, Decimal("0.00"), amt,
                                                         [f"Pagamento: {first.source_ref}", f"Estorno: {line.source_ref}"]))
                continue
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
                        f"the statement. Commission of {_fmt.eur(amt, 'en')} was paid twice (in the insurer's favour)."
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
        cands_in = [i for i in cands if not other_period(receipts[i])]
        if cands_in:  # BE-R4-02: other-month twins don't make an in-period receipt ambiguous
            cands = cands_in
        if len(cands) == 1:
            idx = cands[0]
            used.add(idx)
            fz = receipts[idx].policy_number.strip().upper() != line.policy_number.strip().upper()
            assigned[id(line)] = (idx, fz, "apólice", name_similarity(line.client_name, receipts[idx].client_name))

    nr_seen: dict[tuple, CommissionLine] = {}
    for line in pending:
        k = norm_insurer(line.insurer)
        hit = assigned.get(id(line))
        idx, is_fuzzy, how, score = hit if hit else (None, False, "", 0.0)
        nr_key = None
        if not line.receipt_number:
            nr_key = (k, norm_policy(line.policy_number), money(line.premium), money(line.commission_amount))
        if idx is None and nr_key is not None and nr_key in nr_seen:
            # same policy/premium/commission again and no free receipt left for it -> duplicate
            first = nr_seen[nr_key]
            amt = money(line.commission_amount)
            discrepancies.append(Discrepancy(
                id=_did("duplicate_line", k, line.policy_number, "", line.source_ref), type="duplicate_line",
                insurer=display_name[k], policy_number=line.policy_number, receipt_number=None,
                client_name=line.client_name, expected=Decimal("0.00"), actual=amt, delta=-amt,
                explanation_pt=(f"Linha duplicada: a apólice {line.policy_number} aparece outra vez com o mesmo prémio "
                                f"e comissão, sem recibo cobrado que a justifique. {fmt_eur(amt)} pagos em duplicado."),
                explanation_en=(f"Duplicate line: policy {line.policy_number} appears again with the same premium and "
                                f"commission and no collected receipt to justify it. {_fmt.eur(amt, 'en')} paid twice."),
                evidence=[f"1.ª ocorrência: {first.source_ref}", f"Duplicado: {line.source_ref}"],
                severity=severity_for(-amt, "duplicate_line"), statement_premium=line.premium,
                is_clawback=amt < 0))
            continue
        if nr_key is not None:
            nr_seen.setdefault(nr_key, line)
        ni_u = netinfo.get(id(line))
        if idx is None and ni_u and abs(line.commission_amount) <= AMOUNT_TOL:
            # paid and reversed in the same statement for a receipt the broker never collected: no effect (BE-R3-03)
            stats.unmatched_lines += 1
            warnings.append(f"{display_name[k]}: recibo {line.receipt_number} (apólice {line.policy_number}) pago e "
                            "estornado no mesmo extrato — sem efeito, nada a reclamar.")
            continue
        if idx is None and line.commission_amount < 0:
            # Estorno (clawback) line for a receipt the broker does not hold: informational, never "owed".
            stats.unmatched_lines += 1
            amt = money(line.commission_amount)
            warnings.append(f"{display_name[k]}: estorno de {fmt_eur(amt)} na apólice {line.policy_number} "
                            f"({line.source_ref}) sem recibo correspondente — confirme o estorno; não entra no valor a receber.")
            discrepancies.append(Discrepancy(
                id=_did("unknown_policy", k, line.policy_number, line.receipt_number or "", line.source_ref),
                type="unknown_policy", insurer=display_name[k], policy_number=line.policy_number,
                receipt_number=line.receipt_number, client_name=line.client_name, expected=None, actual=amt,
                delta=Decimal("0.00"),
                explanation_pt=(f"Estorno (linha negativa) de {fmt_eur(amt)} na apólice {line.policy_number} "
                                f"({line.client_name}), sem recibo correspondente nos seus recibos cobrados. Confirme se "
                                "a anulação é devida. Não é contado como valor a receber."),
                explanation_en=(f"Clawback (negative line) of {_fmt.eur(amt, 'en')} on policy {line.policy_number} "
                                f"({line.client_name}) with no matching collected receipt. Check whether the cancellation "
                                "is justified. Not counted as owed."),
                evidence=[f"Extrato: {line.source_ref}", "Recibos: sem correspondência"],
                severity="low", statement_premium=line.premium, is_clawback=True))
            continue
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
                        f"{_fmt.eur(amt, 'en')}, but there is no matching collected receipt in your system. Commission paid "
                        "without a collection is likely to be clawed back by the insurer; confirm before invoicing."
                    ),
                    evidence=[f"Extrato: {line.source_ref}", "Recibos: sem correspondência"],
                    severity=severity_for(amt, "unknown_policy"),
                    statement_premium=line.premium,
                    stated_rate=line.commission_rate,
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
        evidence = [f"Extrato: {line.source_ref}", f"Recibo: {rec.source_ref}", f"Correspondência por: {how}"]
        if line.line_of_business not in ("other", rec.line_of_business) and rec.line_of_business != "other":
            evidence.append(f"Ramo diferente: extrato '{line.line_of_business}', recibos '{rec.line_of_business}' "
                            "(usada a taxa do ramo dos seus recibos)")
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
            statement_premium=line.premium,
            receipt_premium=rec.premium,
            stated_rate=line.commission_rate,
            agreed_rate=rate,
            is_clawback=amt < 0,
        )
        ev_rate = f"Taxa acordada: {fmt_pct(rate)}"
        ni = netinfo.get(id(line))
        if amt < 0 or (ni and ni["has_neg"]):
            # estorno on a receipt the broker collected (netted with any payment of the same receipt)
            if ni:
                evidence = [f"Extrato: {r_}" for r_ in ni["refs"]] + evidence[1:]
            if abs(delta) <= AMOUNT_TOL:
                continue  # net result equals what is due (acerto / refund consistent): nothing to flag
            if delta > 0:
                discrepancies.append(_clawback_collected(
                    k, display_name[k], line, delta, expected, amt, evidence + [ev_rate], rec=rec, rate=rate,
                    reversed_amt=ni["reversed"] if ni else -amt))
                continue
            # net still above what is due -> normal rules below (amount_mismatch, in the insurer's favour)

        if abs(delta) <= AMOUNT_TOL and (not within_pct(line.premium, rec.premium, PREMIUM_PCT_TOL) or
                                          (line.commission_rate is not None and abs(line.commission_rate - rate) > RATE_TOL)):
            # BE-17: premium/rate printed differently but the commission paid is exactly what is due -> note, no flag
            warnings.append(f"{display_name[k]}: apólice {line.policy_number} — prémio ou taxa do extrato diferente do "
                            "esperado, mas a comissão paga está certa; nada a reclamar.")
            continue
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
                        f"Statement premium ({_fmt.eur(line.premium, 'en')}) differs from the collected premium "
                        f"({_fmt.eur(rec.premium, 'en')}). Commission due on the collected premium at {_fmt.pct(rate, 'en')}: "
                        f"{_fmt.eur(expected, 'en')}; paid: {_fmt.eur(amt, 'en')}."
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
                        f"Rate applied {_fmt.pct(line.commission_rate, 'en')} instead of the agreed {_fmt.pct(rate, 'en')} on a "
                        f"premium of {_fmt.eur(rec.premium, 'en')}. Due: {_fmt.eur(expected, 'en')}; paid: {_fmt.eur(amt, 'en')}."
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
                            f"Comissão paga {fmt_eur(amt)} não corresponde à comissão devida: taxa acordada {fmt_pct(rate)} × "
                            f"prémio cobrado {fmt_eur(rec.premium)} = {fmt_eur(expected)}."
                        ),
                        explanation_en=(
                            f"Commission paid {_fmt.eur(amt, 'en')} does not equal the commission due: agreed rate "
                            f"{_fmt.pct(rate, 'en')} × collected premium {_fmt.eur(rec.premium, 'en')} = {_fmt.eur(expected, 'en')}."
                        ),
                        evidence=evidence + [ev_rate],
                        severity=severity_for(delta, "amount_mismatch"),
                        **base,
                    )
                )

    # ---- receipts with no statement line ----
    no_statement: dict[str, int] = {}
    excluded_other_period: dict[str, int] = {}
    late_paid = sum(1 for _l, r, _f in pairs if other_period(r))
    for i, r in enumerate(receipts):
        if i in used:
            continue
        k = norm_insurer(r.insurer)
        if other_period(r):
            excluded_other_period[r.period] = excluded_other_period.get(r.period, 0) + 1
            continue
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
                    f"{r.collected_date.strftime('%d %b %Y')} with premium {_fmt.eur(r.premium, 'en')} is not on the statement. "
                    f"Missing commission: {_fmt.pct(rate, 'en')} × {_fmt.eur(r.premium, 'en')} = {_fmt.eur(expected, 'en')}."
                ),
                evidence=[f"Recibo: {r.source_ref}", "Extrato: sem linha correspondente", f"Taxa acordada: {fmt_pct(rate)}"],
                severity=severity_for(expected, "missing_commission"),
                receipt_premium=r.premium,
                agreed_rate=rate,
            )
        )
    if excluded_other_period:
        det = ", ".join(f"{n} de {p}" for p, n in sorted(excluded_other_period.items()))
        warnings.append(f"Recibos de outros períodos excluídos da conferência: {det}.")
    if late_paid:
        warnings.append(f"{late_paid} recibo(s) cobrado(s) noutro mês e pago(s) neste extrato — normal, conferido(s) como os restantes.")
    for k, n in sorted(no_statement.items()):
        warnings.append(
            f"{display_name[k]}: {n} recibo(s) cobrado(s) mas nenhum extrato carregado para esta seguradora — não verificados."
        )

    order = {t: i for i, t in enumerate(
        ["missing_commission", "rate_mismatch", "amount_mismatch", "premium_mismatch", "duplicate_line", "unknown_policy"])}
    discrepancies.sort(key=lambda d: (d.insurer, order[d.type], d.policy_number, d.receipt_number or "", d.id))
    return MatchOutput(discrepancies, stats, fuzzy_list, pairs, expected_by_ins, warnings)
