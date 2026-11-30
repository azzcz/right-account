"""Automatic retrieval: statements from an inbox + receipts from the management system, ready to reconcile."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

from core.pipeline import DEFAULT_RATES
from core.rates import load_rates

from .base import ReceiptsSource, SourceError, SourcedFile, StatementSource
from .classify import Collected, collect


@dataclass
class Gathered:
    period: str
    collected: Collected
    receipts: Optional[SourcedFile]
    statements: list[SourcedFile] = field(default_factory=list)  # what goes to the reconciliation

    def provenance(self) -> list[SourcedFile]:
        return list(self.statements) + ([self.receipts] if self.receipts else [])


def known_insurers() -> list[str]:
    return load_rates(DEFAULT_RATES).insurers()


def gather(statements_source: StatementSource, receipts_source: Optional[ReceiptsSource], period: str,
           use_ai: bool = False) -> Gathered:
    """Fetch and classify. Raises SourceError (plain English) when a source fails or nothing usable is found."""
    files = statements_source.fetch(period)
    col = collect(files, known_insurers(), period)
    rec = receipts_source.fetch(period) if receipts_source is not None else (col.receipts[0] if col.receipts else None)
    stm = list(col.statements) + (list(col.ai_candidates) if use_ai else [])
    if not stm:
        raise SourceError(f"No insurer statements found in {statements_source.name} for {period}"
                          + (f" ({col.summary_en()})." if files else "."))
    if rec is None:
        raise SourceError("No receipts export found: connect the management system or upload the export.")
    return Gathered(period, col, rec, stm)
