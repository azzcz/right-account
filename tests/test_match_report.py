from datetime import date
from decimal import Decimal as D

from core.match import fmt_eur, reconcile_lines
from core.models import CommissionLine, Receipt
from core.rates import load_rates
from core.report import build_summaries, discrepancies_csv

RATES = load_rates({"rates": [
    {"insurer": "Atlântica Seguros", "line_of_business": "auto", "rate": "0.1000"},
    {"insurer": "Atlântica Seguros", "line_of_business": "home", "rate": "0.1800"},
]})
INS = "Atlântica Seguros"


def rec(pol, no, prem, name="Ana Maria Sá", lob="auto"):
    return Receipt(insurer=INS, policy_number=pol, receipt_number=no, client_name=name, line_of_business=lob,
                   premium=D(prem), collected_date=date(2026, 10, 2), period="2026-10", source_ref=f"recibos linha {no}")


def line(pol, no, prem, rate, amt, name="Ana Maria Sá", lob="auto", ref="x"):
    return CommissionLine(insurer=INS, statement_period="2026-10", policy_number=pol, client_name=name,
                          line_of_business=lob, receipt_number=no, premium=D(prem),
                          commission_rate=None if rate is None else D(rate), commission_amount=D(amt), source_ref=ref)


def run(lines, receipts):
    return reconcile_lines(lines, receipts, RATES)


def types(m):
    return sorted(d.type for d in m.discrepancies)


def test_clean_match():
    m = run([line("AU-1", "R1", "100.00", "0.10", "10.00")], [rec("AU-1", "R1", "100.00")])
    assert m.discrepancies == [] and m.stats.matched == 1


def test_missing_commission():
    m = run([line("AU-1", "R1", "100.00", "0.10", "10.00")], [rec("AU-1", "R1", "100.00"), rec("AU-2", "R2", "234.55")])
    (d,) = m.discrepancies
    assert d.type == "missing_commission" and d.delta == D("23.46")  # 23.455 HALF_UP
    assert d.expected == D("23.46") and d.severity == "high"


def test_rate_mismatch():
    m = run([line("AU-1", "R1", "200.00", "0.08", "16.00")], [rec("AU-1", "R1", "200.00")])
    (d,) = m.discrepancies
    assert d.type == "rate_mismatch" and d.delta == D("4.00")


def test_amount_mismatch_and_rounding_tolerance():
    m = run([line("AU-1", "R1", "200.00", "0.10", "15.00"), line("AU-2", "R2", "200.00", "0.10", "20.01")],
            [rec("AU-1", "R1", "200.00"), rec("AU-2", "R2", "200.00")])
    assert types(m) == ["amount_mismatch"]
    assert m.discrepancies[0].delta == D("5.00")


def test_amount_mismatch_without_rate_column():
    m = run([line("AU-1", "R1", "200.00", None, "15.00")], [rec("AU-1", "R1", "200.00")])
    assert types(m) == ["amount_mismatch"]


def test_premium_mismatch():
    m = run([line("AU-1", "R1", "180.00", "0.10", "18.00")], [rec("AU-1", "R1", "200.00")])
    (d,) = m.discrepancies
    assert d.type == "premium_mismatch" and d.delta == D("2.00")


def test_duplicate_line_is_negative():
    m = run([line("AU-1", "R1", "100.00", "0.10", "10.00", ref="a"), line("AU-1", "R1", "100.00", "0.10", "10.00", ref="b")],
            [rec("AU-1", "R1", "100.00")])
    (d,) = m.discrepancies
    assert d.type == "duplicate_line" and d.delta == D("-10.00")
    assert any("a" in e for e in d.evidence) and any("b" in e for e in d.evidence)


def test_unknown_policy_is_negative():
    m = run([line("AU-9", "R9", "100.00", "0.10", "10.00")], [])
    (d,) = m.discrepancies
    assert d.type == "unknown_policy" and d.delta == D("-10.00")


