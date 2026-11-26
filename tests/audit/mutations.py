"""Mutation harness (backend-auditor). Each mutation perturbs the synthetic demo inputs in memory (never touches
data/) and returns (statements, receipts_file). `run()` classifies the outcome against the unmutated baseline:

  same      -> identical headline (owed / overpaid / discrepancy count)
  warning   -> headline differs but a warning naming the problem is shown
  crash     -> an exception escaped core.pipeline.reconcile (other than InputError)
  input_err -> InputError (clean, user-facing refusal)
  WRONG     -> headline differs and no relevant warning (worst: silent wrong answer)
  correct   -> headline differs exactly as the ground truth for that mutation says (a new, correct flag)
"""
from __future__ import annotations

import csv
import io
from dataclasses import dataclass
from decimal import Decimal
from typing import Callable

import openpyxl

from core.pipeline import InputError, demo_files, reconcile

Files = tuple[list[tuple[str, bytes]], tuple[str, bytes]]

ALG = "algarve_garantia_comissoes_202610.csv"
TEJO = "tejo_vida_nao_vida_comissoes_2026-10.xlsx"
NORTE = "norte_mutua_extrato_2026-10.xlsx"
ATL = "atlantica_seguros_extrato_2026-10.pdf"


def base() -> Files:
    stm, rec = demo_files()
    return list(stm), rec


def _get(stm, name) -> bytes:
    return next(b for n, b in stm if n == name)


def _put(stm, name, data, new_name=None):
    return [((new_name or n), data) if n == name else (n, b) for n, b in stm]


def _csv_rows(data: bytes, enc: str) -> list[list[str]]:
    return list(csv.reader(io.StringIO(data.decode(enc)), delimiter=";"))


def _csv_bytes(rows, enc: str) -> bytes:
    buf = io.StringIO()
    csv.writer(buf, delimiter=";", lineterminator="\r\n").writerows(rows)
    return buf.getvalue().encode(enc)


def _reorder(rows, order):
    return [[r[i] if i < len(r) else "" for i in order] for r in rows]


def _thousands(v: str) -> str:
    # "5860,00" -> "5.860,00"
    if "," not in v:
        return v
    whole, frac = v.split(",")
    neg = whole.startswith("-")
    whole = whole.lstrip("-")
    if not whole.isdigit():
        return v
    return ("-" if neg else "") + f"{int(whole):,}".replace(",", ".") + "," + frac


def _xlsx_edit(data: bytes, fn) -> bytes:
    wb = openpyxl.load_workbook(io.BytesIO(data))
    fn(wb)
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


# ------------------------------------------------------------------ mutations
def m_reorder_statement_cols() -> Files:
    stm, rec = base()
    rows = _csv_rows(_get(stm, ALG), "latin-1")
    order = [7, 5, 3, 1, 2, 0, 6, 4]
    return _put(stm, ALG, _csv_bytes(_reorder(rows, order), "latin-1")), rec


def m_reorder_receipts_cols() -> Files:
    """Receipts export with 'Prémio Total' before 'Prémio Comercial' (column order is a per-installation setting)."""
    stm, (rn, rb) = base()
    rows = _csv_rows(rb, "utf-8-sig")
    order = [0, 1, 2, 3, 4, 5, 7, 6, 8, 9, 10]
    return stm, (rn, _csv_bytes(_reorder(rows, order), "utf-8-sig"))


def m_reorder_receipts_cols_safe() -> Files:
    """Receipts columns shuffled but Prémio Comercial still before Prémio Total."""
    stm, (rn, rb) = base()
    rows = _csv_rows(rb, "utf-8-sig")
    order = [10, 3, 2, 1, 0, 6, 7, 4, 5, 8, 9]
    return stm, (rn, _csv_bytes(_reorder(rows, order), "utf-8-sig"))


def m_synonym_statement_headers() -> Files:
    stm, rec = base()
    rows = _csv_rows(_get(stm, ALG), "latin-1")
    rows[0] = ["Ramo", "N.º Apólice", "N.º Recibo", "Tomador do Seguro", "Data Cobrança", "Prémio Comercial",
               "% Comissão", "Valor Comissão"]
    return _put(stm, ALG, _csv_bytes(rows, "latin-1")), rec


