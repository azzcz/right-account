from decimal import Decimal

import pytest

from core.receipts import ReceiptsError, parse_receipts

CSV = ("Companhia;Apólice;Recibo;Tomador;Ramo;Fracionamento;Prémio Comercial;Prémio Total;Data Cobrança;Estado;Período\r\n"
       "Atlântica Seguros;AU-0001;R1;Ana Sá;Automóvel;Anual;1234,56;1400,00;02/10/2026;Cobrado;2026-10\r\n"
       "Atlântica Seguros;AU-0002;R2;João Pé;Multirriscos Habitação;Mensal;18,40;20,57;03/10/2026;Cobrado;2026-10\r\n")


def test_parse_receipts_utf8_bom():
    recs, warns = parse_receipts(CSV.encode("utf-8-sig"), "recibos.csv")
    assert len(recs) == 2 and not warns
    assert recs[0].premium == Decimal("1234.56")  # Prémio Comercial, not Prémio Total
    assert recs[1].line_of_business == "home"
    assert recs[0].period == "2026-10" and recs[0].collected_date.day == 2
    assert recs[0].source_ref == "recibos.csv linha 2"


def test_parse_receipts_latin1_with_title_and_total():
    data = ("Exportação de recibos\r\n\r\n" + CSV + "TOTAL;;;;;;1252,96;;;;\r\n").encode("latin-1")
    recs, _ = parse_receipts(data, "recibos.csv")
    assert [r.receipt_number for r in recs] == ["R1", "R2"]


def test_parse_receipts_bad_file():
    with pytest.raises(ReceiptsError):
        parse_receipts(b"foo;bar\n1;2\n", "x.csv")
