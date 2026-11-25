"""Per-insurer summaries, PT-PT/EN discrepancy email drafts and CSV export."""
from __future__ import annotations

import csv
import io
from decimal import Decimal
from typing import Iterable

from .match import MatchOutput, fmt_eur, fmt_pct  # noqa: F401  (fmt_pct re-exported for the UI)
from .models import CommissionLine, Discrepancy, InsurerSummary, Receipt, Totals, money
from .normalize import norm_insurer

BROKER_DEFAULT = "Mediadora Silva & Filhos, Lda"

TYPE_LABELS_PT = {
    "missing_commission": "Comissão em falta",
    "rate_mismatch": "Taxa errada",
    "amount_mismatch": "Valor de comissão errado",
    "duplicate_line": "Linha duplicada",
    "unknown_policy": "Apólice sem recibo cobrado",
    "premium_mismatch": "Prémio diferente",
}
TYPE_LABELS_EN = {
    "missing_commission": "Missing commission",
    "rate_mismatch": "Wrong rate",
    "amount_mismatch": "Wrong commission amount",
    "duplicate_line": "Duplicate line",
    "unknown_policy": "Policy without collected receipt",
    "premium_mismatch": "Premium differs",
}
MONTHS_PT = ["janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto", "setembro",
             "outubro", "novembro", "dezembro"]
MONTHS_EN = ["January", "February", "March", "April", "May", "June", "July", "August", "September",
             "October", "November", "December"]


def period_label(period: str, lang: str = "pt") -> str:
    try:
        y, m = period.split("-")
        return f"{MONTHS_PT[int(m) - 1]} de {y}" if lang == "pt" else f"{MONTHS_EN[int(m) - 1]} {y}"
    except Exception:
        return period


def email_draft_pt(insurer: str, period: str, discs: list[Discrepancy], s: InsurerSummary,
                   broker: str = BROKER_DEFAULT) -> str:
    if not discs:
        return (
            f"Assunto: Extrato de comissões {period} — conferido sem divergências\n\n"
            f"Exmos. Senhores,\n\nConferimos o extrato de comissões de {period_label(period)} e não encontrámos "
            f"divergências. Emitiremos a fatura no valor de {fmt_eur(s.invoice_amount)}.\n\n"
            f"Com os melhores cumprimentos,\n{broker}"
        )
    lines = []
    for n, d in enumerate(discs, 1):
        ref = f"apólice {d.policy_number}" + (f", recibo {d.receipt_number}" if d.receipt_number else "")
        sign = "a nosso favor" if d.delta > 0 else ("a vosso favor" if d.delta < 0 else "")
        lines.append(f"{n}. {TYPE_LABELS_PT[d.type]} — {ref}: {d.explanation_pt} Diferença: {fmt_eur(abs(d.delta))} {sign}.".rstrip())
    body = "\n".join(lines)
    return (
        f"Assunto: Divergências no extrato de comissões {period} — {broker}\n\n"
        f"Exmos. Senhores,\n\n"
        f"Na conferência do extrato de comissões de {period_label(period)} da {insurer} com os recibos "
        f"cobrados pela nossa mediadora, identificámos as seguintes divergências:\n\n{body}\n\n"
        f"Resumo: {fmt_eur(s.owed_to_broker)} a nosso favor; {fmt_eur(s.overpaid_by_insurer)} a vosso favor "
        f"(valor líquido a regularizar: {fmt_eur(s.net_claim)}).\n\n"
        f"Agradecemos a verificação e a emissão de um extrato retificativo ou nota de regularização. "
        f"Ficamos disponíveis para enviar os comprovativos de cobrança.\n\n"
        f"Com os melhores cumprimentos,\n{broker}"
    )