def m_synonym_statement_headers_2() -> Files:
    """Other plausible PT wording: 'Prémio Líquido', 'Remuneração', 'Nº Aviso', 'Segurado'."""
    stm, rec = base()
    rows = _csv_rows(_get(stm, ALG), "latin-1")
    rows[0] = ["Produto", "Nº Contrato", "Nº Aviso", "Segurado", "Data Pagamento", "Prémio Líquido",
               "Taxa", "Remuneração"]
    return _put(stm, ALG, _csv_bytes(rows, "latin-1")), rec


def m_synonym_receipts_headers() -> Files:
    stm, (rn, rb) = base()
    rows = _csv_rows(rb, "utf-8-sig")
    rows[0] = ["Seguradora", "N.º Apólice", "N.º Recibo", "Cliente", "Ramo", "Fracionamento", "Prémio Simples",
               "Prémio Total", "Data Pagamento", "Estado", "Mês"]
    return stm, (rn, _csv_bytes(rows, "utf-8-sig"))


def m_blank_rows() -> Files:
    stm, (rn, rb) = base()
    rows = _csv_rows(_get(stm, ALG), "latin-1")
    rows = rows[:1] + [[""] * 8] + [x for r in rows[1:] for x in (r, [";" * 0] * 0 or [""] * 8)]
    stm = _put(stm, ALG, _csv_bytes(rows, "latin-1"))
    rr = _csv_rows(rb, "utf-8-sig")
    rr = rr[:1] + [x for r in rr[1:] for x in (r, [])]
    return stm, (rn, _csv_bytes(rr, "utf-8-sig"))


def m_blank_rows_xlsx() -> Files:
    stm, rec = base()

    def fn(wb):
        ws = wb["Comissões"]
        for i in range(ws.max_row, 2, -3):
            ws.insert_rows(i)
    return _put(stm, TEJO, _xlsx_edit(_get(stm, TEJO), fn)), rec


def m_thousands_sep() -> Files:
    stm, (rn, rb) = base()
    rows = _csv_rows(_get(stm, ALG), "latin-1")
    rows = rows[:1] + [[_thousands(c) if j in (5, 7) else c for j, c in enumerate(r)] for r in rows[1:]]
    stm = _put(stm, ALG, _csv_bytes(rows, "latin-1"))
    rr = _csv_rows(rb, "utf-8-sig")
    rr = rr[:1] + [[_thousands(c) if j in (6, 7) else c for j, c in enumerate(r)] for r in rr[1:]]
    return stm, (rn, _csv_bytes(rr, "utf-8-sig"))


def m_en_decimal_receipts() -> Files:
    """Receipts exported with '.' decimal and ',' thousands (EN locale install): 5,860.00."""
    stm, (rn, rb) = base()
    rr = _csv_rows(rb, "utf-8-sig")

    def en(v):
        t = _thousands(v)
        return t.replace(".", "#").replace(",", ".").replace("#", ",")
    rr = rr[:1] + [[en(c) if j in (6, 7) else c for j, c in enumerate(r)] for r in rr[1:]]
    return stm, (rn, _csv_bytes(rr, "utf-8-sig"))


def m_second_sheet_first() -> Files:
    """Tejo workbook with an extra 'Notas' sheet placed first, and Norte Mútua with 'Resumo' moved first."""
    stm, rec = base()

    def fn_t(wb):
        ws = wb.create_sheet("Notas", 0)
        ws.append(["Notas ao extrato"])
        ws.append(["Valores em EUR"])

    def fn_n(wb):
        wb.move_sheet("Resumo", offset=-1)
    stm = _put(stm, TEJO, _xlsx_edit(_get(stm, TEJO), fn_t))
    stm = _put(stm, NORTE, _xlsx_edit(_get(stm, NORTE), fn_n))
    return stm, rec


def m_second_sheet_copy() -> Files:
    """Tejo sheet renamed (no layout sheet name) + a second sheet that is a copy of the data (e.g. 'Comissões (2)')."""
    stm, rec = base()

    def fn(wb):
        ws = wb["Comissões"]
        ws.title = "Outubro"
        wb.copy_worksheet(ws).title = "Outubro (cópia)"
    return _put(stm, TEJO, _xlsx_edit(_get(stm, TEJO), fn)), rec


def m_bom_csv_statement() -> Files:
    stm, rec = base()
    return _put(stm, ALG, _get(stm, ALG).decode("latin-1").encode("utf-8-sig")), rec


def m_latin1_receipts() -> Files:
    stm, (rn, rb) = base()
    return stm, (rn, rb.decode("utf-8-sig").encode("cp1252"))


