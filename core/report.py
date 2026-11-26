"""Per-insurer summaries, PT-PT/EN discrepancy email drafts and CSV export."""
from __future__ import annotations

import csv
import io
from decimal import Decimal
from typing import Iterable

from .fmt import eur, pct, period_label  # noqa: F401  (re-exported for the UI)
from .match import MatchOutput, fmt_eur, fmt_pct  # noqa: F401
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
CLAWBACK_LABEL = {"pt": "Estorno indevido", "en": "Unjustified clawback"}
CLAWBACK_ACTION = {"pt": "Pedir a reposição à seguradora (incluído no email).",
                   "en": "Ask the insurer to reinstate it (in the email)."}


def type_label(d: Discrepancy, lang: str = "pt") -> str:
    if d.is_clawback and d.delta > 0:
        return CLAWBACK_LABEL[lang]
    return (TYPE_LABELS_PT if lang == "pt" else TYPE_LABELS_EN)[d.type]


TYPE_LABELS_EN = {
    "missing_commission": "Missing commission",
    "rate_mismatch": "Wrong rate",
    "amount_mismatch": "Wrong commission amount",
    "duplicate_line": "Duplicate line",
    "unknown_policy": "Not collected by you",
    "premium_mismatch": "Premium differs",
}
# What the broker should do (UI only, never in the insurer email)
ACTIONS_PT = {
    "missing_commission": "Reclamar à seguradora (já incluído no rascunho de email).",
    "rate_mismatch": "Confirmar a taxa no protocolo com a seguradora e reclamar a diferença (incluído no email).",
    "amount_mismatch": "Reclamar a diferença (incluído no email).",
    "premium_mismatch": "Confirmar o prémio cobrado e reclamar a diferença (incluído no email).",
    "duplicate_line": "Não contar com este valor: a seguradora vai estornar. Pode assinalá-lo já no email.",
    "unknown_policy": "Verificar se o recibo foi cobrado diretamente pela seguradora; não contar com este valor até confirmar.",
}
ACTIONS_EN = {
    "missing_commission": "Claim it from the insurer (already in the email draft).",
    "rate_mismatch": "Check the rate in your agreement with the insurer and claim the difference (in the email).",
    "amount_mismatch": "Claim the difference (in the email).",
    "premium_mismatch": "Check the collected premium and claim the difference (in the email).",
    "duplicate_line": "Don't count on this amount: the insurer will claw it back. You can flag it in the email.",
    "unknown_policy": "Check whether the insurer collected the receipt directly; don't count on this amount until confirmed.",
}


def _ref(d: Discrepancy, lang: str) -> str:
    if lang == "pt":
        return (f"recibo n.º {d.receipt_number} (apólice {d.policy_number})" if d.receipt_number
                else f"apólice {d.policy_number}")
    return f"receipt no. {d.receipt_number} (policy {d.policy_number})" if d.receipt_number else f"policy {d.policy_number}"


