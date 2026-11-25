"""Mutation harness as tests (backend-auditor). See tests/audit/mutations.py for the mutations.

Passing tests document robustness that works. xfail(strict=True) tests document bugs (AUDIT-NN == BE-NN in
audits/backend_audit.md): they fail today and will turn into XPASS (= suite failure) once fixed, so whoever fixes
the bug must also remove the marker.
"""
import pytest

from core.pipeline import DATA_RAW

from .mutations import run

pytestmark = pytest.mark.skipif(not (DATA_RAW / "recibos_cobrados_2026-10.csv").exists(), reason="no data")

OK = {"same"}
GRACEFUL = {"same", "warning", "input_err"}

CASES = [
    # (mutation, acceptable outcomes, warning keywords, xfail reason)
    ("reorder_statement_cols", OK, (), None),
    ("reorder_receipts_cols_safe", OK, (), None),
    ("reorder_receipts_cols", OK, (), None),
    ("synonym_statement_headers", OK, (), None),
    ("synonym_statement_headers_2", OK, (), None),
    ("synonym_receipts_headers", OK, (), None),
    ("blank_rows", OK, (), None),
    ("blank_rows_xlsx", OK, (), None),
    ("thousands_sep", OK, (), None),
    ("en_decimal_receipts", OK, (), None),
    ("second_sheet_copy", OK, (), None),
    ("bom_csv_statement", OK, (), None),
    ("latin1_receipts", OK, (), None),
    ("scanned_pdf", GRACEFUL, ("digitalizado",), None),
    ("receipts_as_statement", GRACEFUL, ("recibos",), None),
    ("empty_statement", GRACEFUL, ("vazio",), None),
    ("other_period_statement", GRACEFUL, ("período",), None),
    ("duplicate_file", GRACEFUL, ("duplicad", "idêntic", "repetid"), None),
    ("header_only_receipts", {"input_err", "warning"}, ("recibo",), None),
    ("other_period_new_ids", GRACEFUL, ("período",), None),
    ("receipts_two_months", OK, (), None),
    ("clawback_line", {"warning"}, ("estorno", "negativ"), None),
    ("dup_receipt_in_export", GRACEFUL, ("duplicad", "repetid"), None),
]


@pytest.mark.parametrize("name,ok,words,xf", [
    pytest.param(*c, marks=pytest.mark.xfail(strict=True, reason=c[3])) if c[3] else pytest.param(*c) for c in CASES
], ids=[c[0] for c in CASES])
def test_mutation(name, ok, words, xf):
    o = run(name, words)
    assert o.kind in ok, f"{name}: {o.kind} {o.detail}"


def test_second_sheet_first_no_spurious_period_warning():
    """Headline unchanged when the summary sheet comes first (works)."""
    assert run("second_sheet_first").kind in {"same", "warning"}


def test_second_sheet_first_period():
    o = run("second_sheet_first")
    assert o.kind == "same" and "período" not in o.detail, o.detail


def test_corrupt_cell_not_silently_parsed():
    o = run("corrupt_cell_generic")
    assert o.n == 15, o.detail
