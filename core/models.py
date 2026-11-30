"""Domain models for Right Account. Money is always Decimal, rounded HALF_UP to cents."""
from __future__ import annotations

from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from typing import Literal, Optional

from pydantic import BaseModel, Field

CENT = Decimal("0.01")

LineOfBusiness = Literal["auto", "home", "health", "life", "workers_comp", "liability", "other"]
DiscrepancyType = Literal[
    "missing_commission",
    "rate_mismatch",
    "amount_mismatch",
    "duplicate_line",
    "unknown_policy",
    "premium_mismatch",
]
DISCREPANCY_TYPES: tuple[str, ...] = (
    "missing_commission",
    "rate_mismatch",
    "amount_mismatch",
    "duplicate_line",
    "unknown_policy",
    "premium_mismatch",
)


def money(value) -> Decimal:
    """Coerce to Decimal and round HALF_UP to cents. Never goes through float for str/int/Decimal."""
    if isinstance(value, Decimal):
        d = value
    elif isinstance(value, float):
        d = Decimal(repr(value))
    else:
        d = Decimal(str(value))
    return d.quantize(CENT, rounding=ROUND_HALF_UP)


class _MoneyModel(BaseModel):
    """Base model. pydantic v2 serialises Decimal as a JSON string, so no float precision loss over HTTP."""


class CommissionLine(_MoneyModel):
    insurer: str
    statement_period: str  # YYYY-MM
    policy_number: str
    client_name: str
    line_of_business: LineOfBusiness = "other"
    receipt_number: Optional[str] = None
    premium: Decimal
    commission_rate: Optional[Decimal] = None  # 0-1
    commission_amount: Decimal
    confidence: float = 1.0
    source_ref: str = ""


class Receipt(_MoneyModel):
    insurer: str
    policy_number: str
    receipt_number: str
    client_name: str
    line_of_business: str
    premium: Decimal
    collected_date: date
    period: str
    source_ref: str = ""


class AgreedRate(_MoneyModel):
    insurer: str
    line_of_business: str
    rate: Decimal


class Discrepancy(_MoneyModel):
    id: str
    type: DiscrepancyType
    insurer: str
    policy_number: str
    receipt_number: Optional[str] = None
    expected: Optional[Decimal] = None
    actual: Optional[Decimal] = None
    delta: Decimal  # positive = owed to broker
    explanation_pt: str
    explanation_en: str
    evidence: list[str] = Field(default_factory=list)
    severity: Literal["high", "medium", "low"]
    client_name: str = ""
    # facts used for the insurer-facing email (additive to SPEC)
    statement_premium: Optional[Decimal] = None
    receipt_premium: Optional[Decimal] = None
    stated_rate: Optional[Decimal] = None
    agreed_rate: Optional[Decimal] = None
    is_clawback: bool = False  # negative (estorno) statement line
    reversed_amount: Optional[Decimal] = None  # estorno total on the receipt (positive number), when netted


class InsurerSummary(_MoneyModel):
    insurer: str
    period: str
    statement_files: list[str] = Field(default_factory=list)
    line_count: int = 0
    receipt_count: int = 0
    statement_total: Decimal = Decimal("0.00")  # commissions as stated by insurer
    expected_total: Decimal = Decimal("0.00")  # commissions due per receipts x agreed rates
    owed_to_broker: Decimal = Decimal("0.00")  # sum of positive deltas
    overpaid_by_insurer: Decimal = Decimal("0.00")  # sum of |negative deltas|
    net_claim: Decimal = Decimal("0.00")  # owed - overpaid
    invoice_amount: Decimal = Decimal("0.00")  # amount to invoice per DL 28/2019 = statement total
    discrepancy_count: int = 0
    email_draft_pt: str = ""
    email_draft_en: str = ""


class Totals(_MoneyModel):
    statement_total: Decimal = Decimal("0.00")
    expected_total: Decimal = Decimal("0.00")
    owed_to_broker: Decimal = Decimal("0.00")
    overpaid_by_insurer: Decimal = Decimal("0.00")


class MatchStats(BaseModel):
    matched: int = 0
    fuzzy_matched: int = 0
    unmatched_receipts: int = 0
    unmatched_lines: int = 0


class Timings(BaseModel):
    extract: float = 0.0
    match: float = 0.0
    total: float = 0.0


class FuzzyMatch(_MoneyModel):
    """Transparency: pairs matched by the fuzzy rule (not discrepancies)."""

    insurer: str
    line_policy: str
    receipt_policy: str
    receipt_number: str
    name_score: float
    source_ref: str


class ReconciliationResult(_MoneyModel):
    run_id: str = ""
    period: str = ""
    insurers: list[InsurerSummary] = Field(default_factory=list)
    discrepancies: list[Discrepancy] = Field(default_factory=list)
    totals: Totals = Field(default_factory=Totals)
    match_stats: MatchStats = Field(default_factory=MatchStats)
    timings_ms: Timings = Field(default_factory=Timings)
    warnings: list[str] = Field(default_factory=list)
    fuzzy_matches: list[FuzzyMatch] = Field(default_factory=list)
    extraction_methods: dict[str, str] = Field(default_factory=dict)  # file -> parser used
    llm_enabled: bool = False
    input_hash: str = ""  # sha256 of inputs (determinism); run_id is random (export links not guessable)