def email_item(d: Discrepancy, lang: str = "pt") -> str:
    """Insurer-facing sentence for one discrepancy: formal, first person plural, facts only, no internal advice."""
    e = lambda x: eur(x, lang)  # noqa: E731
    p = lambda x: pct(x, lang)  # noqa: E731
    r = _ref(d, lang)
    diff = abs(d.delta)
    if lang == "pt":
        side = "a nosso favor" if d.delta > 0 else "a vosso favor"
        art, em = ("O", "No") if d.receipt_number else ("A", "Na")  # recibo (m.) / apólice (f.)
        if d.is_clawback and d.delta > 0:
            rev = d.reversed_amount if d.reversed_amount is not None else -d.actual
            return (f"{em} {r}, cobrado por nós, consta um estorno de {e(rev)}, ficando a comissão paga em "
                    f"{e(d.actual)} quando a devida é de {e(d.expected)}. Não havendo motivo para a anulação, "
                    f"solicitamos a reposição de {e(d.delta)} a nosso favor.")
        if d.type == "missing_commission":
            return (f"{art} {r}, cobrado por nós com prémio comercial de {e(d.receipt_premium)}, não consta do extrato. "
                    f"Comissão devida: {p(d.agreed_rate)} × {e(d.receipt_premium)} = {e(d.expected)}.")
        if d.type == "rate_mismatch":
            return (f"{em} {r} foi aplicada a taxa de {p(d.stated_rate)}, quando a taxa acordada é de {p(d.agreed_rate)}. "
                    f"Comissão devida: {e(d.expected)}; comissão paga: {e(d.actual)}; diferença de {e(diff)} {side}.")
        if d.type == "amount_mismatch":
            return (f"{em} {r} a comissão paga ({e(d.actual)}) não corresponde a {p(d.agreed_rate)} × "
                    f"{e(d.receipt_premium)} = {e(d.expected)}; diferença de {e(diff)} {side}.")
        if d.type == "premium_mismatch":
            return (f"{em} {r} o extrato considera um prémio de {e(d.statement_premium)}, mas o prémio comercial cobrado "
                    f"foi de {e(d.receipt_premium)}. Comissão devida: {e(d.expected)}; comissão paga: {e(d.actual)}; "
                    f"diferença de {e(diff)} {side}.")
        if d.type == "duplicate_line":
            return (f"{art} {r} consta duas vezes do extrato, pelo que a comissão de {e(d.actual)} foi paga em duplicado. "
                    "Agradecemos a regularização no próximo extrato.")
        if d.is_clawback:
            return (f"No extrato consta um estorno de {e(d.actual)} {'no' if d.receipt_number else 'na'} {r}. Agradecemos que nos indiquem o motivo "
                    "da anulação.")
        return (f"{art} {r}, tomador {d.client_name}, consta do extrato com uma comissão de {e(d.actual)}, mas não temos registo "
                "da cobrança do recibo correspondente. Solicitamos a V. Exas. a confirmação.")
    side = "in our favour" if d.delta > 0 else "in your favour"
    if d.is_clawback and d.delta > 0:
        rev = d.reversed_amount if d.reversed_amount is not None else -d.actual
        return (f"For {r}, collected by us, the statement shows a clawback of {e(rev)}, leaving {e(d.actual)} paid "
                f"against {e(d.expected)} due. As there is no reason for the cancellation, please reinstate "
                f"{e(d.delta)} in our favour.")
    if d.type == "missing_commission":
        return (f"{r[0].upper() + r[1:]}, collected by us with a commercial premium of {e(d.receipt_premium)}, is not on "
                f"the statement. Commission due: {p(d.agreed_rate)} × {e(d.receipt_premium)} = {e(d.expected)}.")
    if d.type == "rate_mismatch":
        return (f"For {r} a rate of {p(d.stated_rate)} was applied, whereas the agreed rate is {p(d.agreed_rate)}. "
                f"Commission due: {e(d.expected)}; paid: {e(d.actual)}; difference of {e(diff)} {side}.")
    if d.type == "amount_mismatch":
        return (f"For {r} the commission paid ({e(d.actual)}) does not equal {p(d.agreed_rate)} × "
                f"{e(d.receipt_premium)} = {e(d.expected)}; difference of {e(diff)} {side}.")
    if d.type == "premium_mismatch":
        return (f"For {r} the statement uses a premium of {e(d.statement_premium)}, but the commercial premium "
                f"collected was {e(d.receipt_premium)}. Commission due: {e(d.expected)}; paid: {e(d.actual)}; "
                f"difference of {e(diff)} {side}.")
    if d.type == "duplicate_line":
        return (f"{r[0].upper() + r[1:]} appears twice on the statement, so the commission of {e(d.actual)} was paid "
                "twice. Please settle it on the next statement.")
    if d.is_clawback:
        return f"The statement shows a clawback of {e(d.actual)} on {r}. Please let us know the reason for the cancellation."
    return (f"{r[0].upper() + r[1:]}, policyholder {d.client_name}, is on the statement with a commission of {e(d.actual)}, but we "
            "have no record of collecting the corresponding receipt. Please confirm.")