def m_scanned_pdf() -> Files:
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4, invariant=1)
    for y in range(100, 700, 20):  # a picture of a table: lines only, no text layer
        c.line(50, y, 550, y)
    c.showPage()
    c.save()
    stm, rec = base()
    return stm + [("digitalizado_seguradora_x.pdf", buf.getvalue())], rec


def m_duplicate_file() -> Files:
    stm, rec = base()
    return stm + [("algarve_garantia_comissoes_202610 (1).csv", _get(stm, ALG))], rec


def m_receipts_as_statement() -> Files:
    stm, rec = base()
    return stm + [("recibos_cobrados_2026-10.csv", rec[1])], rec


def m_empty_statement() -> Files:
    stm, rec = base()
    return stm + [("vazio.csv", b""), ("vazio.xlsx", b""), ("vazio.pdf", b"")], rec


def m_header_only_receipts() -> Files:
    stm, (rn, rb) = base()
    return stm, (rn, rb.split(b"\r\n")[0] + b"\r\n")


def m_big_statement() -> Files:
    """~12 MB CSV statement (padding note rows). Core has no size limit; the API rejects >10 MB."""
    stm, rec = base()
    data = _get(stm, ALG)
    pad = (b"Nota;" + b"x" * 200 + b";;;;;;\r\n") * 60_000
    return _put(stm, ALG, data + pad), rec


def m_other_period_statement() -> Files:
    """Algarve statement for September (filename + dates), receipts for October."""
    stm, rec = base()
    rows = _csv_rows(_get(stm, ALG), "latin-1")
    rows = rows[:1] + [[c.replace("-10-2026", "-09-2026") for c in r] for r in rows[1:]]
    return _put(stm, ALG, _csv_bytes(rows, "latin-1"), "algarve_garantia_comissoes_202609.csv"), rec


def m_other_period_no_hint() -> Files:
    """Same as above but the filename carries no period (period only visible in the row dates)."""
    stm, rec = base()
    rows = _csv_rows(_get(stm, ALG), "latin-1")
    rows = rows[:1] + [[c.replace("-10-2026", "-09-2026") for c in r] for r in rows[1:]]
    return _put(stm, ALG, _csv_bytes(rows, "latin-1"), "algarve_garantia_extrato.csv"), rec


def m_corrupt_cell_generic() -> Files:
    """Unknown layout (synonym headers -> generic parser) with one premium typed as '12O,50' (letter O)."""
    stm, rec = base()
    rows = _csv_rows(_get(stm, ALG), "latin-1")
    rows[0] = ["Ramo", "N.º Apólice", "N.º Recibo", "Tomador do Seguro", "Data Cobrança", "Prémio Comercial",
               "% Comissão", "Valor Comissão"]
    rows[5][5] = rows[5][5].replace("1", "l").replace("0", "O") if any(ch in rows[5][5] for ch in "10") else "x"
    return _put(stm, ALG, _csv_bytes(rows, "latin-1")), rec


def m_clawback_line() -> Files:
    """A realistic 'estorno' line: negative premium & commission for a receipt the broker does not hold."""
    stm, rec = base()
    rows = _csv_rows(_get(stm, ALG), "latin-1")
    rows.insert(len(rows) - 1, ["Automóvel", "AG999001", "99999001", "Cliente Estornado", "15-10-2026", "-200,00",
                                "8,50", "-17,00"])
    return _put(stm, ALG, _csv_bytes(rows, "latin-1")), rec


def m_dup_receipt_in_export() -> Files:
    """Receipts export with one row duplicated (e.g. two exports concatenated)."""
    stm, (rn, rb) = base()
    rr = _csv_rows(rb, "utf-8-sig")
    rr.append(rr[1])
    return stm, (rn, _csv_bytes(rr, "utf-8-sig"))


def m_other_period_new_ids() -> Files:
    """A genuine September Algarve statement (different receipts/policies), no period in filename or text."""
    stm, rec = base()
    rows = _csv_rows(_get(stm, ALG), "latin-1")
    rows = rows[:1] + [[c.replace("-10-2026", "-09-2026") for c in r[:1]] + [r[1] + "S" if r[1] and r[0] != "TOTAL" else r[1],
                       r[2] + "9" if r[2] else r[2]] + [c.replace("-10-2026", "-09-2026") for c in r[3:]] for r in rows[1:]]
    return _put(stm, ALG, _csv_bytes(rows, "latin-1"), "algarve_garantia_extrato.csv"), rec