def test_fuzzy_noise_not_flagged():
    m = run([line("au 0001", None, "100.00", "0.10", "10.00", name="ANA MARIA SA")], [rec("AU-0001", "R1", "100.00")])
    assert m.discrepancies == [] and m.stats.fuzzy_matched == 1 and len(m.fuzzy) == 1


def test_same_policy_two_receipts_not_duplicate():
    m = run([line("SA-1", "R1", "50.00", "0.10", "5.00"), line("SA-1", "R2", "50.00", "0.10", "5.00")],
            [rec("SA-1", "R1", "50.00"), rec("SA-1", "R2", "50.00")])
    assert m.discrepancies == []


def test_noise_line_does_not_steal_receipt_of_later_exact_line():
    # noise line (no receipt no.) listed first; exact receipt-number line later must still match R1
    m = run([line("SA1", None, "50.00", "0.10", "5.00"), line("SA-1", "R1", "50.00", "0.10", "5.00")],
            [rec("SA-1", "R1", "50.00"), rec("SA-1", "R2", "50.00")])
    assert m.discrepancies == []


def test_insurer_without_statement_is_warning_not_missing():
    other = Receipt(insurer="Norte Mútua", policy_number="N1", receipt_number="X", client_name="A", line_of_business="auto",
                    premium=D("10"), collected_date=date(2026, 10, 1), period="2026-10")
    m = run([line("AU-1", "R1", "100.00", "0.10", "10.00")], [rec("AU-1", "R1", "100.00"), other])
    assert m.discrepancies == [] and any("Norte Mútua" in w for w in m.warnings)


def test_determinism():
    ls = [line("AU-1", "R1", "200.00", "0.08", "16.00"), line("AU-9", "R9", "1", "0.1", "0.10")]
    rs = [rec("AU-1", "R1", "200.00"), rec("AU-3", "R3", "10.00")]
    a, b = run(ls, rs), run(ls, rs)
    assert [d.model_dump() for d in a.discrepancies] == [d.model_dump() for d in b.discrepancies]


def test_summaries_email_csv():
    ls = [line("AU-1", "R1", "200.00", "0.08", "16.00"), line("AU-1", "R1", "200.00", "0.08", "16.00", ref="dup")]
    rs = [rec("AU-1", "R1", "200.00")]
    m = run(ls, rs)
    sums, totals = build_summaries("2026-10", ls, rs, m, {})
    (s,) = sums
    assert s.statement_total == D("32.00") and s.owed_to_broker == D("4.00") and s.overpaid_by_insurer == D("16.00")
    assert s.net_claim == D("-12.00") and s.invoice_amount == D("32.00")
    assert totals.owed_to_broker == D("4.00")
    assert "Exmos. Senhores" in s.email_draft_pt and "outubro de 2026" in s.email_draft_pt
    assert "Dear Sir or Madam" in s.email_draft_en
    csv_text = discrepancies_csv(m.discrepancies)
    assert csv_text.splitlines()[0].startswith("id;seguradora;tipo") and "4,00" in csv_text


def test_fmt_eur():
    assert fmt_eur(D("1234.5")) == "1.234,50 €" and fmt_eur(D("-3")) == "-3,00 €"


def test_lone_estorno_on_collected_receipt_is_clawback_with_consistent_text():
    from core.report import email_item, type_label
    m = run([line("AU-1", "R1", "-100.00", "0.10", "-10.00")], [rec("AU-1", "R1", "100.00")])
    (d,) = m.discrepancies
    assert d.is_clawback and d.delta == D("20.00")  # 10 due + 10 reversed
    assert "a seu favor" in d.explanation_pt and "a favor da seguradora" not in d.explanation_pt
    assert "solicitamos a reposição" in email_item(d, "pt") and type_label(d, "en") == "Unjustified clawback"


def test_estorno_after_payment_same_receipt():
    m = run([line("AU-1", "R1", "100.00", "0.10", "10.00", ref="a"), line("AU-1", "R1", "-100.00", "0.10", "-10.00", ref="b")],
            [rec("AU-1", "R1", "100.00")])
    (d,) = m.discrepancies
    assert d.is_clawback and d.delta == D("10.00") and d.type == "amount_mismatch"
