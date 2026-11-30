"""Portfolio (policy book) export from the broker's management system, shared by the Cross-sell and Retention modules.

One row per policy (CSV or XLSX, PT headers). Columns are mapped by MEANING (header aliases below), never by
position. Money is Decimal; anything unreadable is reported as a warning and the row is left out, so a parse failure
can never become an opportunity or a risk score.

Also holds the helpers both modules share: agreed-rate lookup, money rounding, and the AI-wording guard for message
drafts (the AI may rephrase, never add a euro figure that is not in the data).
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from typing import Optional

from . import llm as _llm
from .normalize import norm_lob, norm_text, parse_decimal
from .rates import RateTable, load_rates
from .receipts import parse_date
from .tabular import is_blank_row, read_csv_rows, read_xlsx_sheets

ROOT = Path(__file__).resolve().parent.parent
DEMO_BOOK = ROOT / "data" / "raw" / "carteira_apolices_2026-10.csv"
DEFAULT_RATES = ROOT / "data" / "agreed_rates.json"
BROKER = "Mediadora Silva & Filhos, Lda"
MAX_BOOK_BYTES = 10 * 1024 * 1024
MAX_ROWS = 50_000
CENT = Decimal("0.01")


class BookError(ValueError):
    """Plain-English, data-free error about the portfolio export."""


def money(x: Decimal) -> Decimal:
    return x.quantize(CENT, ROUND_HALF_UP)


# field -> header aliases (normalised: lower case, no accents). Exact match first, then "starts with".
_ALIASES = {
    "client_id": ("n cliente", "no cliente", "num cliente", "numero cliente", "id cliente", "cliente id", "client id",
                  "codigo cliente", "cod cliente"),
    "client_name": ("cliente", "tomador", "nome cliente", "nome", "client", "client name", "policyholder"),
    "client_type": ("tipo cliente", "tipo de cliente", "client type", "segmento"),
    "policy": ("apolice", "n apolice", "numero apolice", "policy", "policy number"),
    "insurer": ("companhia", "seguradora", "insurer"),
    "line": ("ramo", "produto", "line", "line of business"),
    "status": ("estado", "situacao", "status"),
    "cancel_date": ("data anulacao", "anulacao", "cancellation date", "data cancelamento"),
    "start_date": ("data inicio", "inicio", "start date"),
    "renewal_date": ("data renovacao", "renovacao", "renewal date", "vencimento"),
    "premium": ("premio anual", "premio comercial anual", "annual premium", "premio"),
    "prev_premium": ("premio ano anterior", "premio anterior", "previous premium", "previous year premium"),
    "frequency": ("fracionamento", "frequency", "periodicidade"),
    "unpaid_12m": ("recibos devolvidos 12m", "recibos devolvidos", "recibos em divida", "unpaid receipts", "devolvidos"),
    "claims_12m": ("sinistros 12m", "sinistros", "claims", "claims 12m"),
    "client_since": ("cliente desde", "client since", "data adesao"),
}
REQUIRED = ("client_name", "policy", "insurer", "line", "premium")


def _map_header(row: list) -> dict[str, int]:
    cells = [norm_text(str(c or "")).replace("º", "").replace(".", " ").replace("  ", " ").strip() for c in row]
    cells = [re.sub(r"\s+", " ", re.sub(r"[^a-z0-9 ]", " ", c)).strip() for c in cells]
    out: dict[str, int] = {}
    used: set[int] = set()
    for exact in (True, False):  # exact matches win over prefix matches, whatever the column order
        for f, aliases in _ALIASES.items():
            if f in out:
                continue
            for i, c in enumerate(cells):
                if i in used or not c:
                    continue
                if any(c == a if exact else (c.startswith(a + " ") and f not in ("client_name", "premium")) for a in aliases):
                    out[f] = i
                    used.add(i)
                    break
    return out


@dataclass
class Policy:
    client_id: str
    client_name: str
    client_type: str  # particular | empresa
    policy: str
    insurer: str
    line: str  # as in the export (Automóvel, Multirriscos Habitação, ...)
    active: bool
    premium: Decimal
    prev_premium: Optional[Decimal] = None
    cancel_date: Optional[date] = None
    start_date: Optional[date] = None
    renewal_date: Optional[date] = None
    frequency: str = ""
    unpaid_12m: int = 0
    claims_12m: int = 0
    client_since: Optional[date] = None

    @property
    def lob(self) -> str:
        return norm_lob(self.line)


@dataclass
class Client:
    id: str
    name: str
    type: str
    policies: list[Policy] = field(default_factory=list)

    @property
    def active(self) -> list[Policy]:
        return [p for p in self.policies if p.active]

    @property
    def since(self) -> Optional[date]:
        ds = [p.client_since or p.start_date for p in self.policies if (p.client_since or p.start_date)]
        return min(ds) if ds else None

    @property
    def unpaid_12m(self) -> int:
        return sum(p.unpaid_12m for p in self.policies)

    @property
    def claims_12m(self) -> int:
        return sum(p.claims_12m for p in self.policies)

    def holds(self, line: str) -> bool:
        return any(norm_text(p.line) == norm_text(line) for p in self.active)

    def cancelled_recently(self, line: str, as_of: date) -> bool:
        return any(not p.active and norm_text(p.line) == norm_text(line) and p.cancel_date
                   and as_of - timedelta(days=365) < p.cancel_date <= as_of for p in self.policies)

    def main_insurer(self) -> Optional[str]:
        tot: dict[str, Decimal] = {}
        for p in self.active:
            tot[p.insurer] = tot.get(p.insurer, Decimal(0)) + p.premium
        return sorted(tot.items(), key=lambda kv: (-kv[1], kv[0]))[0][0] if tot else None


@dataclass
class Book:
    policies: list[Policy]
    as_of: date
    warnings: list[str] = field(default_factory=list)
    filename: str = ""

    def clients(self) -> list[Client]:
        out: dict[str, Client] = {}
        for p in self.policies:
            c = out.setdefault(p.client_id, Client(p.client_id, p.client_name, p.client_type))
            c.policies.append(p)
        return list(out.values())


def _company(name: str) -> bool:
    return bool(re.search(r"(,?\s+lda\.?$|\bs\.?\s?a\.?$|unipessoal|\blimitada\b)", name.strip(), re.I))


def _int(v) -> int:
    d = parse_decimal(v) if v not in (None, "") else Decimal(0)
    if d is None or d < 0:
        raise ValueError("count")
    return int(d)


def as_of_from(filename: str) -> Optional[date]:
    """Last day of the YYYY-MM in the file name (the export date), if present."""
    m = re.search(r"(?<!\d)(20\d\d)[-_]?(0[1-9]|1[0-2])(?!\d)", filename or "")
    if not m:
        return None
    y, mo = int(m.group(1)), int(m.group(2))
    return (date(y + (mo == 12), mo % 12 + 1, 1) - timedelta(days=1))


_BOOK_ONLY = ("status", "renewal_date", "prev_premium", "client_since", "client_type", "claims_12m")


def looks_like_book(data: bytes, filename: str) -> bool:
    """True for a portfolio export (one row per policy, with status/renewal columns a receipts export lacks)."""
    if not filename.lower().endswith((".csv", ".xlsx", ".xlsm")) or not data or len(data) > MAX_BOOK_BYTES:
        return False
    try:
        rows = read_xlsx_sheets(data)[0][1] if filename.lower().endswith((".xlsx", ".xlsm")) else read_csv_rows(data)
    except Exception:
        return False
    for r in rows[:40]:
        m = _map_header(r)
        if all(k in m for k in REQUIRED) and sum(k in m for k in _BOOK_ONLY) >= 2:
            return True
    return False


def parse_book(data: bytes, filename: str = "carteira.csv", as_of: Optional[date] = None) -> Book:
    if not data:
        raise BookError(f"{filename}: the portfolio export is empty.")
    if len(data) > MAX_BOOK_BYTES:
        raise BookError(f"{filename}: the portfolio export is larger than 10 MB.")
    try:
        if filename.lower().endswith((".xlsx", ".xlsm")):
            rows = read_xlsx_sheets(data)[0][1]
        else:
            rows = read_csv_rows(data)
    except Exception:
        raise BookError(f"{filename}: not a readable CSV/XLSX portfolio export.") from None
    hi, hmap = None, {}
    for i, r in enumerate(rows[:40]):
        m = _map_header(r)
        if all(k in m for k in REQUIRED):
            hi, hmap = i, m
            break
    if hi is None:
        raise BookError(f"{filename}: this does not look like a portfolio export (needs client, policy, insurer, "
                        "line of business and annual premium columns).")
    pols: list[Policy] = []
    warns: list[str] = []
    seen: set[tuple[str, str]] = set()
    for n, r in enumerate(rows[hi + 1: hi + 1 + MAX_ROWS], start=hi + 2):
        if is_blank_row(r):
            continue
        g = lambda f: (str(r[hmap[f]]).strip() if f in hmap and hmap[f] < len(r) and r[hmap[f]] is not None else "")  # noqa: E731
        try:
            name, pol, ins, line = g("client_name"), g("policy"), g("insurer"), g("line")
            if not (name and pol and ins and line):
                raise ValueError("missing")
            prem = parse_decimal(g("premium"))
            if prem is None or prem < 0:
                raise ValueError("premium")
            prev = parse_decimal(g("prev_premium")) if g("prev_premium") else None
            status = norm_text(g("status") or "ativa")
            active = not status.startswith(("anul", "cancel", "inativ", "inactiv"))
            typ = norm_text(g("client_type"))
            typ = "empresa" if typ.startswith(("empresa", "compan", "colet", "business")) else (
                "particular" if typ else ("empresa" if _company(name) else "particular"))
            pk = (norm_text(ins), pol.upper())
            if pk in seen:
                warns.append(f"Row {n}: policy listed twice; the second row was left out.")
                continue
            seen.add(pk)
            pols.append(Policy(
                client_id=g("client_id") or norm_text(name), client_name=name, client_type=typ, policy=pol,
                insurer=ins, line=line, active=active, premium=money(prem),
                prev_premium=money(prev) if prev is not None and prev > 0 else None,
                cancel_date=parse_date(g("cancel_date")), start_date=parse_date(g("start_date")),
                renewal_date=parse_date(g("renewal_date")), frequency=g("frequency"),
                unpaid_12m=_int(g("unpaid_12m")), claims_12m=_int(g("claims_12m")),
                client_since=parse_date(g("client_since"))))
        except Exception:
            warns.append(f"Row {n}: unreadable (missing name/policy/insurer/line or a bad amount); left out.")
    if not pols:
        raise BookError(f"{filename}: no readable policies in the portfolio export.")
    if len(rows) - hi - 1 > MAX_ROWS:
        warns.append(f"Only the first {MAX_ROWS} rows were read.")
    return Book(pols, as_of or as_of_from(filename) or date.today(), warns, filename)


def load_demo_book() -> Book:
    return parse_book(DEMO_BOOK.read_bytes(), DEMO_BOOK.name)


def default_rates() -> RateTable:
    return load_rates(DEFAULT_RATES)


def rate_for(rates: RateTable, insurer: Optional[str], line: str) -> tuple[Optional[Decimal], bool]:
    """(rate, is_fallback). The insurer's agreed rate for this line; if that insurer has none (doesn't sell it),
    the LOWEST agreed rate for the line across insurers (conservative) and is_fallback=True."""
    lob = norm_lob(line)
    if insurer:
        r = rates.get(insurer, lob)
        if r is not None:
            return r, False
    cands = [r.rate for r in rates.rates if norm_lob(r.line_of_business) == lob]
    return (min(cands), True) if cands else (None, True)


# ------------------------------------------------------------------ message drafts: optional AI wording
_EUR_RE = re.compile(r"(?:€\s*\d[\d.\s]*(?:,\d{1,2})?)|(?:\d[\d.\s]*(?:,\d{1,2})?\s*(?:€|euros?\b|eur\b))", re.I)


def euro_figures(text: str) -> set[Decimal]:
    out = set()
    for m in _EUR_RE.finditer(text or ""):
        digits = re.sub(r"[^\d,]", "", m.group(0)).replace(",", ".")
        try:
            out.add(Decimal(digits).quantize(CENT))
        except Exception:
            out.add(Decimal("-1"))  # unreadable euro figure: never allowed
    return out


def ai_rewrite(template_pt: str, must_keep: list[str], cfg) -> tuple[str, str]:
    """Let the AI personalise the WORDING of a PT-PT client message. Returns (text, method) with method 'ai' or
    'template'. Guard: every euro figure in the output must already be in the template, and every fact in
    must_keep (names, products, policy numbers) must still be there; otherwise the template is returned."""
    if cfg is None:
        return template_pt, "template"
    system = ("És assistente de um mediador de seguros português. Reescreve a mensagem em português de Portugal, "
              "tom formal e cordial, mantendo 'Exmo(a).'. NÃO acrescentes valores, preços, percentagens, datas, "
              "produtos ou promessas que não estejam no texto. Mantém a primeira linha 'Assunto: ...'. "
              "Responde só com a mensagem.")
    try:
        out = _llm.complete(cfg, system, template_pt, max_tokens=1200).strip()
    except Exception:
        return template_pt, "template"
    allowed = euro_figures(template_pt)
    if (not out or len(out) > 4 * len(template_pt) + 400 or not out.startswith("Assunto:")
            or not euro_figures(out) <= allowed or any(k and k not in out for k in must_keep)):
        return template_pt, "template"
    return out, "ai"
