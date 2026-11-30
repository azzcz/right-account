"""Retention: a transparent churn-risk score (0-100) per client from the portfolio export + client emails.

Every point is explained: each signal is listed with its points and its evidence (which policy, which email).
No sensitive data, no health inference (the line 'Saúde' is never a signal), and nothing is automated: the broker
reads the score, the suggested action and the draft, and decides.

€ at risk = annual commission of the client's ACTIVE policies (premium x agreed rate of that policy's insurer for
that line; the lowest agreed rate for the line if the insurer has none), Decimal, HALF_UP to the cent.
"""
from __future__ import annotations

import json
import re
from datetime import date, timedelta
from decimal import Decimal
from typing import Optional

from pydantic import BaseModel, Field

from . import fmt
from . import llm as _llm
from .book import BROKER, Book, Client, ai_rewrite, money, rate_for
from .normalize import norm_policy, norm_text
from .rates import RateTable

# ---- signal catalogue: code -> points. Change weights here only. ----
POINTS = {
    "premium_up_20": 25,   # renewal premium up more than 20 % on an active policy (price shock)
    "premium_up_10": 15,   # renewal premium up more than 10 % (and at most 20 %)
    "unpaid_2": 20,        # 2+ unpaid or returned receipts in the last 12 months
    "unpaid_1": 10,        # 1 unpaid or returned receipt in the last 12 months
    "cancelled_12m": 20,   # a policy was cancelled in the last 12 months (the client is already leaving)
    "email_cancel": 35,    # an email asks to cancel / for the cancellation form
    "email_price": 25,     # an email complains about price
    "email_service": 20,   # an email complains about service
    "claim_12m": 10,       # a claim in the last 12 months (claims are a classic switching moment)
    "single_policy": 5,    # only one active policy (nothing ties the client to us)
    "short_tenure": 10,    # client for less than 2 years
}
HIGH, MEDIUM = 60, 35  # bands: high >= 60, medium >= 35, low < 35

# Deterministic PT+EN intent classifier (accents removed, lower case). Cancellation phrases preceded by a
# negation ("não quero cancelar") are ignored.
_KW = {
    "cancel": r"\banula(r|cao|cao da apolice)\b|\bcancela(r|mento)\b|\brescind|\brescisao\b|\bdenuncia(r)? (o|do) contrato"
              r"|\bnao (quero )?renovar\b|\bcancel(lation|ling)?\b|\bterminate my\b|\bdo not renew\b",
    "price": r"\bmuito car[oa]s?\b|\bcar[oa] demais\b|\bmais barat|\baumento\b|\bsubiu\b|\bsubida\b|\bpreco\b"
             r"|\bexpensive\b|\bcheaper\b|\bprice (increase|rise)\b",
    "service": r"\breclama(cao|r)\b|\binsatisfeit|\bpessim|\bninguem (me )?(respondeu|responde)\b|\bsem resposta\b"
               r"|\bcomplaint\b|\bdisappointed\b|\bunacceptable\b|\bno (reply|answer)\b",
}
_NEG = re.compile(r"\b(nao|not|never|nunca|don't|dont)\s+(\w+\s+){0,2}$")
EMAIL_SIGNAL = {"cancel": "email_cancel", "price": "email_price", "service": "email_service"}
INTENT_EN = {"cancel": "cancellation intent", "price": "price complaint", "service": "service complaint"}
INTENT_PT = {"cancel": "intenção de anular", "price": "queixa de preço", "service": "reclamação de serviço"}
DISCLAIMER_EN = "Decision support only: the broker decides. Nothing is sent or changed automatically."
DISCLAIMER_PT = "Apoio à decisão: quem decide é o mediador. Nada é enviado nem alterado automaticamente."


class Signal(BaseModel):
    code: str
    points: int
    label_en: str
    label_pt: str
    evidence: str = ""


class ClientRisk(BaseModel):
    client_id: str
    client_name: str
    client_type: str
    score: int
    band: str  # high | medium | low
    signals: list[Signal] = Field(default_factory=list)
    eur_at_risk: Decimal
    annual_premium: Decimal
    n_active: int
    main_insurer: str = ""
    policies: list[str] = Field(default_factory=list)  # "AU-0123 · Automóvel · Atlântica Seguros"
    action: str  # call | review_premium | retention_message
    action_en: str
    action_pt: str
    draft_pt: str
    draft_en: str
    draft_method: str = "template"


