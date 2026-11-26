"""Round-3 re-audit probes (backend-auditor). R3-* mutations live in tests/audit/mutations.py.
Bugs are strict xfails tagged BE-R3-NN (audits/backend_reaudit_r3.md)."""
import os
import time
from decimal import Decimal as D
from functools import partial

import pytest
from fastapi.testclient import TestClient

import api.main as apimain
from core.pipeline import DATA_RAW, reconcile

from . import mutations as M

needs_data = pytest.mark.skipif(not (DATA_RAW / "recibos_cobrados_2026-10.csv").exists(), reason="no data")
B_HEAD = (D("1276.88"), D("187.92"), 15)


def _run(name):
    s, r = M.MUTATIONS[name]()
    return reconcile(s, r)


def _head(res):
    return res.totals.owed_to_broker, res.totals.overpaid_by_insurer, len(res.discrepancies)


# ------------- stronger kill proof (the builder's adapted test can pass if the child never started) -------------
def test_timeout_kills_a_started_child(monkeypatch, tmp_path):
    from tests.audit._jobs_r3 import started_then_slow
    started, done = tmp_path / "started", tmp_path / "done"
    monkeypatch.setattr(apimain, "RUN_TIMEOUT_S", 3.0)  # long enough for the worker to boot and start the job
    monkeypatch.setattr(apimain, "reconcile_demo", partial(started_then_slow, str(started), str(done), 4.0))
    t = time.perf_counter()
    r = TestClient(apimain.app).post("/reconcile/demo")
    assert r.status_code == 504 and time.perf_counter() - t < 8
    assert started.exists(), "job never started: the test would not prove anything"
    pid = int(started.read_text())
    time.sleep(5.0)  # well past the job's own 4 s sleep
    assert not done.exists(), "child was not killed: it finished its work after the 504"
    with pytest.raises(ProcessLookupError):
        os.kill(pid, 0)


# ------------- passing R3 probes -------------
@needs_data
def test_r3_formula_xlsx_without_cache_is_refused_not_claimed():
    res = _run("r3_xlsx_formulas_no_cache")
    assert any("tejo" in w.lower() for w in res.warnings)
    assert not [d for d in res.discrepancies if d.insurer.startswith("Tejo")]


@needs_data
def test_r3_abbreviated_insurer_column_is_loud():
    res = _run("r3_combined_file_abbrev_names")
    assert sum("desconhecida" in w for w in res.warnings) == 2
    assert not [d for d in res.discrepancies if d.insurer.startswith(("Tejo", "Algarve"))]


# ------------- bugs -------------
@needs_data
@pytest.mark.xfail(strict=True, reason="BE-R3-01 two-month receipts export: September twins are matched to lines "
                                       "without receipt no., the October receipts are then claimed missing (+149.17 €)")
def test_r3_two_month_export_prefers_in_period_receipts():
    assert _head(_run("r3_two_month_export_twins")) == B_HEAD


@needs_data
@pytest.mark.xfail(strict=True, reason="BE-R3-02 insurer's own -36 € 'acerto' of its overpayment (GT-09) is called an "
                                       "unjustified clawback: the email asks for the 36 € back")
def test_r3_acerto_line_settles_the_receipt():
    res = _run("r3_correction_acerto_line")
    rec = [d for d in res.discrepancies if d.receipt_number == "58756995"]
    assert sum((d.delta for d in rec), D("0")) == 0 and not [d for d in rec if d.delta > 0]


@needs_data
@pytest.mark.xfail(strict=True, reason="BE-R3-03 pay + reverse of an UNCOLLECTED receipt: email says 'cobrado por nós' "
                                       "and asks reinstatement (+17) while also flagging -17")
def test_r3_pay_and_reverse_uncollected_nets_to_nothing():
    res = _run("r3_pay_and_reverse_uncollected")
    assert _head(res) == B_HEAD


@needs_data
@pytest.mark.xfail(strict=True, reason="BE-R3-04 refund receipt (-200) + matching -17 line flagged amount_mismatch "
                                       "with delta 0,00 € ('-17 não corresponde a -17')")
def test_r3_negative_receipt_and_line_consistent():
    res = _run("r3_negative_receipt_and_line")
    assert _head(res) == B_HEAD
