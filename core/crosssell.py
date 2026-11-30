"""Cross-sell: deterministic gap rules over each client's ACTIVE policies, valued in expected annual commission.

Value = estimated annual premium of the missing product (median premium of that line across the book's active
policies, for the same client type) x agreed commission rate (client's main insurer for that line; the lowest
agreed rate for the line if that insurer has none). Decimal, HALF_UP to the cent.
Rank = value x likelihood, where likelihood = number of supporting signals (the gap itself, single-policy client,
client for 3+ years, no unpaid receipts).

Exclusions: products already held; products the client cancelled in the last 12 months (don't re-offer what they
just left); clients with HIGH churn risk are shown as "retain first" and left out of the headline.
"""
from __future__ import annotations

import statistics
from datetime import timedelta
from decimal import Decimal
from typing import Optional

from pydantic import BaseModel, Field

from . import churn as _churn
from . import fmt
from .book import BROKER, Book, Client, ai_rewrite, money, rate_for
from .normalize import norm_text
from .rates import RateTable

# ---- rule catalogue -------------------------------------------------------------------------------------------
# code: (client type, line the client HAS, product MISSING = the suggestion, EN why, PT why)
RULES = {
    # Individuals insure the car first; home is the natural next policy and often bundles with a discount.
    "auto_no_home": ("particular", "Automóvel", "Multirriscos Habitação",
                     "has car insurance but no home insurance",
                     "tem seguro automóvel mas não tem seguro multirriscos habitação"),
    # A home (often with a mortgage) and no life cover: the family is exposed if the main earner dies.
    "home_no_life": ("particular", "Multirriscos Habitação", "Vida",
                     "has home insurance but no life insurance",
                     "tem seguro multirriscos habitação mas não tem seguro de vida"),
    # A company with employees (workers' comp is mandatory) but no third-party liability cover.
    "workcomp_no_liability": ("empresa", "Acidentes de Trabalho", "Responsabilidade Civil",
                              "is a company with workers' compensation but no liability insurance",
                              "é uma empresa com acidentes de trabalho mas sem responsabilidade civil"),
    # A company with employees but no cover for its premises, equipment and stock.
    "workcomp_no_property": ("empresa", "Acidentes de Trabalho", "Multirriscos Empresa",
                             "is a company with workers' compensation but no business property insurance",
                             "é uma empresa com acidentes de trabalho mas sem multirriscos empresa"),
}
PRODUCT_EN = {"Multirriscos Habitação": "home insurance", "Vida": "life insurance",
              "Responsabilidade Civil": "liability insurance", "Multirriscos Empresa": "business property insurance",
              "Automóvel": "car insurance", "Acidentes de Trabalho": "workers' compensation", "Saúde": "health insurance"}


class Opportunity(BaseModel):
    client_id: str
    client_name: str
    client_type: str
    rule: str
    product: str
    product_en: str
    status: str  # open | retain_first
    est_premium: Decimal
    rate: Decimal
    rate_fallback: bool = False
    main_insurer: str = ""
    commission: Decimal  # expected annual commission
    likelihood: int  # number of supporting signals (1-4)
    score: Decimal  # commission x likelihood (ranking only)
    signals_en: list[str] = Field(default_factory=list)
    signals_pt: list[str] = Field(default_factory=list)
    evidence: list[str] = Field(default_factory=list)  # policies the rule is based on
    explanation_en: str
    explanation_pt: str
    churn_band: str = "low"
    draft_pt: str
    draft_en: str
    draft_method: str = "template"


class CrossSellResult(BaseModel):
    as_of: str
    n_clients: int
    opportunities: list[Opportunity]  # open first (ranked), then retain_first
    n_open: int
    n_clients_open: int
    total_commission: Decimal  # open only, expected annual commission
    n_retain_first: int
    medians: dict[str, str] = Field(default_factory=dict)  # "Vida|particular" -> "312.00"
    warnings: list[str] = Field(default_factory=list)


def _medians(book: Book) -> dict[tuple[str, str], Decimal]:
    vals: dict[tuple[str, str], list[Decimal]] = {}
    for p in book.policies:
        if p.active:
            vals.setdefault((norm_text(p.line), p.client_type), []).append(p.premium)
    return {k: money(Decimal(statistics.median(sorted(v)))) for k, v in vals.items()}


def _draft(c: Client, product: str, has_line: str) -> tuple[str, str]:
    greet = "Exmos. Senhores," if c.type == "empresa" else f"Exmo(a). Senhor(a) {c.name},"
    greet_en = "Dear Sirs," if c.type == "empresa" else f"Dear {c.name},"
    pt = (f"Assunto: {product} — proposta sem compromisso\n\n{greet}\n\n"
          f"No âmbito da revisão anual da sua carteira de seguros, verificámos que tem connosco um seguro de "
          f"{has_line.lower()}, mas não um seguro de {product.lower()}. Teremos todo o gosto em preparar uma simulação sem "
          f"compromisso, adaptada às suas necessidades, e em apresentar-lha numa breve conversa ou por email.\n\n"
          f"Com os melhores cumprimentos,\n{BROKER}")
    en = (f"Subject: {PRODUCT_EN.get(product, product).capitalize()} — no-obligation proposal\n\n{greet_en}\n\n"
          f"As part of the annual review of your insurance portfolio, we noticed that you have "
          f"{PRODUCT_EN.get(has_line, has_line)} with us, but no {PRODUCT_EN.get(product, product)}. We would be happy "
          f"to prepare a no-obligation quote tailored to your needs and walk you through it in a short call or by "
          f"email.\n\nKind regards,\n{BROKER}")
    return pt, en


