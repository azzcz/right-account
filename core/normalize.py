"""Normalisation helpers shared by extractors, receipts loader and matcher."""
from __future__ import annotations

import re
import unicodedata
from decimal import Decimal, InvalidOperation
from typing import Optional


def strip_accents(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", s) if not unicodedata.combining(c))


def norm_text(s: str) -> str:
    """Lowercase, no accents, collapsed whitespace."""
    s = strip_accents(str(s or "")).lower()
    return re.sub(r"\s+", " ", s).strip()


def norm_insurer(s: str) -> str:
    """Key used to compare insurer names across files."""
    s = norm_text(s)
    s = s.replace("&", " e ")
    s = re.sub(r"[^a-z0-9 ]", " ", s)
    s = re.sub(r"\b(sa|s a|lda|companhia de seguros|seguros|seguradora)\b", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def norm_policy(s: Optional[str]) -> str:
    """Uppercase, alphanumerics only, leading zeros of every digit run removed.

    "AU-00123" -> "AU123", "au 123" -> "AU123", "000123" -> "123".
    """
    if s is None:
        return ""
    s = re.sub(r"[^0-9A-Za-z]", "", str(s)).upper()
    return re.sub(r"(?<![0-9])0+(?=[0-9])", "", s)


def clean_id(s) -> Optional[str]:
    """Trim an identifier cell; None for empty/NaN. Integers read as floats lose the '.0'."""
    if s is None:
        return None
    if isinstance(s, float):
        if s != s:  # NaN
            return None
        if s.is_integer():
            s = int(s)
    s = str(s).strip()
    if s == "" or s.lower() in {"nan", "none", "-", "n/a"}:
        return None
    return s


_NUM_RE = re.compile(r"[^0-9,.\-]")
_BAD_NUM_RE = re.compile(r"[^0-9,.\-+]")


def parse_decimal(value) -> Optional[Decimal]:
    """Parse numbers in PT (1.234,56) or EN (1,234.56 / 1234.56) notation, with €/% noise.

    Returns None if the value is not a number. Floats are converted via repr to avoid binary noise.
    """
    if value is None:
        return None
    if isinstance(value, Decimal):
        return value
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return Decimal(value)
    if isinstance(value, float):
        if value != value:
            return None
        return Decimal(repr(value))
    s = str(value).strip()
    if not s:
        return None
    neg = False
    if s.startswith("(") and s.endswith(")"):
        neg, s = True, s[1:-1]
    s = s.replace("−", "-").replace("\xa0", "").replace(" ", "").replace(" ", "")
    # Only strip known currency/percent tokens. Any other letter (OCR "8O3,8l", "n/d") -> not a number.
    s = re.sub(r"(?i)eur(os)?|€|%", "", s)
    if _BAD_NUM_RE.search(s):
        return None
    if s.startswith("+"):
        s = s[1:]
    if s.endswith("-") and not s.startswith("-"):
        neg, s = True, s[:-1]
    s = _NUM_RE.sub("", s)
    if s.startswith("-"):
        neg, s = (not neg) if neg else True, s[1:]
    if "-" in s or "+" in s:
        return None  # more than one sign ("--5") or a sign in the middle
    if not s or not any(ch.isdigit() for ch in s):
        return None
    if "," in s and "." in s:
        dec = "," if s.rfind(",") > s.rfind(".") else "."
        th = "." if dec == "," else ","
        whole, frac = s.rsplit(dec, 1)
        if th in frac or dec in whole or not re.fullmatch(r"\d{1,3}(" + re.escape(th) + r"\d{3})+", whole):
            return None  # malformed grouping, e.g. "1.23.456,7"
        s = whole.replace(th, "") + "." + frac
    elif "," in s:
        # 1234,56 -> decimal comma; 1,234,567 -> thousands grouping; anything else with 2+ commas is malformed
        if s.count(",") > 1:
            if not re.fullmatch(r"\d{1,3}(,\d{3})+", s):
                return None
            s = s.replace(",", "")
        else:
            s = s.replace(",", ".")
    elif s.count(".") > 1:
        if not re.fullmatch(r"\d{1,3}(\.\d{3})+", s):
            return None  # "12.5.3"
        s = s.replace(".", "")  # 1.234.567
    elif "." in s and re.fullmatch(r"[1-9]\d{0,2}\.\d{3}", s):
        # ambiguous "1.234": in PT documents this is a thousands separator
        s = s.replace(".", "")
    try:
        d = Decimal(s)
    except InvalidOperation:
        return None
    return -d if neg else d


def parse_rate(value) -> Optional[Decimal]:
    """Rate as fraction 0-1. Accepts '10%', '10,00', '0.10', 10 -> 0.10."""
    if value is None:
        return None
    is_pct = isinstance(value, str) and "%" in value
    d = parse_decimal(value)
    if d is None:
        return None
    if is_pct or d > 1:
        d = d / Decimal(100)
    return d.normalize() if d != 0 else Decimal("0")


_LOB_MAP = [
    ("workers_comp", ("acidentes de trabalho", "acid. trabalho", "acid trabalho", "at", "workers", "acidentes trabalho", "workers comp")),
    ("auto", ("auto", "automovel", "automóvel", "motor", "viatura")),
    ("home", ("habitacao", "multirriscos", "multirrisco", "casa", "home", "mr habit")),
    ("health", ("saude", "health", "doenca")),
    ("life", ("vida", "life", "pensoes", "ppr")),
    ("liability", ("responsabilidade civil", "resp. civil", "resp civil", "rc", "liability")),
]
_LOB_CODES = {"AT": "workers_comp", "AU": "auto", "MRH": "home", "AUT": "auto", "MR": "home", "HAB": "home", "SA": "health",
              "SAU": "health", "VI": "life", "VID": "life", "RC": "liability", "OU": "other"}
LOBS = {"auto", "home", "health", "life", "workers_comp", "liability", "other"}


_LOB_RES: list[tuple[str, "re.Pattern[str]"]] = [
    (lob, re.compile(r"(?<![a-z0-9])(?:" + "|".join(re.escape(norm_text(k)) for k in keys) + r")(?![a-z0-9])"))
    for lob, keys in _LOB_MAP
]


def norm_lob(value) -> str:
    """Map a ramo/LOB label to the canonical code. Regexes are precompiled once (hot path on big files)."""
    if value is None:
        return "other"
    raw = str(value).strip()
    if not raw or len(raw) > 60:
        return "other"
    low = raw.lower()
    if low in LOBS:
        return low
    if raw.upper() in _LOB_CODES:
        return _LOB_CODES[raw.upper()]
    t = norm_text(raw)
    for lob, rx in _LOB_RES:
        if rx.search(t):
            return lob
    return "other"
