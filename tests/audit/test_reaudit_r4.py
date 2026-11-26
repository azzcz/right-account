"""Round-4 re-audit probes (backend-auditor): netting edge cases. Bugs are strict xfails tagged BE-R4-NN
(audits/backend_reaudit_r4.md)."""
from decimal import Decimal as D

import pytest

from core.pipeline import DATA_RAW, reconcile

from . import mutations as M
from .test_correctness_audit import RATES, line, rec, reconcile_lines

pytestmark = pytest.mark.skipif(not (DATA_RAW / "recibos_cobrados_2026-10.csv").exists(), reason="no data")
OWED, OVER, N = D("1276.88"), D("187.92"), 15


def _head(name):
    s, r = M.MUTATIONS[name]()
    res = reconcile(s, r)
    return res.totals.owed_to_broker, res.totals.overpaid_by_insurer, len(res.discrepancies)


# ---------------- netting edge cases that work ----------------
def test_r4_three_lines_pay_reverse_repay():
    assert _head("r4_three_lines_pay_reverse_repay") == (OWED, OVER, N)


def test_r4_net_crossing_zero_on_collected_receipt():
    assert _head("r4_net_crosses_zero") == (OWED + D("100.00"), OVER, N + 1)


@pytest.mark.parametrize("name,over,n", [("r4_acerto_leaves_2_cents", OVER - D("36.00"), N - 1),
                                         ("r4_acerto_leaves_3_cents", OVER - D("35.97"), N)])
def test_r4_tolerance_boundary_net(name, over, n):
    assert _head(name) == (OWED, over, n)


def test_r4_netting_never_crosses_insurers():
    a = line(no="R1", amt="10.00")
    b = line(no="R1", amt="-10.00").model_copy(update={"insurer": "Outra"})
    out = reconcile_lines([a, b], [rec()], RATES)
    assert [d.type for d in out.discrepancies] == ["unknown_policy"]  # Outra's estorno stays its own (informational)
    assert out.discrepancies[0].delta == 0


def test_r4_two_identical_plus_one_reverse_nets_to_one_payment():
    out = reconcile_lines([line(), line(ref="s2"), line(amt="-10.00", ref="s3")], [rec()], RATES)
    assert out.discrepancies == []


# ---------------- bugs ----------------
@pytest.mark.parametrize("name", ["r4_reverse_without_receipt_no", "r4_reverse_receipt_leading_zero"])
def test_r4_reversal_netted_by_policy_or_normalised_receipt(name):
    assert _head(name) == (OWED + D("82.92"), OVER, N + 1)


def test_r4_pass4_prefers_in_period_receipt():
    assert _head("r4_twins_premium_mismatch_no_recno") == _head("r4_twins_premium_mismatch_single_month")


# ---------------- final verification (backend-auditor) ----------------
@pytest.mark.xfail(strict=True, reason="BE-F-01 receipt-less reversal with a DIFFERENT premium (-250 vs 518,26, dated "
                                       "September) is attached to the only receipt group on the policy and claimed as "
                                       "'estorno indevido' +40 € in the insurer email; ambiguous -> should stay informational")
def test_f_loose_reversal_with_other_premium_not_claimed():
    s = M._alg_line("11459661")
    stm, rec_ = M._alg_with([[s[0], s[1], "", s[3], "15-09-2026", "-250,00", s[6], "-40,00"]])
    res = reconcile(stm, rec_)
    assert res.totals.owed_to_broker == OWED, res.totals.owed_to_broker
