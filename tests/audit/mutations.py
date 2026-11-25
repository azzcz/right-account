"""Mutation harness (backend-auditor). Each mutation perturbs the synthetic demo inputs in memory (never touches
data/) and returns (statements, receipts_file). `run()` classifies the outcome against the unmutated baseline:

  same      -> identical headline (owed / overpaid / discrepancy count)
  warning   -> headline differs but a warning naming the problem is shown
  crash     -> an exception escaped core.pipeline.reconcile (other than InputError)
  input_err -> InputError (clean, user-facing refusal)
  WRONG     -> headline differs and no relevant warning (worst: silent wrong answer)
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


MUTATIONS: dict[str, Callable[[], Files]] = {k[2:]: v for k, v in globals().items() if k.startswith("m_")}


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
    if same:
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
