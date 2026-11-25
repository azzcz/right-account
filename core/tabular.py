"""Generic tabular reading: CSV (any delimiter / encoding) and XLSX -> raw rows, header detection,
and PT/EN header-to-field mapping. Used by the generic statement extractor and the receipts loader."""
from __future__ import annotations

import csv
import io
import re
from typing import Iterable, Optional

from .normalize import norm_text

# field -> list of header patterns (normalised: lowercase, no accents). Order matters inside
# HEADER_RULES: more specific fields are tested first.
HEADER_RULES: list[tuple[str, list[str]]] = [
    ("commission_rate", [r"^taxa", r"%\s*com", r"com.*%", r"taxa.*com", r"^rate", r"commission rate", r"^%$", r"perc"]),
    ("commission_amount", [r"^comiss", r"valor.*comiss", r"comiss.*valor", r"^commission", r"^remunera", r"^com\.?$", r"^v\.?\s*comiss"]),
    ("receipt_number", [r"recibo", r"receipt", r"^n\.?\s*rec", r"^rec\.?$", r"aviso"]),
    ("policy_number", [r"apolice", r"^policy", r"contrato", r"^n\.?\s*ap", r"^ap\.?$"]),
    ("insurer", [r"seguradora", r"companhia", r"^insurer", r"^cia\.?$", r"^segurador"]),
    ("client_name", [r"tomador", r"cliente", r"segurado", r"^nome", r"client", r"^name"]),
    ("line_of_business", [r"^ramo", r"produto", r"modalidade", r"line of business", r"^lob$", r"^linha"]),
    ("premium", [r"premio", r"premium", r"^valor$", r"montante", r"^valor recibo", r"^valor cobrado"]),
    ("collected_date", [r"data.*cobr", r"data.*receb", r"data.*pag", r"^data", r"^dt\b", r"collected", r"^date"]),
    ("period", [r"periodo", r"^mes", r"period", r"referencia"]),
]


def decode_bytes(data: bytes) -> str:
    """UTF-8 (with/without BOM) else cp1252/Latin-1."""
    for enc in ("utf-8-sig",):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            pass
    try:
        return data.decode("cp1252")
    except UnicodeDecodeError:
        return data.decode("latin-1")


def sniff_delimiter(text: str) -> str:
    sample = "\n".join(text.splitlines()[:30])
    counts = {d: sample.count(d) for d in (";", ",", "\t", "|")}
    best = max(counts, key=counts.get)
    # PT CSVs with decimal commas are almost always ';'
    if counts[";"] and counts[";"] >= len(sample.splitlines()) // 2:
        return ";"
    return best if counts[best] else ","


def read_csv_rows(data: bytes) -> list[list]:
    text = decode_bytes(data)
    delim = sniff_delimiter(text)
    return [row for row in csv.reader(io.StringIO(text), delimiter=delim)]


def read_xlsx_sheets(data: bytes) -> list[tuple[str, list[list]]]:
    import openpyxl

    wb = openpyxl.load_workbook(io.BytesIO(data), data_only=True, read_only=False)
    sheets = []
    for ws in wb.worksheets:
        rows = [list(r) for r in ws.iter_rows(values_only=True)]
        sheets.append((ws.title, rows))
    return sheets


def classify_header(cell) -> Optional[str]:
    if cell is None:
        return None
    t = norm_text(str(cell)).replace("º", "").replace("°", "")
    t = re.sub(r"\s+", " ", t).strip()
    if not t:
        return None
    for field, pats in HEADER_RULES:
        for p in pats:
            if re.search(p, t):
                return field
    return None


def premium_rank(cell) -> int:
    """Rank premium-like headers by meaning, never by position. Commission base is the commercial premium:
    3 = comercial/simples/líquido/base, 2 = plain 'prémio', 1 = valor/montante, -1 = total/bruto (never used)."""
    t = norm_text(str(cell or ""))
    if re.search(r"\btota|\bbrut|\bc/\s*imp|impostos|encargos", t):
        return -1
    if re.search(r"comercial|simples|liquid|comission|\bbase\b|\bnet", t):
        return 3
    if re.search(r"premio|premium", t):
        return 2
    return 1


def map_header(row: Iterable, notes: Optional[list[str]] = None) -> dict[str, int]:
    """field -> column index. First column wins for each field, except the premium, which is chosen by meaning
    (Prémio Comercial over Prémio Total regardless of order). Ambiguities are reported in `notes`."""
    row = list(row)
    mapping: dict[str, int] = {}
    premiums: list[tuple[int, int]] = []  # (rank, index)
    for i, cell in enumerate(row):
        f = classify_header(cell)
        if f == "premium":
            premiums.append((premium_rank(cell), i))
            continue
        if f and f not in mapping:
            mapping[f] = i
    usable = [(r, i) for r, i in premiums if r >= 0]
    if usable:
        best_rank = max(r for r, _ in usable)
        best = [i for r, i in usable if r == best_rank]
        mapping["premium"] = best[0]
        if notes is not None and (len(best) > 1 or (best_rank < 3 and any(r < 0 for r, _ in premiums))):
            others = ", ".join(f"'{row[i]}'" for _, i in premiums if i != best[0])
            notes.append(f"Coluna de prémio usada: '{row[best[0]]}' (ignoradas: {others}). Confirme que é o prémio comercial.")
    elif premiums and notes is not None:
        notes.append(f"Só existe '{row[premiums[0][1]]}' (inclui impostos): não serve de base à comissão.")
    return mapping


def find_header(rows: list[list], required: set[str], max_scan: int = 40) -> tuple[int, dict[str, int]]:
    """Return (row_index, mapping) of the first row that maps all required fields; -1 if none.

    Handles offset headers (titles / merged cells above the table)."""
    best = (-1, {})
    for i, row in enumerate(rows[:max_scan]):
        m = map_header(row)
        if required <= set(m):
            return i, m
        if len(m) > len(best[1]):
            best = (i, m) if len(m) >= 3 else best
    return -1, best[1]


TOTAL_RE = re.compile(r"^\s*(sub-?\s*)?tota(l|is)\b|^\s*total geral|^\s*soma\b|^\s*grand total", re.I)


def is_total_row(row: list) -> bool:
    for cell in row:
        if cell is None or str(cell).strip() == "":
            continue
        if TOTAL_RE.search(norm_text(str(cell))):
            return True
    return False


def is_blank_row(row: list) -> bool:
    return all(c is None or str(c).strip() == "" for c in row)