class EmailNote(BaseModel):
    subject: str
    client_id: str = ""
    sender: str = ""
    date: str = ""
    body: str = ""  # plain text, trimmed: shown to the broker as context for the score
    intents: list[str] = Field(default_factory=list)
    method: str = "keywords"  # keywords | ai | keywords (AI unavailable)


class ChurnResult(BaseModel):
    as_of: date
    n_clients: int
    clients: list[ClientRisk]  # every client with score > 0, highest first
    n_high: int
    n_medium: int
    eur_at_risk_flagged: Decimal  # high + medium
    eur_at_risk_high: Decimal
    emails_read: int = 0
    emails_matched: int = 0
    email_method: str = "keywords"
    emails: list[EmailNote] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    disclaimer_en: str = DISCLAIMER_EN
    disclaimer_pt: str = DISCLAIMER_PT


def classify_keywords(text: str) -> list[str]:
    t = norm_text(text or "")
    out = []
    for intent, rx in _KW.items():
        for m in re.finditer(rx, t):
            if intent == "cancel" and _NEG.search(t[max(0, m.start() - 40):m.start()]):
                continue
            out.append(intent)
            break
    return out


def classify_ai(text: str, cfg) -> Optional[list[str]]:
    """AI classifier (optional). Returns None on any failure so the caller falls back to keywords."""
    system = ("Classify a client's email to an insurance broker. Answer ONLY a JSON list with zero or more of: "
              '"cancel" (wants to cancel / asks for the cancellation form), "price" (complains about price), '
              '"service" (complains about service). Neutral emails: [].')
    try:
        raw = _llm.complete(cfg, system, text[:4000], max_tokens=50).strip()
        m = re.search(r"\[.*?\]", raw, re.S)
        vals = json.loads(m.group(0)) if m else None
        if not isinstance(vals, list) or not all(v in _KW for v in vals):
            return None
        return sorted(set(vals), key=list(_KW).index)
    except Exception:
        return None


def _match_client(msg: dict, clients: list[Client]) -> Optional[Client]:
    text = f"{msg.get('subject', '')} {msg.get('body', '')}"
    tokens = {norm_policy(tok) for tok in re.findall(r"[A-Za-z]{0,3}-?\d{5,}", text)}
    tokens.discard("")
    for c in clients:
        if any(norm_policy(p.policy) in tokens for p in c.policies):
            return c
    sender = re.sub(r"<.*?>", "", msg.get("sender", "")).strip().strip('"')
    sn = norm_text(sender)
    if sn:
        hits = [c for c in clients if norm_text(c.name) == sn]
        if len(hits) == 1:  # an ambiguous name is never guessed
            return hits[0]
    return None


def _pct(x: Decimal, lang: str) -> str:
    return fmt.number(x * 100, 1, lang) + " %"


def _greeting(c: Client) -> str:
    return "Exmos. Senhores," if c.type == "empresa" else f"Exmo(a). Senhor(a) {c.name},"


def _greeting_en(c: Client) -> str:
    return "Dear Sirs," if c.type == "empresa" else f"Dear {c.name},"


def _draft(c: Client, action: str, top_up) -> tuple[str, str]:
    sign = f"\n\nCom os melhores cumprimentos,\n{BROKER}"
    sign_en = f"\n\nKind regards,\n{BROKER}"
    if action == "review_premium" and top_up is not None:
        p, inc = top_up
        pt = (f"Assunto: Renovação da sua apólice {p.policy} — revisão do prémio\n\n{_greeting(c)}\n\n"
              f"Verificámos que o prémio anual da sua apólice de {p.line} n.º {p.policy} ({p.insurer}) passou de "
              f"{fmt.eur(p.prev_premium, 'pt')} para {fmt.eur(p.premium, 'pt')} nesta renovação. Vamos pedir à "
              f"seguradora que reveja as condições e voltaremos ao seu contacto com uma proposta, sem qualquer "
              f"compromisso da sua parte.{sign}")
        en = (f"Subject: Renewal of your policy {p.policy} — premium review\n\n{_greeting_en(c)}\n\n"
              f"We noticed that the annual premium of your {p.line} policy no. {p.policy} ({p.insurer}) went from "
              f"{fmt.eur(p.prev_premium, 'en')} to {fmt.eur(p.premium, 'en')} at this renewal. We will ask the insurer "
              f"to review the terms and come back to you with a proposal, with no commitment on your side.{sign_en}")
    elif action == "call":
        pt = (f"Assunto: Pedido de contacto — {BROKER}\n\n{_greeting(c)}\n\n"
              "Agradecemos o seu contacto. Gostaríamos de falar consigo para perceber melhor a situação e encontrar "
              "a melhor solução para as suas apólices. Podemos telefonar-lhe nos próximos dias? Indique-nos, por "
              f"favor, o horário mais conveniente.{sign}")
        en = (f"Subject: Request to talk — {BROKER}\n\n{_greeting_en(c)}\n\n"
              "Thank you for getting in touch. We would like to talk to you to understand the situation and find the "
              "best solution for your policies. May we call you in the next few days? Please let us know the most "
              f"convenient time.{sign_en}")
    else:
        pt = (f"Assunto: As suas apólices connosco\n\n{_greeting(c)}\n\n"
              "No âmbito da revisão anual da sua carteira, gostaríamos de confirmar que as suas coberturas continuam "
              "adequadas e ao melhor preço possível. Estamos disponíveis para uma breve conversa, por telefone ou no "
              f"nosso escritório, quando lhe for conveniente.{sign}")
        en = (f"Subject: Your policies with us\n\n{_greeting_en(c)}\n\n"
              "As part of the annual review of your portfolio, we would like to make sure your covers are still right "
              "for you and at the best possible price. We are available for a short conversation, by phone or at our "
              f"office, whenever convenient.{sign_en}")
    return pt, en