def m_receipts_two_months() -> Files:
    """Receipts export covering Sept + Oct (broker exported a date range): one September Algarve receipt added."""
    stm, (rn, rb) = base()
    rr = _csv_rows(rb, "utf-8-sig")
    rr.append(["Algarve Garantia", "AG555001", "55500101", "Rita Sousa", "Automóvel", "Anual", "300,00", "335,00",
               "28/09/2026", "Cobrado", "2026-09"])
    return stm, (rn, _csv_bytes(rr, "utf-8-sig"))


# ======================= re-audit mutations (R-*) =======================
def _alg_rows(stm):
    return _csv_rows(_get(stm, ALG), "latin-1")


def _set_alg_total(rows):
    """Recompute the Algarve trailer so the TOTAL-row check stays consistent with the body."""
    body = [r for r in rows[1:] if r and r[0] != "TOTAL"]
    from decimal import Decimal as _D
    sp = sum((_D(r[5].replace(".", "").replace(",", ".")) for r in body), _D("0"))
    sc = sum((_D(r[7].replace(".", "").replace(",", ".")) for r in body), _D("0"))
    return [rows[0]] + body + [["TOTAL", "", "", "", "", f"{sp:.2f}".replace(".", ","), "", f"{sc:.2f}".replace(".", ",")]]


def m_r_late_receipts() -> Files:
    """Realistic timing difference: 2 receipts the broker collected on 30/09 (export period 2026-09) appear on the
    insurer's October statement. Truth: they are paid correctly; nothing should be flagged."""
    stm, (rn, rb) = base()
    rows = _alg_rows(stm)
    rows.insert(1, ["Automóvel", "AG900001", "90000001", "Rita Sousa", "30-09-2026", "300,00", "8,50", "25,50"])
    rows.insert(2, ["Automóvel", "AG900002", "90000002", "Rui Matos", "30-09-2026", "200,00", "8,50", "17,00"])
    rr = _csv_rows(rb, "utf-8-sig")
    rr += [["Algarve Garantia", "AG900001", "90000001", "Rita Sousa", "Automóvel", "Anual", "300,00", "335,00",
            "30/09/2026", "Cobrado", "2026-09"],
           ["Algarve Garantia", "AG900002", "90000002", "Rui Matos", "Automóvel", "Anual", "200,00", "223,00",
            "30/09/2026", "Cobrado", "2026-09"]]
    return _put(stm, ALG, _csv_bytes(_set_alg_total(rows), "latin-1")), (rn, _csv_bytes(rr, "utf-8-sig"))


def m_r_mixed_periods_in_statement() -> Files:
    """Half of the Algarve lines dated September (same receipts). Majority still October -> same result expected."""
    stm, rec = base()
    rows = _alg_rows(stm)
    rows = rows[:1] + [[c.replace("-10-2026", "-09-2026") if (j == 4 and i % 3 == 0) else c for j, c in enumerate(r)]
                       for i, r in enumerate(rows[1:])]
    return _put(stm, ALG, _csv_bytes(rows, "latin-1")), rec


def m_r_negative_premium_matched() -> Files:
    """An estorno line (negative premium/commission) for a receipt the broker DID collect, in addition to the
    positive line: receipt 11459661 is paid and then reversed in the same statement."""
    stm, rec = base()
    rows = _alg_rows(stm)
    src = next(r for r in rows if r[2] == "11459661")
    neg = [src[0], src[1], src[2], src[3], src[4], "-" + src[5], src[6], "-" + src[7]]
    rows.insert(len(rows) - 1, neg)
    return _put(stm, ALG, _csv_bytes(_set_alg_total(rows), "latin-1")), rec


def m_r_unicode_long_names() -> Files:
    """NFD-decomposed accents + 400-char names + emoji + non-breaking hyphen in policy numbers on the statement."""
    import unicodedata
    stm, rec = base()
    rows = _alg_rows(stm)
    out = [rows[0]]
    for r in rows[1:]:
        if r and r[0] != "TOTAL":
            r = list(r)
            r[3] = unicodedata.normalize("NFD", r[3]) + (" 🙂" if len(out) % 2 else "") + (" x" * 200 if len(out) == 3 else "")
            if not r[2]:  # noise line without receipt no. -> policy with U+2011
                r[1] = r[1][:2] + "\u2011" + r[1][2:]
        out.append(r)
    return _put(stm, ALG, _csv_bytes(out, "utf-8")), rec