def email_draft_pt(insurer: str, period: str, discs: list[Discrepancy], s: InsurerSummary,
                   broker: str = BROKER_DEFAULT) -> str:
    pl = period_label(period)
    if not discs:
        return (
            f"Assunto: Extrato de comissões de {pl} — conferido sem divergências\n\n"
            f"Exmos. Senhores,\n\nConferimos o extrato de comissões de {pl} e não encontrámos divergências. "
            f"Procederemos à emissão da fatura no valor de {eur(s.invoice_amount)}.\n\n"
            f"Com os melhores cumprimentos,\n{broker}"
        )
    body = "\n".join(f"{n}. {email_item(d, 'pt')}" for n, d in enumerate(discs, 1))
    net = s.net_claim
    net_txt = (f"o valor líquido a regularizar a nosso favor é de {eur(net)}" if net > 0 else
               f"o valor líquido a regularizar a vosso favor é de {eur(-net)}" if net < 0 else
               "os valores a regularizar compensam-se")
    return (
        f"Assunto: Divergências no extrato de comissões de {pl} — {broker}\n\n"
        f"Exmos. Senhores,\n\n"
        f"Na conferência do extrato de comissões de {pl} da {insurer} com os recibos por nós cobrados, "
        f"identificámos as seguintes divergências:\n\n{body}\n\n"
        + (f"Em resumo, {eur(s.owed_to_broker)} a nosso favor e {eur(s.overpaid_by_insurer)} a vosso favor; {net_txt}.\n\n"
           if s.overpaid_by_insurer and s.owed_to_broker else f"Em resumo, {net_txt}.\n\n") +
        f"Agradecemos a V. Exas. a verificação e o envio de um extrato retificativo ou nota de regularização. "
        f"Ficamos ao dispor para enviar os comprovativos de cobrança.\n\n"
        f"Com os melhores cumprimentos,\n{broker}"
    )


def email_draft_en(insurer: str, period: str, discs: list[Discrepancy], s: InsurerSummary,
                   broker: str = BROKER_DEFAULT) -> str:
    pl = period_label(period, "en")
    if not discs:
        return (
            f"Subject: Commission statement for {pl} — reconciled, no differences\n\nDear Sir or Madam,\n\n"
            f"We have reconciled the {pl} commission statement and found no differences. "
            f"We will issue the invoice for {eur(s.invoice_amount, 'en')}.\n\nKind regards,\n{broker}"
        )
    body = "\n".join(f"{n}. {email_item(d, 'en')}" for n, d in enumerate(discs, 1))
    net = s.net_claim
    net_txt = (f"the net amount to settle in our favour is {eur(net, 'en')}" if net > 0 else
               f"the net amount to settle in your favour is {eur(-net, 'en')}" if net < 0 else "the amounts offset")
    return (
        f"Subject: Differences in the {pl} commission statement — {broker}\n\nDear Sir or Madam,\n\n"
        f"Reconciling the {pl} commission statement from {insurer} against the receipts we collected, "
        f"we found the following differences:\n\n{body}\n\n"
        + (f"In summary, {eur(s.owed_to_broker, 'en')} in our favour and {eur(s.overpaid_by_insurer, 'en')} in your "
           f"favour; {net_txt}.\n\n" if s.overpaid_by_insurer and s.owed_to_broker else f"In summary, {net_txt}.\n\n") +
        f"Please review and send a corrected statement or settlement note. We can provide proof of collection.\n\n"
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


IMPORTANT_WARNING_MARKERS = ("NÃO conferid", "ignorad", "não lida", "difere do TOTAL", "não foi possível",
                             "danificado", "vazio", "digitalizado", "repetid", "excluíd", "estorno", "Sem taxa",
                             "período diferente", "não identificada", "rejeitadas")


def is_important_warning(w: str) -> bool:
    """Warnings that change what the broker should trust in the result (shown expanded in the UI)."""
    return any(m.lower() in w.lower() for m in IMPORTANT_WARNING_MARKERS)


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
