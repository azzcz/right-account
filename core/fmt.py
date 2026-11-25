"""One number/text formatter for the whole product (UI, emails, explanations). PT-PT by default.

PT: 1.276,88 €  ·  0,7 s  ·  5,4 h  ·  10,5%  ·  1 seguradora / 2 seguradoras  ·  outubro de 2026
EN: €1,276.88   ·  0.7 s  ·  5.4 h  ·  10.5%  ·  1 insurer / 2 insurers      ·  October 2026
"""
from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal
from typing import Optional, Union

Num = Union[Decimal, int, float, str]

MONTHS_PT = ["janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto", "setembro",
             "outubro", "novembro", "dezembro"]
MONTHS_EN = ["January", "February", "March", "April", "May", "June", "July", "August", "September",
             "October", "November", "December"]


def _dec(x: Num) -> Decimal:
    if isinstance(x, Decimal):
        return x
    if isinstance(x, float):
        return Decimal(repr(x))
    return Decimal(str(x))


def number(x: Optional[Num], decimals: int = 2, lang: str = "pt") -> str:
    if x is None:
        return "—"
    q = Decimal(1).scaleb(-decimals) if decimals else Decimal(1)
    d = _dec(x).quantize(q, rounding=ROUND_HALF_UP)
    sign = "-" if d < 0 else ""
    s = f"{abs(d):.{decimals}f}"
    whole, frac = (s.split(".") + [""])[:2]
    grouped = f"{int(whole):,}"
    if lang == "pt":
        grouped = grouped.replace(",", ".")
        return sign + grouped + ("," + frac if decimals else "")
    return sign + grouped + ("." + frac if decimals else "")


def eur(x: Optional[Num], lang: str = "pt", signed: bool = False) -> str:
    if x is None:
        return "—"
    d = _dec(x)
    plus = "+" if signed and d > 0 else ""
    if lang == "pt":
        return f"{plus}{number(d, 2, 'pt')} €"
    n = number(abs(d), 2, "en")
    return f"{plus}{'-' if d < 0 else ''}€{n}"


def pct(rate: Optional[Num], lang: str = "pt") -> str:
    """rate is a fraction (0.105 -> 10,5%)."""
    if rate is None:
        return "—"
    v = (_dec(rate) * 100).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    s = number(v, 2, lang)
    sep = "," if lang == "pt" else "."
    s = s.rstrip("0").rstrip(sep) if sep in s else s
    return s + "%"


def seconds(s: float, lang: str = "pt") -> str:
    return f"{number(Decimal(str(round(s, 1))), 1, lang)} s"


def hours(h: float, lang: str = "pt") -> str:
    return f"{number(Decimal(str(round(h, 1))), 1, lang)} h"


def plural(n: int, singular: str, plural_: str) -> str:
    return f"{n} {singular if n == 1 else plural_}"


def period_label(period: str, lang: str = "pt") -> str:
    try:
        y, m = period.split("-")
        return f"{MONTHS_PT[int(m) - 1]} de {y}" if lang == "pt" else f"{MONTHS_EN[int(m) - 1]} {y}"
    except Exception:
        return period
