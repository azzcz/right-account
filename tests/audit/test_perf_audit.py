"""Performance / scale probes (backend-auditor). 10x synthetic lines, built in memory (data/ untouched)."""
import time
from decimal import Decimal as D

import pytest

from core.pipeline import DATA_RAW, reconcile

from .mutations import baseline
from .scale import scaled

pytestmark = pytest.mark.skipif(not (DATA_RAW / "recibos_cobrados_2026-10.csv").exists(), reason="no data")
REPLICATED = ("Algarve Garantia", "Tejo Vida & Não Vida", "Norte Mútua")


def test_10x_scale_exact_and_fast():
    b = {s.insurer: s for s in baseline().insurers}
    stm, rec = scaled(10)
    t = time.perf_counter()
    res = reconcile(stm, rec, allow_llm=False)
    dt = time.perf_counter() - t
    assert dt < 15, dt
    for s in res.insurers:
        k = 10 if s.insurer in REPLICATED else 1
        assert s.owed_to_broker == b[s.insurer].owed_to_broker * k, s.insurer
        assert s.overpaid_by_insurer == b[s.insurer].overpaid_by_insurer * k, s.insurer
        assert s.line_count == b[s.insurer].line_count * k


def test_demo_under_3s():
    t = time.perf_counter()
    baseline.__globals__["_BASE"] = None
    baseline()
    assert time.perf_counter() - t < 3