def analyse(book: Book, rates: RateTable, churn: Optional[_churn.ChurnResult] = None,
            messages: Optional[list[dict]] = None) -> CrossSellResult:
    """churn: a ChurnResult for the same book (to apply the 'retain first' exclusion). If None it is computed here
    with the deterministic classifier over `messages`."""
    if churn is None:
        churn = _churn.analyse(book, rates, messages)
    band = {r.client_id: r.band for r in churn.clients}
    med = _medians(book)
    as_of = book.as_of
    opps: list[Opportunity] = []
    for c in book.clients():
        act = c.active
        if not act:
            continue
        for code, (ctype, has_line, product, why_en, why_pt) in RULES.items():
            if c.type != ctype or not c.holds(has_line) or c.holds(product):
                continue
            if c.cancelled_recently(product, as_of):
                continue  # they just left this product: don't re-offer it
            prem = med.get((norm_text(product), c.type))
            if prem is None:
                continue  # nobody in the book holds it: no basis for an estimate
            ins = c.main_insurer()
            rate, fb = rate_for(rates, ins, product)
            if rate is None:
                continue
            comm = money(prem * rate)
            s_en, s_pt = [f"Gap: {why_en}"], [f"Lacuna: {why_pt}"]
            if len(act) == 1:
                s_en.append("Single-policy client (bundling argument)")
                s_pt.append("Cliente com uma só apólice (argumento de pacote)")
            since = c.since
            if since and since <= as_of - timedelta(days=3 * 365):
                s_en.append(f"Client for 3+ years (since {since.year})")
                s_pt.append(f"Cliente há 3+ anos (desde {since.year})")
            if c.unpaid_12m == 0:
                s_en.append("No unpaid receipts in 12 months")
                s_pt.append("Sem recibos devolvidos em 12 meses")
            lk = len(s_en)
            b = band.get(c.id, "low")
            status = "retain_first" if b == "high" else "open"
            held = [p for p in act if norm_text(p.line) == norm_text(has_line)]
            ev = [f"{p.policy} · {p.line} · {p.insurer} · {fmt.eur(p.premium, 'en')}/yr" for p in held]
            rate_note_en = (f"{ins}'s agreed rate for this line" if not fb else
                            "lowest agreed rate for this line (the main insurer has no agreed rate for it)")
            rate_note_pt = (f"taxa acordada da {ins} para este ramo" if not fb else
                            "taxa acordada mais baixa para este ramo (a seguradora principal não tem taxa acordada)")
            exp_en = (f"{c.name} {why_en}. Estimated premium {fmt.eur(prem, 'en')}/yr (median {product} premium for "
                      f"{'companies' if c.type == 'empresa' else 'individuals'} in your book) × "
                      f"{fmt.pct(rate, 'en')} ({rate_note_en}) = {fmt.eur(comm, 'en')}/yr expected commission.")
            exp_pt = (f"{c.name} {why_pt}. Prémio estimado {fmt.eur(prem, 'pt')}/ano (mediana de {product} para "
                      f"{'empresas' if c.type == 'empresa' else 'particulares'} na sua carteira) × "
                      f"{fmt.pct(rate, 'pt')} ({rate_note_pt}) = {fmt.eur(comm, 'pt')}/ano de comissão esperada.")
            if status == "retain_first":
                exp_en += " High churn risk: retain first, offer later."
                exp_pt += " Risco de saída elevado: reter primeiro, propor depois."
            d_pt, d_en = _draft(c, product, has_line)
            opps.append(Opportunity(
                client_id=c.id, client_name=c.name, client_type=c.type, rule=code, product=product,
                product_en=PRODUCT_EN.get(product, product), status=status, est_premium=prem, rate=rate,
                rate_fallback=fb, main_insurer=ins or "", commission=comm, likelihood=lk, score=comm * lk,
                signals_en=s_en, signals_pt=s_pt, evidence=ev, explanation_en=exp_en, explanation_pt=exp_pt,
                churn_band=b, draft_pt=d_pt, draft_en=d_en))
    opps.sort(key=lambda o: (o.status != "open", -o.score, -o.commission, o.client_id, o.rule))
    open_ = [o for o in opps if o.status == "open"]
    return CrossSellResult(
        as_of=as_of.isoformat(), n_clients=len(book.clients()), opportunities=opps, n_open=len(open_),
        n_clients_open=len({o.client_id for o in open_}),
        total_commission=money(sum((o.commission for o in open_), Decimal(0))),
        n_retain_first=len(opps) - len(open_),
        medians={f"{k[0]}|{k[1]}": str(v) for k, v in sorted(med.items())}, warnings=list(book.warnings))


def personalise(o: Opportunity, ai_cfg) -> Opportunity:
    """Optional AI wording (facts and amounts come from the template; see book.ai_rewrite)."""
    keep = [o.product] + ([o.client_name] if o.client_type != "empresa" else [])
    text, how = ai_rewrite(o.draft_pt, keep, ai_cfg)
    return o.model_copy(update={"draft_pt": text, "draft_method": how})


def run_job(book_bytes: Optional[bytes], book_name: str, messages: Optional[list[dict]], ai_cfg=None) -> CrossSellResult:
    """Module-level job (picklable, for the API's killable worker). book_bytes=None: bundled demo book + demo inbox.
    ai_cfg only affects the churn classification used for the 'retain first' exclusion."""
    from .book import BookError, default_rates, load_demo_book, parse_book
    from .pipeline import InputError
    try:
        if book_bytes is None:
            from connectors.email_inbox import DemoInbox
            book, messages = load_demo_book(), DemoInbox().fetch_messages("2026-10")
        else:
            book = parse_book(book_bytes, book_name)
        rates = default_rates()
        return analyse(book, rates, _churn.analyse(book, rates, messages, ai_cfg))
    except BookError as e:
        raise InputError(str(e)) from None
