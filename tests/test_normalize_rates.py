from decimal import Decimal

import pytest

from core.models import money
from core.normalize import norm_insurer, norm_lob, norm_policy, parse_decimal, parse_rate
from core.rates import load_rates


@pytest.mark.parametrize("raw,exp", [
    ("1.234,56", "1234.56"), ("1,234.56", "1234.56"), ("1234,56", "1234.56"), ("€ 12,30", "12.30"),
    ("(5,00)", "-5.00"), ("-3,20", "-3.20"), ("12.345.678,9", "12345678.9"), ("0.105", "0.105"),
    (12.3, "12.3"), (7, "7"), ("1 234,56 €", "1234.56"),
])
def test_parse_decimal(raw, exp):
    assert parse_decimal(raw) == Decimal(exp)


@pytest.mark.parametrize("raw", ["", None, "abc", "TOTAL", float("nan")])
def test_parse_decimal_none(raw):
    assert parse_decimal(raw) is None


def test_money_half_up():
    assert money(Decimal("0.125")) == Decimal("0.13")
    assert money(Decimal("2.675")) == Decimal("2.68")  # float would give 2.67
    assert money("-0.005") == Decimal("-0.01")


@pytest.mark.parametrize("raw,exp", [("10%", "0.1"), ("10,00", "0.1"), ("0.10", "0.1"), (10, "0.1"), ("9,5 %", "0.095")])
def test_parse_rate(raw, exp):
    assert parse_rate(raw) == Decimal(exp)


@pytest.mark.parametrize("a,b", [("AU-00123", "AU123"), ("au 123", "AU123"), ("0046 040 639", "46040639"),
                                 ("AT-0222885", "AT222885"), ("ag 132 735", "AG132735")])
def test_norm_policy(a, b):
    assert norm_policy(a) == b


@pytest.mark.parametrize("raw,exp", [
    ("Automóvel", "auto"), ("MRH", "home"), ("02 - Multirriscos Habitação", "home"), ("SAU", "health"),
    ("Vida Risco", "life"), ("AT", "workers_comp"), ("Acidentes Trabalho", "workers_comp"),
    ("Resp. Civil", "liability"), ("RESPONSABILIDADE CIVIL", "liability"), ("Habitação", "home"), ("???", "other"),
])
def test_norm_lob(raw, exp):
    assert norm_lob(raw) == exp


def test_norm_insurer():
    assert norm_insurer("Tejo Vida & Não Vida") == norm_insurer("TEJO VIDA E NAO VIDA, S.A.")
    assert norm_insurer("Atlântica Seguros") == norm_insurer("Atlântica Seguros, S.A.")


def test_rates_shapes():
    a = load_rates({"rates": [{"insurer": "X Seguros", "line_of_business": "auto", "rate": "0.1000"}]})
    b = load_rates({"X Seguros": {"auto": 10}})
    c = load_rates([{"insurer": "X Seguros", "line_of_business": "Automóvel", "rate": "10%"}])
    for t in (a, b, c):
        assert t.get("X", "auto") == Decimal("0.1")
        assert t.get("X Seguros, S.A.", "home") is None
