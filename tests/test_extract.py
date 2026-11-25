import io
from decimal import Decimal as D
from pathlib import Path

import pytest

from core import extract as ex
from core.extract import ExtractionError, extract_statement, parse_llm, resolve_rate

RAW = Path(__file__).resolve().parent.parent / "data" / "raw"
KNOWN = ["Atlântica Seguros", "Lusitânia Proteção", "Tejo Vida & Não Vida", "Norte Mútua", "Algarve Garantia",
         "Zeta Seguros"]


# ------------------------------------------------------------ generic heuristic (in-test fixtures)
def test_generic_csv_latin1_offset_header_totals():
    txt = ("Zeta Seguros - extrato de comissões 2026-10\r\n\r\n"
           "Nº Apólice;Nº Recibo;Cliente;Ramo;Prémio;% Comissão;Valor Comissão\r\n"
           "ZS-001;Z1;José Gonçalves;Automóvel;1.234,56;10,00;123,46\r\n"
           "ZS-002;;Ana Simões;Habitação;200,00;18,00;36,00\r\n"
           "Total;;;;1.434,56;;159,46\r\n")
    r = extract_statement(txt.encode("latin-1"), "zeta.csv", KNOWN)
    assert r.method == "generic" and r.insurer == "Zeta Seguros" and r.period == "2026-10"
    assert [l.policy_number for l in r.lines] == ["ZS-001", "ZS-002"]
    a, b = r.lines
    assert a.premium == D("1234.56") and a.commission_rate == D("0.1") and a.commission_amount == D("123.46")
    assert a.client_name == "José Gonçalves" and b.line_of_business == "home" and b.receipt_number is None
    assert a.source_ref == "zeta.csv linha 4" and a.confidence < 0.99


def test_generic_xlsx_merged_title_rows():
    import openpyxl

    wb = openpyxl.Workbook()
    ws = wb.active
    ws["A1"] = "ZETA SEGUROS"
    ws.merge_cells("A1:F1")
    ws.append([])
    ws.append(["Apólice", "Recibo", "Tomador", "Prémio Comercial", "Taxa", "Comissão"])
    ws.append(["Z9", "R9", "Rui", 100.0, 0.1, 10.0])
    ws.append([None] * 6)
    ws.append(["TOTAL", None, None, 100.0, None, 10.0])
    buf = io.BytesIO()
    wb.save(buf)
    r = extract_statement(buf.getvalue(), "zeta_202610.xlsx", KNOWN)
    assert len(r.lines) == 1 and r.lines[0].commission_rate == D("0.1") and r.period == "2026-10"


def test_generic_pdf_reportlab_grid():
    from reportlab.lib.pagesizes import A4
    from reportlab.platypus import SimpleDocTemplate, Table, TableStyle

    buf = io.BytesIO()
    data = [["Apólice", "Recibo", "Tomador", "Prémio", "Taxa", "Comissão"],
            ["Z-1", "R1", "Ana", "1.000,00", "10,00%", "100,00"],
            ["Z-2", "R2", "Rui", "50,00", "10,00%", "5,00"],
            ["TOTAL", "", "", "1.050,00", "", "105,00"]]
    t = Table(data)
    t.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.5, "black")]))
    SimpleDocTemplate(buf, pagesize=A4).build([t])
    r = extract_statement(buf.getvalue(), "zeta_seguros_2026-10.pdf", KNOWN)
    assert [l.commission_amount for l in r.lines] == [D("100.00"), D("5.00")]


def test_garbage_file_raises():
    with pytest.raises(ExtractionError):
        extract_statement(b"%PDF-1.4 garbage", "x.pdf", KNOWN)
    with pytest.raises(ExtractionError):
        extract_statement(b"hello;world\n1;2\n", "x.csv", KNOWN)


def test_resolve_rate_units():
    assert resolve_rate("10,00", D("100"), D("10"), "points") == D("0.1")
    assert resolve_rate(0.1, D("100"), D("10"), "fraction") == D("0.1")
    assert resolve_rate("0,50", D("100"), D("0.50"), "auto") == D("0.005")  # points reading explains amount
    assert resolve_rate("0,10", D("100"), D("10"), "auto") == D("0.1")


def test_llm_disabled_without_key(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    assert not ex.llm_enabled()
    with pytest.raises(ExtractionError):
        parse_llm("x", "f.pdf", "Zeta", "2026-10")


def test_llm_parser_with_injected_client():
    fake = {"content": [{"type": "text", "text": 'Here: [{"policy_number":"Z1","receipt_number":"R1","client_name":"Ana",'
                                                 '"line_of_business":"auto","premium":"100.00","commission_rate":"0.1",'
                                                 '"commission_amount":"10.00","row":"3"}]'}]}
    lines = parse_llm("Z1 R1 Ana 100,00 10% 10,00", "f.pdf", "Zeta", "2026-10", post=lambda body: fake)
    assert len(lines) == 1 and lines[0].commission_amount == D("10.00") and lines[0].confidence == 0.7


# ------------------------------------------------------------ real synthetic files (known layouts)
needs_data = pytest.mark.skipif(not (RAW / "recibos_cobrados_2026-10.csv").exists(), reason="synthetic data missing")

FILES = {
    "atlantica_seguros_extrato_2026-10.pdf": ("layout:atlantica_pdf_grid", "Atlântica Seguros"),
    "lusitania_protecao_extrato_comissoes_2026-10.pdf": ("layout:lusitania_pdf_sections", "Lusitânia Proteção"),
    "tejo_vida_nao_vida_comissoes_2026-10.xlsx": ("layout:tejo_xlsx", "Tejo Vida & Não Vida"),
    "norte_mutua_extrato_2026-10.xlsx": ("layout:norte_mutua_xlsx_offset", "Norte Mútua"),
    "algarve_garantia_comissoes_202610.csv": ("layout:algarve_csv_latin1", "Algarve Garantia"),
}


def _stated_total(name: str, data: bytes) -> D:
    """Read the file's own TOTAL row independently of the parser."""
    import re

    text = ex.raw_text(ex.file_kind(name, data), data)
    for ln in text.splitlines()[::-1]:
        if re.match(r"\s*(TOTAL|Total do Extrato|TOTAL GERAL)\b", ln):
            nums = re.findall(r"-?[\d.]*\d,\d{2}|-?\d+\.\d+|\d+", ln.replace(";", " "))
            return ex.parse_decimal(nums[-1])
    raise AssertionError("no total row")


@needs_data
@pytest.mark.parametrize("name", list(FILES))
def test_known_layouts(name):
    data = (RAW / name).read_bytes()
    r = extract_statement(data, name, KNOWN)
    method, insurer = FILES[name]
    assert r.method == method and r.insurer == insurer and r.period == "2026-10"
    assert len(r.lines) > 20 and not r.warnings
    assert all(l.line_of_business != "other" for l in r.lines)
    assert all(l.commission_rate is not None and l.commission_rate < 1 for l in r.lines)
    assert sum(l.commission_amount for l in r.lines) == _stated_total(name, data)


@needs_data
@pytest.mark.parametrize("name", list(FILES))
def test_generic_fallback_reads_real_files(name, monkeypatch):
    monkeypatch.setattr(ex, "LAYOUTS", [])
    data = (RAW / name).read_bytes()
    r = extract_statement(data, name, KNOWN)
    assert r.method == "generic" and r.insurer == FILES[name][1]
    assert sum(l.commission_amount for l in r.lines) == _stated_total(name, data)
