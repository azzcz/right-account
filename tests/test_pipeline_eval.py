import importlib.util
from decimal import Decimal as D
from pathlib import Path

import pytest

from core.pipeline import DATA_RAW, InputError, demo_files, reconcile, reconcile_demo

ROOT = Path(__file__).resolve().parent.parent
needs_data = pytest.mark.skipif(not (DATA_RAW / "recibos_cobrados_2026-10.csv").exists(), reason="no data")


@needs_data
def test_demo_headline_and_determinism():
    a, b = reconcile_demo(), reconcile_demo()
    assert a.totals.owed_to_broker == D("1276.88") and a.totals.overpaid_by_insurer == D("187.92")
    assert len(a.discrepancies) == 15 and a.input_hash == b.input_hash and a.run_id != b.run_id
    assert [d.model_dump() for d in a.discrepancies] == [d.model_dump() for d in b.discrepancies]
    assert len(a.insurers) == 5 and a.timings_ms.total > 0


@needs_data
def test_eval_passes():
    spec = importlib.util.spec_from_file_location("ev", ROOT / "scripts" / "eval.py")
    ev = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(ev)
    r = ev.evaluate()
    assert r["passed"], r


@needs_data
def test_bad_file_isolated():
    stm, rec = demo_files()
    res = reconcile(stm + [("estragado.pdf", b"%PDF-1.4 not really"), ("vazio.csv", b"")], rec)
    assert res.totals.owed_to_broker == D("1276.88")
    assert any("estragado.pdf" in w for w in res.warnings) and any("vazio.csv" in w for w in res.warnings)


def test_bad_receipts_is_input_error():
    with pytest.raises(InputError):
        reconcile([], ("recibos.csv", b"nothing;here\n"))