def m_r_two_insurers_one_file() -> Files:
    """A combined CSV (Seguradora column) holding Algarve AND Tejo lines; the separate Tejo file is not uploaded."""
    import openpyxl as _ox
    stm, rec = base()
    rows = _alg_rows(stm)
    out = [["Seguradora", "Ramo", "Apólice", "Recibo", "Tomador", "Prémio Comercial", "Taxa", "Comissão"]]
    for r in rows[1:]:
        if r and r[0] != "TOTAL":
            out.append(["Algarve Garantia", r[0], r[1], r[2], r[3], r[5], r[6], r[7]])
    wb = _ox.load_workbook(io.BytesIO(_get(stm, TEJO)), data_only=True)
    ws = wb["Comissões"]
    hdr = [c.value for c in ws[1]]
    for row in ws.iter_rows(min_row=2, values_only=True):
        d = dict(zip(hdr, row))
        if not d.get("Recibo"):
            if d.get("Apólice") and str(d["Apólice"]).upper().startswith("TOTAL"):
                continue
            if not d.get("Apólice"):
                continue
        out.append(["Tejo Vida & Não Vida", d["Ramo"], d["Apólice"], d["Recibo"] or "", d["Tomador do Seguro"],
                    f"{d['Prémio Comercial']:.2f}".replace(".", ","), f"{d['Taxa Comissão'] * 100:.2f}".replace(".", ","),
                    f"{d['Comissão']:.2f}".replace(".", ",")])
    stm = [(n, b) for n, b in stm if n not in (ALG, TEJO)]
    return stm + [("extrato_comissoes_mediador_2026-10.csv", _csv_bytes(out, "utf-8-sig"))], rec


def m_r_zero_rate_line() -> Files:
    """One Algarve line paid at 0% (commission 0,00) for a collected receipt: must be flagged rate_mismatch,
    delta = full agreed commission."""
    stm, rec = base()
    rows = _alg_rows(stm)
    r = next(x for x in rows[1:] if x[2] == "11459661")
    r[6], r[7] = "0,00", "0,00"
    return _put(stm, ALG, _csv_bytes(_set_alg_total(rows), "latin-1")), rec


def m_r_total_row_disagrees() -> Files:
    """The statement's own TOTAL is 100 € higher than the sum of its lines."""
    stm, rec = base()
    rows = _alg_rows(stm)
    t = rows[-1]
    from decimal import Decimal as _D
    t[7] = f"{_D(t[7].replace(',', '.')) + 100:.2f}".replace(".", ",")
    return _put(stm, ALG, _csv_bytes(rows, "latin-1")), rec


def m_r_same_ids_across_insurers() -> Files:
    """A Tejo receipt (and its statement line) reuses an Algarve policy AND receipt number."""
    stm, (rn, rb) = base()
    rr = _csv_rows(rb, "utf-8-sig")
    alg = next(r for r in rr if r[0] == "Algarve Garantia" and r[2] == "11459661")
    tej_i = next(i for i, r in enumerate(rr) if r[0].startswith("Tejo") and r[2] == "2026107552")
    old_pol, old_rec = rr[tej_i][1], rr[tej_i][2]
    rr[tej_i][1], rr[tej_i][2] = alg[1], alg[2]

    def fn(wb):
        ws = wb["Comissões"]
        for row in ws.iter_rows(min_row=2):
            if row[2].value == old_rec:
                row[1].value, row[2].value = alg[1], alg[2]
    stm = _put(stm, TEJO, _xlsx_edit(_get(stm, TEJO), fn))
    return stm, (rn, _csv_bytes(rr, "utf-8-sig"))