ACTIONS = {
    "call": ("Call the client this week", "Telefonar ao cliente esta semana"),
    "review_premium": ("Ask the insurer to review the renewal premium", "Pedir à seguradora revisão do prémio de renovação"),
    "retention_message": ("Send a retention message", "Enviar mensagem de retenção"),
}


def score_client(c: Client, book: Book, rates: RateTable, intents: dict[str, list[str]]) -> ClientRisk:
    as_of = book.as_of
    sig: list[Signal] = []

    def add(code: str, en: str, pt: str, ev: str = "") -> None:
        sig.append(Signal(code=code, points=POINTS[code], label_en=en, label_pt=pt, evidence=ev))

    ups = [(p, (p.premium - p.prev_premium) / p.prev_premium) for p in c.active if p.prev_premium]
    top_up = max(ups, key=lambda x: x[1]) if ups else None
    if top_up and top_up[1] > Decimal("0.20"):
        p, inc = top_up
        add("premium_up_20", f"Renewal premium up {_pct(inc, 'en')} (more than 20 %)",
            f"Prémio de renovação +{_pct(inc, 'pt')} (mais de 20 %)",
            f"{p.policy} · {p.line}: {fmt.eur(p.prev_premium, 'en')} → {fmt.eur(p.premium, 'en')}")
    elif top_up and top_up[1] > Decimal("0.10"):
        p, inc = top_up
        add("premium_up_10", f"Renewal premium up {_pct(inc, 'en')} (more than 10 %)",
            f"Prémio de renovação +{_pct(inc, 'pt')} (mais de 10 %)",
            f"{p.policy} · {p.line}: {fmt.eur(p.prev_premium, 'en')} → {fmt.eur(p.premium, 'en')}")
    if c.unpaid_12m >= 2:
        add("unpaid_2", f"{c.unpaid_12m} unpaid/returned receipts in 12 months",
            f"{c.unpaid_12m} recibos devolvidos/por pagar em 12 meses")
    elif c.unpaid_12m == 1:
        add("unpaid_1", "1 unpaid/returned receipt in 12 months", "1 recibo devolvido/por pagar em 12 meses")
    canc = [p for p in c.policies if not p.active and p.cancel_date
            and as_of - timedelta(days=365) < p.cancel_date <= as_of]
    if canc:
        p = canc[0]
        add("cancelled_12m", "A policy was cancelled in the last 12 months", "Apólice anulada nos últimos 12 meses",
            f"{p.policy} · {p.line} · {p.cancel_date.strftime('%d/%m/%Y')}")
    for intent in ("cancel", "price", "service"):
        subjects = [s for s, ins in intents.items() if intent in ins]
        if subjects:
            add(EMAIL_SIGNAL[intent], f"Email: {INTENT_EN[intent]}", f"Email: {INTENT_PT[intent]}",
                "“" + subjects[0] + "”")
    if c.claims_12m:
        add("claim_12m", "Claim in the last 12 months", "Sinistro nos últimos 12 meses")
    if len(c.active) == 1:
        add("single_policy", "Only one active policy", "Só uma apólice ativa")
    since = c.since
    if since and since > as_of - timedelta(days=730):
        add("short_tenure", "Client for less than 2 years", "Cliente há menos de 2 anos",
            f"since {since.strftime('%d/%m/%Y')}")
    score = min(100, sum(s.points for s in sig))
    band = "high" if score >= HIGH else ("medium" if score >= MEDIUM else "low")
    codes = {s.code for s in sig}
    if "email_cancel" in codes or "email_service" in codes:
        action = "call"
    elif ("premium_up_20" in codes or "premium_up_10" in codes or "email_price" in codes) and top_up and top_up[1] > 0:
        action = "review_premium"
    else:
        action = "retention_message"
    at_risk = Decimal(0)
    for p in c.active:
        r, _ = rate_for(rates, p.insurer, p.line)
        if r is not None:
            at_risk += money(p.premium * r)
    pt, en = _draft(c, action, top_up)
    return ClientRisk(
        client_id=c.id, client_name=c.name, client_type=c.type, score=score, band=band, signals=sig,
        eur_at_risk=money(at_risk), annual_premium=money(sum((p.premium for p in c.active), Decimal(0))),
        n_active=len(c.active), main_insurer=c.main_insurer() or "",
        policies=[f"{p.policy} · {p.line} · {p.insurer}" + ("" if p.active else " · anulada") for p in c.policies],
        action=action, action_en=ACTIONS[action][0], action_pt=ACTIONS[action][1], draft_pt=pt, draft_en=en)


