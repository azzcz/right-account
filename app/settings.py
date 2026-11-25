"""App configuration (env overridable). Values used in the before/after story are ESTIMATES to validate with brokers."""
from __future__ import annotations

import os


def _f(name: str, default: float) -> float:
    try:
        return float(os.environ.get(name, default))
    except ValueError:
        return default


# Manual reconciliation effort per statement line in Excel (minutes). Estimate — a validar com mediadores.
MANUAL_MIN_PER_LINE = _f("CC_MANUAL_MIN_PER_LINE", 1.5)
# Broker review time per flagged discrepancy in the app (minutes). Estimate — a validar com mediadores.
REVIEW_MIN_PER_ISSUE = _f("CC_REVIEW_MIN_PER_ISSUE", 0.75)
ESTIMATE_LABEL_PT = "estimativa — a validar com mediadores"
ESTIMATE_LABEL_EN = "estimate — to be validated with brokers"

MAX_FILE_MB = 10


def run_mode() -> str:
    """'embedded' (default when no API_URL): run core in-process, no banner — for Streamlit Community Cloud.
    'api': call API_URL; if it fails, fall back to in-process and show a banner."""
    mode = os.environ.get("RUN_MODE", "").strip().lower()
    if mode in ("embedded", "api"):
        return mode
    return "api" if os.environ.get("API_URL") else "embedded"


def api_url() -> str:
    return os.environ.get("API_URL", "http://localhost:8000").rstrip("/")
