"""Common source interface + period helpers."""
from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from datetime import date
from typing import Protocol, runtime_checkable


class SourceError(RuntimeError):
    """Plain-English, secret-free error from a source (safe to show and to log)."""


@dataclass
class SourcedFile:
    filename: str
    data: bytes = field(repr=False)
    origin: str  # human-readable provenance, e.g. "Email · Atlântica Seguros <...> · 'Extrato outubro' · 03 Nov 2026"
    kind: str = "unknown"  # statement | receipts | other | unknown
    detail: str = ""  # classifier note (insurer detected, reason ignored, ...)
    simulated: bool = False

    @property
    def sha256(self) -> str:
        return hashlib.sha256(self.data).hexdigest()


@runtime_checkable
class StatementSource(Protocol):
    name: str
    simulated: bool

    def fetch(self, period: str) -> list[SourcedFile]: ...


@runtime_checkable
class ReceiptsSource(Protocol):
    name: str
    simulated: bool

    def fetch(self, period: str) -> SourcedFile: ...


def period_bounds(period: str) -> tuple[date, date]:
    """Mail search window for a statement period 'YYYY-MM': from the 1st of the month to the end of the FOLLOWING
    month (insurers send a month's statement during the next month)."""
    try:
        y, m = (int(x) for x in period.split("-"))
        if not 1 <= m <= 12:
            raise ValueError
    except ValueError:
        raise SourceError(f"Invalid period '{period}' (expected YYYY-MM).") from None
    start = date(y, m, 1)
    y2, m2 = (y, m + 2) if m <= 10 else (y + 1, m + 2 - 12)
    return start, date(y2, m2, 1)