def analyse(book: Book, rates: RateTable, messages: Optional[list[dict]] = None, ai_cfg=None) -> ChurnResult:
    clients = book.clients()
    by_id = {c.id: c for c in clients}
    per_client: dict[str, dict[str, list[str]]] = {}
    notes: list[EmailNote] = []
    method = "ai" if ai_cfg is not None else "keywords"
    for m in (messages or [])[:500]:
        c = _match_client(m, clients)
        if c is None:
            continue  # not from a known client (insurers, newsletters, colleagues): ignored
        text = f"{m.get('subject', '')}\n{m.get('body', '')}"
        intents, how = classify_keywords(text), "keywords"
        if ai_cfg is not None:
            got = classify_ai(text, ai_cfg)
            intents, how = (got, "ai") if got is not None else (intents, "keywords (AI unavailable)")
        subj = (m.get("subject") or "(no subject)")[:120]
        notes.append(EmailNote(subject=subj, client_id=c.id, intents=intents, method=how,
                               sender=(m.get("sender") or "")[:200], date=(m.get("date") or "")[:40],
                               body=(m.get("body") or "").strip()[:2000]))
        per_client.setdefault(c.id, {})[subj] = intents
    risks = [score_client(c, book, rates, per_client.get(c.id, {})) for c in clients]
    risks = sorted((r for r in risks if r.score > 0), key=lambda r: (-r.score, -r.eur_at_risk, r.client_id))
    high = [r for r in risks if r.band == "high"]
    med = [r for r in risks if r.band == "medium"]
    del by_id
    return ChurnResult(
        as_of=book.as_of, n_clients=len(clients), clients=risks, n_high=len(high), n_medium=len(med),
        eur_at_risk_flagged=money(sum((r.eur_at_risk for r in high + med), Decimal(0))),
        eur_at_risk_high=money(sum((r.eur_at_risk for r in high), Decimal(0))),
        emails_read=len(messages or []), emails_matched=len(notes), email_method=method, emails=notes,
        warnings=list(book.warnings))


def personalise(risk: ClientRisk, ai_cfg) -> ClientRisk:
    """Optional AI wording for one client's draft (amounts and facts come from the template; see book.ai_rewrite)."""
    keep = [risk.client_name] if risk.client_type != "empresa" else []
    keep += [p.split(" · ")[0] for p in risk.policies if p.split(" · ")[0] in risk.draft_pt]
    text, how = ai_rewrite(risk.draft_pt, keep, ai_cfg)
    return risk.model_copy(update={"draft_pt": text, "draft_method": how})


def run_job(book_bytes: Optional[bytes], book_name: str, messages: Optional[list[dict]], ai_cfg=None) -> ChurnResult:
    """Module-level job (picklable, for the API's killable worker). book_bytes=None: bundled demo book + demo inbox."""
    from .book import BookError, default_rates, load_demo_book, parse_book
    from .pipeline import InputError
    try:
        if book_bytes is None:
            from connectors.email_inbox import DemoInbox
            return analyse(load_demo_book(), default_rates(), DemoInbox().fetch_messages("2026-10"), ai_cfg)
        return analyse(parse_book(book_bytes, book_name), default_rates(), messages, ai_cfg)
    except BookError as e:
        raise InputError(str(e)) from None
