"""Re-audit probes (backend-auditor, round 2). New adversarial mutations R-* (tests/audit/mutations.py) plus
regression checks on the fix round. Bugs are strict xfails tagged BE-R-NN (see audits/backend_reaudit.md)."""
from decimal import Decimal as D

import pytest

from core.normalize import parse_decimal
from core.pipeline import DATA_RAW, reconcile

from . import mutations as M
from .test_correctness_audit import RATES, line, rec, reconcile_lines

pytestmark = pytest.mark.skipif(not (DATA_RAW / "recibos_cobrados_2026-10.csv").exists(), reason="no data")


def _run(name):
    s, r = M.MUTATIONS[name]()
    return reconcile(s, r)


def _base():
    return M.baseline()


def _headline(res):
    return res.totals.owed_to_broker, res.totals.overpaid_by_insurer, len(res.discrepancies)


B_HEAD = (D("1276.88"), D("187.92"), 15)


# ---------------- passing robustness (fixed or never broken) ----------------
@pytest.mark.parametrize("name", ["r_mixed_periods_in_statement", "r_unicode_long_names", "r_same_ids_across_insurers",
                                  "r_split_statement_two_files", "r_receipts_iso_dates_no_period"])
def test_r_same_headline(name):
    assert _headline(_run(name)) == B_HEAD


def test_r_same_statement_other_format_skipped_with_warning():
    res = _run("r_same_statement_other_format")
    assert _headline(res) == B_HEAD and any("duplicado" in w for w in res.warnings)


def test_r_total_row_disagrees_is_warned():
    res = _run("r_total_row_disagrees")
    assert any("TOTAL" in w and "1980.37" in w for w in res.warnings)


def test_r_zero_rate_line_flagged_full_commission():
    res = _run("r_zero_rate_line")
    d = [x for x in res.discrepancies if x.receipt_number == "11459661"]
    assert [(x.type, x.delta) for x in d] == [("rate_mismatch", D("82.92"))]


def test_r_half_cent_rounding_half_up():
    out = reconcile_lines([line(no="R2", pol="P2")], [rec(prem="100.05"), rec("R2", "P2")], RATES)
    assert [(x.type, x.delta) for x in out.discrepancies] == [("missing_commission", D("10.01"))]
    # insurer rounding 10.005 down to 10.00 stays inside the 0.02 tolerance
    assert reconcile_lines([line(prem="100.05", amt="10.00")], [rec(prem="100.05")], RATES).discrepancies == []


# ---------------- new bugs ----------------
@pytest.mark.xfail(strict=True, reason="BE-R-01 receipts collected 30/09 but paid on the October statement are excluded "
                                       "by the period filter and reported as unknown_policy 'likely clawback'")
def test_r_late_receipts_not_flagged():
    res = _run("r_late_receipts")
    bad = [d for d in res.discrepancies if d.policy_number in ("AG900001", "AG900002")]
    assert bad == [], [(d.type, d.delta) for d in bad]


@pytest.mark.xfail(strict=True, reason="BE-R-02 combined file with a Seguradora column: every line attributed to one "
                                       "insurer (Algarve lines become Tejo 'clawbacks', overpaid +1,880 €)")
def test_r_two_insurers_one_file_split_by_column():
    res = _run("r_two_insurers_one_file")
    names = {s.insurer for s in res.insurers}
    assert "Algarve Garantia" in names and "Tejo Vida & Não Vida" in names
    assert not [d for d in res.discrepancies if d.insurer.startswith("Tejo") and d.policy_number.startswith("AG")]


@pytest.mark.xfail(strict=True, reason="BE-R-03 estorno of a collected receipt: duplicate_line with POSITIVE delta "
                                       "but text says 'paid twice, in the insurer's favour' (contradiction in email)")
def test_r_negative_line_on_collected_receipt_explained_consistently():
    res = _run("r_negative_premium_matched")
    d = next(x for x in res.discrepancies if x.receipt_number == "11459661")
    favour_insurer = "a favor da seguradora" in d.explanation_pt
    assert not (d.delta > 0 and favour_insurer), (d.type, d.delta, d.explanation_pt)


@pytest.mark.xfail(strict=True, reason="BE-R-04 runs are fork()ed from the threaded uvicorn server; children deadlock "
                                       "on the log-file buffer lock -> 504 after 60 s in ~5% of concurrent runs")
def test_r_killable_runs_do_not_fork_threaded_server():
    """When BE-R-04 is fixed: workers come from a forkserver pool (fork() from the threaded server deadlocked ~5% of
    concurrent runs on the RotatingFileHandler buffer lock)."""
    import api.main as apimain
    ctx = getattr(apimain, "_MP_CTX", None)
    assert ctx is not None and ctx.get_start_method() in ("forkserver", "spawn")


@pytest.mark.xfail(strict=True, reason="BE-R-05 oversized CHUNKED upload is answered 400 'error parsing the body' "
                                       "instead of 413 with the size message")
def test_r_chunked_oversize_is_413():
    from fastapi.testclient import TestClient

    import api.main as apimain

    def gen():
        yield b'--B\r\nContent-Disposition: form-data; name="statements"; filename="x.csv"\r\n\r\n'
        for _ in range(25):
            yield b"a" * (1 << 20)
        yield b"\r\n--B--\r\n"
    r = TestClient(apimain.app).post("/reconcile", content=gen(),
                                     headers={"Content-Type": "multipart/form-data; boundary=B"})
    assert r.status_code == 413, (r.status_code, r.text[:120])


@pytest.mark.xfail(strict=True, reason="BE-R-06 malformed numbers still accepted: '12.5.3' -> 1253, '--5' -> 5")
@pytest.mark.parametrize("raw", ["12.5.3", "--5", "1.23.456,7"])
def test_r_parse_decimal_rejects_malformed_grouping(raw):
    assert parse_decimal(raw) is None