def email_draft_en(insurer: str, period: str, discs: list[Discrepancy], s: InsurerSummary,
                   broker: str = BROKER_DEFAULT) -> str:
    if not discs:
        return (
            f"Subject: Commission statement {period} — reconciled, no differences\n\nDear Sirs,\n\n"
            f"We have reconciled the {period_label(period, 'en')} commission statement and found no differences. "
            f"We will issue the invoice for {fmt_eur(s.invoice_amount)}.\n\nKind regards,\n{broker}"
        )
    lines = []
    for n, d in enumerate(discs, 1):
        ref = f"policy {d.policy_number}" + (f", receipt {d.receipt_number}" if d.receipt_number else "")
        sign = "in our favour" if d.delta > 0 else ("in your favour" if d.delta < 0 else "")
        lines.append(f"{n}. {TYPE_LABELS_EN[d.type]} — {ref}: {d.explanation_en} Difference: {fmt_eur(abs(d.delta))} {sign}.".rstrip())
    return (
        f"Subject: Differences in commission statement {period} — {broker}\n\nDear Sirs,\n\n"
        f"Reconciling the {period_label(period, 'en')} commission statement from {insurer} against the receipts "
        f"we collected, we found the following differences:\n\n" + "\n".join(lines) + "\n\n"
        f"Summary: {fmt_eur(s.owed_to_broker)} in our favour; {fmt_eur(s.overpaid_by_insurer)} in your favour "
        f"(net to settle: {fmt_eur(s.net_claim)}).\n\n"
        f"Please review and issue a corrected statement or settlement note. We can provide proof of collection.\n\n"
        f"Kind regards,\n{broker}"
    )


def build_summaries(period: str, lines: list[CommissionLine], receipts: list[Receipt], m: MatchOutput,
                    files_by_insurer: dict[str, list[str]], broker: str = BROKER_DEFAULT
                    ) -> tuple[list[InsurerSummary], Totals]:
    keys: dict[str, str] = {}
    for l in lines:
        keys.setdefault(norm_insurer(l.insurer), l.insurer)
    out: list[InsurerSummary] = []
    for k, name in sorted(keys.items(), key=lambda kv: kv[1]):
        ins_lines = [l for l in lines if norm_insurer(l.insurer) == k]
        discs = [d for d in m.discrepancies if norm_insurer(d.insurer) == k]
        stmt = money(sum((l.commission_amount for l in ins_lines), Decimal("0")))
        owed = money(sum((d.delta for d in discs if d.delta > 0), Decimal("0")))
        over = money(-sum((d.delta for d in discs if d.delta < 0), Decimal("0")))
        s = InsurerSummary(
            insurer=name,
            period=period,
            statement_files=files_by_insurer.get(k, []),
            line_count=len(ins_lines),
            receipt_count=sum(1 for r in receipts if norm_insurer(r.insurer) == k),
            statement_total=stmt,
            expected_total=money(m.expected_by_insurer.get(k, Decimal("0"))),
            owed_to_broker=owed,
            overpaid_by_insurer=over,
            net_claim=owed - over,
            invoice_amount=stmt,
            discrepancy_count=len(discs),
        )
        s.email_draft_pt = email_draft_pt(name, period, discs, s, broker)
        s.email_draft_en = email_draft_en(name, period, discs, s, broker)
        out.append(s)
    totals = Totals(
        statement_total=money(sum((s.statement_total for s in out), Decimal("0"))),
        expected_total=money(sum((s.expected_total for s in out), Decimal("0"))),
        owed_to_broker=money(sum((s.owed_to_broker for s in out), Decimal("0"))),
        overpaid_by_insurer=money(sum((s.overpaid_by_insurer for s in out), Decimal("0"))),
    )
    return out, totals


CSV_COLUMNS = ["id", "seguradora", "tipo", "apolice", "recibo", "tomador", "esperado", "pago", "diferenca",
               "gravidade", "explicacao", "evidencia"]


def discrepancies_csv(discs: Iterable[Discrepancy]) -> str:
    """CSV for Excel PT: ';' delimiter, decimal comma, UTF-8 with BOM (callers encode with utf-8-sig)."""
    buf = io.StringIO()
    w = csv.writer(buf, delimiter=";", lineterminator="\r\n")
    w.writerow(CSV_COLUMNS)

    def num(d):
        return "" if d is None else str(money(d)).replace(".", ",")

    for d in discs:
        w.writerow([d.id, d.insurer, TYPE_LABELS_PT[d.type], d.policy_number, d.receipt_number or "", d.client_name,
                    num(d.expected), num(d.actual), num(d.delta), d.severity, d.explanation_pt, " | ".join(d.evidence)])
    return buf.getvalue()