def m_r_split_statement_two_files() -> Files:
    """Algarve sends its statement in two files (e.g. Não Vida part 1/2): disjoint receipts, no TOTAL rows."""
    stm, rec = base()
    rows = _alg_rows(stm)
    body = [r for r in rows[1:] if r and r[0] != "TOTAL"]
    a, b = body[: len(body) // 2], body[len(body) // 2:]
    stm = [(n, x) for n, x in stm if n != ALG]
    return stm + [("algarve_garantia_comissoes_202610_p1.csv", _csv_bytes([rows[0]] + a, "latin-1")),
                  ("algarve_garantia_comissoes_202610_p2.csv", _csv_bytes([rows[0]] + b, "latin-1"))], rec


def m_r_same_statement_other_format() -> Files:
    """Algarve uploaded as CSV and again as XLSX (same lines, different bytes)."""
    stm, rec = base()
    rows = _alg_rows(stm)
    wb = openpyxl.Workbook()
    ws = wb.active
    for r in rows:
        ws.append(r)
    out = io.BytesIO()
    wb.save(out)
    return stm + [("algarve_garantia_comissoes_202610.xlsx", out.getvalue())], rec


def m_r_receipts_iso_dates_no_period() -> Files:
    """Receipts export without the Período column and with ISO dates (2026-10-01)."""
    stm, (rn, rb) = base()
    rr = _csv_rows(rb, "utf-8-sig")
    out = []
    for i, r in enumerate(rr):
        r = r[:10]
        if i:
            d, m_, y = r[8].split("/")
            r[8] = f"{y}-{m_}-{d}"
        out.append(r)
    return stm, (rn, _csv_bytes(out, "utf-8-sig"))


def m_r_correction_statement() -> Files:
    """A small 'extrato retificativo' from Algarve (3 lines) re-paying 2 lines of the main statement + 1 new
    receipt line. It overlaps >=50% with the main statement's receipts."""
    stm, rec = base()
    rows = _alg_rows(stm)
    body = [r for r in rows[1:] if r and r[0] != "TOTAL" and r[2]]
    corr = [rows[0], body[0], body[1]]
    return stm + [("algarve_garantia_retificativo_202610.csv", _csv_bytes(corr, "latin-1"))], rec


# ======================= re-audit round 3 mutations (R3-*) =======================
def m_r3_two_month_export_twins() -> Files:
    """Receipts export covering Sept + Oct: every Oct receipt has a September twin (same policy/premium, new receipt
    no., period 2026-09) listed BEFORE it. Statement lines without receipt no. must still pair with the Oct receipt."""
    stm, (rn, rb) = base()
    rr = _csv_rows(rb, "utf-8-sig")
    out = [rr[0]]
    for r in rr[1:]:
        out.append([r[0], r[1], r[2] + "9", r[3], r[4], r[5], r[6], r[7], "30/09/2026", r[9], "2026-09"])
    out += rr[1:]
    return stm, (rn, _csv_bytes(out, "utf-8-sig"))


def m_r3_correction_acerto_line() -> Files:
    """Algarve sends a rectificativo with one 'acerto' line: -36,00 on receipt 58756995, correcting its own
    overpayment (GT-09, paid 184,20 vs due 148,20). Truth: that receipt is now settled (net delta 0, no claim)."""
    stm, rec = base()
    rows = _alg_rows(stm)
    src = next(r for r in rows if r[2] == "58756995")
    corr = [rows[0], [src[0], src[1], src[2], src[3], src[4], "0,00", "", "-36,00"]]
    return stm + [("algarve_garantia_retificativo_202610.csv", _csv_bytes(corr, "latin-1"))], rec


def m_r3_pay_and_reverse_uncollected() -> Files:
    """Insurer pays AND reverses, in the same statement, a receipt the broker never collected. Truth: net 0, nothing to
    claim and nothing to refund."""
    stm, rec = base()
    rows = _alg_rows(stm)
    rows.insert(1, ["Automóvel", "AG777001", "77700101", "Cliente Anulado", "10-10-2026", "200,00", "8,50", "17,00"])
    rows.insert(2, ["Automóvel", "AG777001", "77700101", "Cliente Anulado", "20-10-2026", "-200,00", "8,50", "-17,00"])
    return _put(stm, ALG, _csv_bytes(_set_alg_total(rows), "latin-1")), rec


def m_r3_negative_receipt_and_line() -> Files:
    """The broker's export has a refund receipt (-200,00) and the statement the matching -17,00 commission line.
    Truth: consistent, nothing to flag."""
    stm, (rn, rb) = base()
    rows = _alg_rows(stm)
    rows.insert(1, ["Automóvel", "AG888001", "88800101", "Cliente Reembolsado", "12-10-2026", "-200,00", "8,50", "-17,00"])
    rr = _csv_rows(rb, "utf-8-sig")
    rr.append(["Algarve Garantia", "AG888001", "88800101", "Cliente Reembolsado", "Automóvel", "Anual", "-200,00",
               "-223,00", "12/10/2026", "Cobrado", "2026-10"])
    return _put(stm, ALG, _csv_bytes(_set_alg_total(rows), "latin-1")), (rn, _csv_bytes(rr, "utf-8-sig"))


def m_r3_xlsx_formulas_no_cache() -> Files:
    """Tejo XLSX where 'Comissão' cells are formulas (=G2*H2) with no cached values (file written by a script,
    never opened in Excel). openpyxl data_only=True reads None. Truth: graceful refusal/warning, no false claims."""
    stm, rec = base()

    def fn(wb):
        ws = wb["Comissões"]
        hdr = [c.value for c in ws[1]]
        ci, pi, ri = hdr.index("Comissão") + 1, hdr.index("Prémio Comercial") + 1, hdr.index("Taxa Comissão") + 1
        from openpyxl.utils import get_column_letter as L
        for row in range(2, ws.max_row + 1):
            if isinstance(ws.cell(row, ci).value, (int, float)) and ws.cell(row, 3).value:
                ws.cell(row, ci).value = f"=ROUND({L(pi)}{row}*{L(ri)}{row},2)"
    return _put(stm, TEJO, _xlsx_edit(_get(stm, TEJO), fn)), rec


def m_r3_combined_file_abbrev_names() -> Files:
    """Combined CSV whose Seguradora column uses abbreviations ('ALG', 'TEJO')."""
    stm, rec = m_r_two_insurers_one_file()
    name, data = stm[-1]
    rows = list(csv.reader(io.StringIO(data.decode("utf-8-sig")), delimiter=";"))
    rows = [rows[0]] + [["ALG" if r[0].startswith("Algarve") else "TEJO", *r[1:]] for r in rows[1:]]
    return stm[:-1] + [(name, _csv_bytes(rows, "utf-8-sig"))], rec


# ======================= re-audit round 4 mutations (R4-*) =======================
def _alg_with(extra_rows, at_end=True):
    stm, rec = base()
    rows = _alg_rows(stm)
    for r in extra_rows:
        rows.insert(len(rows) - 1 if at_end else 1, r)
    return _put(stm, ALG, _csv_bytes(_set_alg_total(rows), "latin-1")), rec


def _alg_line(recno):
    stm, _ = base()
    return next(r for r in _alg_rows(stm) if r[2] == recno)


def m_r4_three_lines_pay_reverse_repay() -> Files:
    """Receipt 11459661 (paid 82,92 correctly): reversed and re-paid in the same statement. Truth: no change."""
    s = _alg_line("11459661")
    neg = [s[0], s[1], s[2], s[3], s[4], "-" + s[5], s[6], "-" + s[7]]
    return _alg_with([neg, list(s)])


def m_r4_net_crosses_zero() -> Files:
    """Receipt 11459661 (due 82,92, paid 82,92) gets an estorno of -100,00: net -17,08 on a collected receipt.
    Truth: unjustified reversal, owed +100,00 (due 82,92 - paid -17,08)."""
    s = _alg_line("11459661")
    return _alg_with([[s[0], s[1], s[2], s[3], s[4], "0,00", "", "-100,00"]])


def m_r4_acerto_leaves_2_cents() -> Files:
    """GT-09 (paid 184,20, due 148,20) corrected by -35,98: residual overpayment 0,02 = tolerance. Truth: no flag."""
    s = _alg_line("58756995")
    return _alg_with([[s[0], s[1], s[2], s[3], s[4], "0,00", "", "-35,98"]])


def m_r4_acerto_leaves_3_cents() -> Files:
    """GT-09 corrected by -35,97: residual overpayment 0,03 > tolerance. Truth: one flag of -0,03 (in insurer's favour)."""
    s = _alg_line("58756995")
    return _alg_with([[s[0], s[1], s[2], s[3], s[4], "0,00", "", "-35,97"]])


def m_r4_reverse_without_receipt_no() -> Files:
    """Collected receipt 11459661 (policy AG724205) paid +82,92 and reversed -82,92 on a line WITHOUT receipt no.
    Truth: unjustified clawback on a collected receipt, owed +82,92."""
    s = _alg_line("11459661")
    return _alg_with([[s[0], s[1], "", s[3], s[4], "-" + s[5], s[6], "-" + s[7]]])


def m_r4_reverse_receipt_leading_zero() -> Files:
    """Same as r_negative_premium_matched but the estorno line writes the receipt as '011459661'.
    Truth: as r_negative_premium_matched (+82,92 owed)."""
    s = _alg_line("11459661")
    return _alg_with([[s[0], s[1], "0" + s[2], s[3], s[4], "-" + s[5], s[6], "-" + s[7]]])


def m_r4_twins_premium_mismatch_no_recno() -> Files:
    """Two-month export (Sep twins) + the N-03 noise line (no receipt no.) with a premium 5% off.
    Truth: exactly what the single-month export gives for the same statement."""
    stm, rec = base()
    rows = _alg_rows(stm)
    for r in rows[1:]:
        if r and r[0] != "TOTAL" and not r[2]:
            from decimal import Decimal as _D
            p = _D(r[5].replace(",", "."))
            r[5] = f"{(p * _D('1.05')).quantize(_D('0.01'))}".replace(".", ",")
    stm = _put(stm, ALG, _csv_bytes(rows, "latin-1"))
    _, twins = m_r3_two_month_export_twins()
    return stm, twins


def m_r4_twins_premium_mismatch_single_month() -> Files:
    """Control for r4_twins_premium_mismatch_no_recno (same statement, normal one-month export)."""
    stm, _ = m_r4_twins_premium_mismatch_no_recno()
    return stm, base()[1]


MUTATIONS: dict[str, Callable[[], Files]] = {k[2:]: v for k, v in globals().items() if k.startswith("m_")}

# Mutations that SHOULD change the headline: (owed, overpaid, n discrepancies) per the ground truth of the mutation.
# Added by builder-agent (fix round 2) so the classifier doesn't call a correct new flag "WRONG"; each value is
# also asserted in tests/audit/test_reaudit.py.
EXPECTED: dict[str, tuple[Decimal, Decimal, int]] = {
    "r_zero_rate_line": (Decimal("1359.80"), Decimal("187.92"), 16),           # +82.92 rate_mismatch (paid at 0%)
    "r_negative_premium_matched": (Decimal("1359.80"), Decimal("187.92"), 16),  # +82.92 unjustified clawback
    # round 4 (truths from each mutation's docstring; builder-agent added the table rows, values asserted in
    # tests/audit/test_reaudit_r4.py)
    "r4_net_crosses_zero": (Decimal("1376.88"), Decimal("187.92"), 16),          # owed +100.00
    "r4_acerto_leaves_2_cents": (Decimal("1276.88"), Decimal("151.92"), 14),     # GT-09 settled, no flag
    "r4_acerto_leaves_3_cents": (Decimal("1276.88"), Decimal("151.95"), 15),     # GT-09 -> -0.03
    "r4_reverse_without_receipt_no": (Decimal("1359.80"), Decimal("187.92"), 16),    # +82.92
    "r4_reverse_receipt_leading_zero": (Decimal("1359.80"), Decimal("187.92"), 16),  # +82.92
    "r4_twins_premium_mismatch_single_month": (Decimal("1276.88"), Decimal("187.92"), 15),  # control; BE-17: zero-delta premium note, no flag
}


# ------------------------------------------------------------------ runner
@dataclass
class Outcome:
    name: str
    kind: str  # same | warning | crash | input_err | WRONG
    detail: str
    owed: Decimal | None = None
    overpaid: Decimal | None = None
    n: int | None = None


_BASE = None


def baseline():
    global _BASE
    if _BASE is None:
        s, r = base()
        _BASE = reconcile(s, r, allow_llm=False)
    return _BASE


def run(name: str, warn_words: tuple[str, ...] = ()) -> Outcome:
    b = baseline()
    try:
        stm, rec = MUTATIONS[name]()
        res = reconcile(stm, rec, allow_llm=False)
    except InputError as e:
        return Outcome(name, "input_err", str(e))
    except Exception as e:  # noqa: BLE001
        return Outcome(name, "crash", f"{type(e).__name__}: {e}")
    same = (res.totals.owed_to_broker == b.totals.owed_to_broker
            and res.totals.overpaid_by_insurer == b.totals.overpaid_by_insurer
            and len(res.discrepancies) == len(b.discrepancies))
    new_w = [w for w in res.warnings if w not in b.warnings]
    detail = f"owed {res.totals.owed_to_broker} over {res.totals.overpaid_by_insurer} n={len(res.discrepancies)}; " \
             f"new warnings: {new_w[:3]}"
    exp = EXPECTED.get(name)
    if exp and (res.totals.owed_to_broker, res.totals.overpaid_by_insurer, len(res.discrepancies)) == exp:
        kind = "correct"
    elif same:
        kind = "same"
    elif new_w and (not warn_words or any(any(w in x.lower() for w in warn_words) for x in new_w)):
        kind = "warning"
    else:
        kind = "WRONG"
    return Outcome(name, kind, detail, res.totals.owed_to_broker, res.totals.overpaid_by_insurer, len(res.discrepancies))


if __name__ == "__main__":
    import sys
    import time
    names = sys.argv[1:] or list(MUTATIONS)
    for n in names:
        t = time.perf_counter()
        o = run(n)
        print(f"{n:<32}{o.kind:<10}{time.perf_counter() - t:6.1f}s  {o.detail[:400]}")
