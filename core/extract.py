"""Statement file -> list[CommissionLine].

Strategy chain (first that yields lines wins):
  1. Known-layout parsers (one per insurer layout documented in data/FORMATS.md), recognised by content signature.
  2. Generic header-mapping heuristic for unknown tabular files (CSV/XLSX/PDF tables) with PT column names.
  3. Optional LLM extractor (only if env ANTHROPIC_API_KEY is set). Sends file text to the Anthropic API.

Every line carries `confidence` and `source_ref` (file + page/row).
"""
from __future__ import annotations

import io
import json
import logging
import os
import re
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path
from typing import Callable, Optional

from .models import CommissionLine, money
from .normalize import clean_id, norm_insurer, norm_lob, norm_text, parse_decimal, strip_accents
from .tabular import (classify_header, find_header, is_blank_row, is_total_row, map_header, read_csv_rows,
                      read_xlsx_sheets)

log = logging.getLogger("contacerta.extract")

LLM_MODEL = "claude-sonnet-5-5"
REQUIRED_FIELDS = {"policy_number", "premium", "commission_amount"}


class ExtractionError(ValueError):
    pass


@dataclass
class Table:
    """Raw rows from one sheet/page with a location label per row."""
    rows: list[list]
    refs: list[str]  # e.g. "linha 7", "pág. 2 linha 5"


@dataclass
class ExtractResult:
    filename: str
    insurer: str
    period: str
    lines: list[CommissionLine]
    method: str  # "layout:<name>" | "generic" | "llm"
    warnings: list[str] = field(default_factory=list)


# ---------------------------------------------------------------- file readers
def file_kind(filename: str, data: bytes) -> str:
    n = filename.lower()
    if data[:5] == b"%PDF-" or n.endswith(".pdf"):
        return "pdf"
    if data[:2] == b"PK" or n.endswith((".xlsx", ".xlsm")):
        return "xlsx"
    return "csv"


def pdf_text(data: bytes) -> str:
    import pdfplumber

    with pdfplumber.open(io.BytesIO(data)) as pdf:
        return "\n".join((p.extract_text() or "") for p in pdf.pages)


PDF_TABLE_SETTINGS: list[Optional[dict]] = [
    None,  # default: ruled grid
    {"auto_header": True},  # borderless: column lines from header words found by PT header mapping
    {"vertical_strategy": "text", "horizontal_strategy": "lines"},
    {"vertical_strategy": "text", "horizontal_strategy": "text"},
]


def header_column_lines(page, labels: list[str]) -> Optional[list[float]]:
    """Vertical column boundaries derived from the x-position of header words (tables with no vertical rules).
    Finds the text line containing all `labels` in order; returns x0-3 of each label plus the table's right edge."""
    words = page.extract_words(keep_blank_chars=False)
    lines: dict[int, list[dict]] = {}
    for w in words:
        lines.setdefault(round(w["top"]), []).append(w)
    want = [[_hkey(t) for t in lab.split()] for lab in labels]
    for top in sorted(lines):
        lw = sorted([w for t2, ws in lines.items() if abs(t2 - top) <= 2 for w in ws], key=lambda w: w["x0"])
        toks = [_hkey(w["text"]) for w in lw]
        xs, i = [], 0
        for lab in want:
            while i < len(toks) and toks[i:i + len(lab)] != lab:
                i += 1
            if i >= len(toks):
                break
            xs.append(lw[i]["x0"] - 3)
            i += len(lab)
        if len(xs) == len(labels):
            edges = [e["x1"] for e in page.horizontal_edges if e["top"] > top - 10]
            right = max(edges) if edges else max(w["x1"] for w in words) + 3
            return xs + [right]
    return None


def guess_header_labels(page, required: set[str]) -> Optional[list[str]]:
    """Find a text line whose words, grouped by large horizontal gaps, map to the required fields."""
    words = page.extract_words()
    lines: dict[int, list[dict]] = {}
    for w in words:
        lines.setdefault(round(w["top"]), []).append(w)
    for top in sorted(lines):
        lw = sorted(lines[top], key=lambda w: w["x0"])
        if len(lw) < 3:
            continue
        gaps = [b["x0"] - a["x1"] for a, b in zip(lw, lw[1:])]
        small = min(gaps) if gaps else 0
        thr = max(6.0, small * 2.5)
        groups, cur = [], [lw[0]["text"]]
        for g, w in zip(gaps, lw[1:]):
            if g > thr:
                groups.append(" ".join(cur))
                cur = [w["text"]]
            else:
                cur.append(w["text"])
        groups.append(" ".join(cur))
        if required <= set(map_header(groups)):
            return groups
    return None


def pdf_tables(data: bytes, settings: Optional[dict]) -> list[Table]:
    """One Table per page (all tables on the page concatenated).

    settings may be {"header_labels": [...]} to derive explicit vertical lines from header words."""
    import pdfplumber

    out: list[Table] = []
    with pdfplumber.open(io.BytesIO(data)) as pdf:
        for pno, page in enumerate(pdf.pages, 1):
            if settings and ("header_labels" in settings or "auto_header" in settings):
                labels = settings.get("header_labels") or guess_header_labels(page, REQUIRED_FIELDS)
                xs = header_column_lines(page, labels) if labels else None
                if xs is None:
                    out.append(Table([], []))
                    continue
                tables = page.extract_tables({"vertical_strategy": "explicit", "explicit_vertical_lines": xs,
                                              "horizontal_strategy": "lines"})
            else:
                tables = page.extract_tables(settings) if settings else page.extract_tables()
            rows, refs = [], []
            for t in tables:
                for r in t:
                    rows.append([(c.replace("\n", " ").strip() if isinstance(c, str) else c) for c in r])
                    refs.append(f"pág. {pno} linha {len(rows)}")
            out.append(Table(rows, refs))
    return out


def tabular_tables(kind: str, data: bytes) -> list[tuple[str, Table]]:
    if kind == "xlsx":
        return [(name, Table(rows, [f"folha '{name}' linha {i}" for i in range(1, len(rows) + 1)]))
                for name, rows in read_xlsx_sheets(data)]
    rows = read_csv_rows(data)
    return [("csv", Table(rows, [f"linha {i}" for i in range(1, len(rows) + 1)]))]


def raw_text(kind: str, data: bytes) -> str:
    if kind == "pdf":
        return pdf_text(data)
    parts = []
    for _n, t in tabular_tables(kind, data):
        for r in t.rows[:200]:
            parts.append(" ".join("" if c is None else str(c) for c in r))
    return "\n".join(parts)


# ---------------------------------------------------------------- helpers
PERIOD_RES = [
    re.compile(r"(?<!\d)(20\d{2})-(0[1-9]|1[0-2])(?!\d)"),
    re.compile(r"(?<!\d)(20\d{2})(0[1-9]|1[0-2])(?!\d)"),
    re.compile(r"(?<!\d)01/(0[1-9]|1[0-2])/(20\d{2})(?!\d)"),
]


def detect_period(text: str, filename: str) -> str:
    for src in (text[:3000], filename):
        for i, rx in enumerate(PERIOD_RES):
            m = rx.search(src)
            if m:
                if i == 2:
                    return f"{m.group(2)}-{m.group(1)}"
                return f"{m.group(1)}-{m.group(2)}"
    return ""


def detect_insurer(text: str, filename: str, known: list[str]) -> Optional[str]:
    hay = norm_insurer(text[:4000]) + " " + norm_insurer(filename.replace("_", " "))
    best = None
    for name in known:
        k = norm_insurer(name)
        if k and k in hay:
            if best is None or len(k) > len(norm_insurer(best)):
                best = name
    if best:
        return best
    # first-word fallback (e.g. "NORTE MÚTUA - Mútua de Seguros")
    for name in known:
        first = norm_insurer(name).split(" ")[0]
        if len(first) >= 4 and re.search(rf"\b{re.escape(first)}\b", hay):
            return name
    return None


def resolve_rate(raw, premium: Decimal, amount: Decimal, unit: str = "auto") -> Optional[Decimal]:
    """Rate as fraction. unit: 'points' (10 = 10%), 'fraction' (0.1), or 'auto' (pick the reading that best
    explains premium x rate = amount; '%' in the text forces points)."""
    if raw is None or (isinstance(raw, str) and not raw.strip()):
        return None
    v = parse_decimal(raw)
    if v is None:
        return None
    if unit == "points" or (isinstance(raw, str) and "%" in raw):
        r = v / 100
    elif unit == "fraction":
        r = v
    else:
        if v > 1:
            r = v / 100
        elif premium:
            as_frac, as_pts = v, v / 100
            r = as_frac if abs(premium * as_frac - amount) <= abs(premium * as_pts - amount) else as_pts
        else:
            r = v
    return r.normalize() if r != 0 else Decimal("0")


def _cell(row: list, idx: Optional[int]):
    if idx is None or idx >= len(row):
        return None
    return row[idx]


def rows_to_lines(table_rows: list[tuple[list, str]], mapping: dict[str, int], *, insurer: str, period: str,
                  filename: str, rate_unit: str, confidence: float, fixed_lob: Optional[str] = None,
                  header_row: Optional[list] = None, warnings: Optional[list[str]] = None) -> list[CommissionLine]:
    """Convert data rows (after the header) into CommissionLines. Handles section-heading rows (ramo),
    repeated headers, totals/subtotals, blank and note rows."""
    out: list[CommissionLine] = []
    section_lob: Optional[str] = None
    hdr_norm = [norm_text(str(c)) for c in header_row] if header_row else None
    for row, ref in table_rows:
        if row is None or is_blank_row(row):
            continue
        if hdr_norm and [norm_text(str(c)) for c in row[: len(hdr_norm)]] == hdr_norm[: len(row)]:
            continue  # header repeated on a new page
        if is_total_row(row):
            continue
        non_empty = [c for c in row if c is not None and str(c).strip() != ""]
        pol = clean_id(_cell(row, mapping.get("policy_number")))
        prem = parse_decimal(_cell(row, mapping.get("premium")))
        amt = parse_decimal(_cell(row, mapping.get("commission_amount")))
        if prem is None and amt is None and len(non_empty) <= 3:
            # section heading (e.g. "MULTIRRISCOS HABITAÇÃO", possibly split across cells) or a note row
            parts = [str(c).strip() for c in non_empty]
            for cand in (" ".join(parts), "".join(parts)):
                lob = norm_lob(cand)
                if lob != "other" and len(cand) <= 40:
                    section_lob = lob
                    break
            continue
        if pol is None or prem is None or amt is None:
            if warnings is not None and (prem is not None or amt is not None) and len(non_empty) >= 3:
                warnings.append(f"{filename}: {ref} ignorada (colunas em falta)")
            continue
        lob_raw = _cell(row, mapping.get("line_of_business"))
        lob = fixed_lob or (norm_lob(lob_raw) if lob_raw not in (None, "") else (section_lob or "other"))
        prem, amt = money(prem), money(amt)
        rate = resolve_rate(_cell(row, mapping.get("commission_rate")), prem, amt, rate_unit)
        line_period = period
        p_raw = _cell(row, mapping.get("period"))
        if isinstance(p_raw, str) and re.fullmatch(r"20\d{2}-\d{2}", p_raw.strip()):
            line_period = p_raw.strip()
        out.append(
            CommissionLine(
                insurer=insurer,
                statement_period=line_period,
                policy_number=pol,
                client_name=str(_cell(row, mapping.get("client_name")) or "").strip(),
                line_of_business=lob,  # type: ignore[arg-type]
                receipt_number=clean_id(_cell(row, mapping.get("receipt_number"))),
                premium=prem,
                commission_rate=rate,
                commission_amount=amt,
                confidence=confidence,
                source_ref=f"{filename} {ref}",
            )
        )
    return out


# ---------------------------------------------------------------- 1. known layouts
@dataclass
class Layout:
    name: str
    insurer: str
    kind: str  # pdf | xlsx | csv
    signature: list[str]  # normalised substrings that must all appear in the file text
    columns: dict[str, str]  # verbatim header -> field
    rate_unit: str
    pdf_settings: Optional[dict] = None
    sheet: Optional[str] = None


LAYOUTS: list[Layout] = [
    Layout(
        name="atlantica_pdf_grid", insurer="Atlântica Seguros", kind="pdf",
        signature=["atlantica seguros", "extrato de comissoes"],
        columns={"Apólice": "policy_number", "Recibo": "receipt_number", "Tomador": "client_name",
                 "Ramo": "line_of_business", "Prémio (€)": "premium", "Taxa (%)": "commission_rate",
                 "Comissão (€)": "commission_amount"},
        rate_unit="points", pdf_settings=None,
    ),
    Layout(
        name="lusitania_pdf_sections", insurer="Lusitânia Proteção", kind="pdf",
        signature=["lusitania protecao", "extrato de comissoes de mediacao"],
        columns={"Data Cobr.": "collected_date", "N.º Recibo": "receipt_number", "N.º Apólice": "policy_number",
                 "Tomador do Seguro": "client_name", "Prémio Comercial": "premium", "% Com.": "commission_rate",
                 "Comissão": "commission_amount"},
        rate_unit="points",
        pdf_settings={"header_labels": ["Data Cobr.", "N.º Recibo", "N.º Apólice", "Tomador do Seguro", "Fracc.",
                                        "Prémio Comercial", "% Com.", "Comissão"]},
    ),
    Layout(
        name="tejo_xlsx", insurer="Tejo Vida & Não Vida", kind="xlsx",
        signature=["taxa comissao", "premio comercial"],
        columns={"Período": "period", "Apólice": "policy_number", "Recibo": "receipt_number",
                 "Tomador do Seguro": "client_name", "Ramo": "line_of_business", "Prémio Comercial": "premium",
                 "Taxa Comissão": "commission_rate", "Comissão": "commission_amount"},
        rate_unit="fraction", sheet="Comissões",
    ),
    Layout(
        name="norte_mutua_xlsx_offset", insurer="Norte Mútua", kind="xlsx",
        signature=["norte mutua", "premio simples"],
        columns={"Nº Apólice": "policy_number", "Nº Recibo": "receipt_number", "Segurado": "client_name",
                 "Ramo": "line_of_business", "Prémio Simples": "premium", "Comissão (%)": "commission_rate",
                 "Valor Comissão": "commission_amount"},
        rate_unit="points", sheet="Extrato Mediador",
    ),
    Layout(
        name="algarve_csv_latin1", insurer="Algarve Garantia", kind="csv",
        signature=["apolice", "taxa com", "comissao", "dt cobranca"],
        columns={"Ramo": "line_of_business", "Apolice": "policy_number", "Recibo": "receipt_number",
                 "Cliente": "client_name", "Premio": "premium", "Taxa Com": "commission_rate",
                 "Comissao": "commission_amount"},
        rate_unit="points",
    ),
]


def _hkey(s) -> str:
    return re.sub(r"\s+", " ", norm_text("" if s is None else str(s)))


def _exact_mapping(row: list, columns: dict[str, str]) -> Optional[dict[str, int]]:
    want = {_hkey(k): v for k, v in columns.items()}
    got: dict[str, int] = {}
    for i, c in enumerate(row):
        k = _hkey(c)
        if k in want and want[k] not in got:
            got[want[k]] = i
    return got if set(got.values()) and set(columns.values()) <= set(got) else None


def parse_with_layout(layout: Layout, data: bytes, filename: str, kind: str, period: str,
                      warnings: list[str]) -> list[CommissionLine]:
    if kind == "pdf":
        tables = pdf_tables(data, layout.pdf_settings)
        named = [(f"p{i}", t) for i, t in enumerate(tables, 1)]
    else:
        named = tabular_tables(kind, data)
        if layout.sheet:
            named = [(n, t) for n, t in named if _hkey(n) == _hkey(layout.sheet)] or named[:1]
    mapping, header = None, None
    rows: list[tuple[list, str]] = []
    for _n, t in named:
        for r, ref in zip(t.rows, t.refs):
            if mapping is None:
                m = _exact_mapping(r, layout.columns)
                if m:
                    mapping, header = m, r
                continue
            rows.append((r, ref))
    if mapping is None:
        raise ExtractionError(f"layout {layout.name}: header not found")
    return rows_to_lines(rows, mapping, insurer=layout.insurer, period=period, filename=filename,
                         rate_unit=layout.rate_unit, confidence=0.99, header_row=header, warnings=warnings)


# ---------------------------------------------------------------- 2. generic heuristic
def parse_generic(data: bytes, filename: str, kind: str, insurer: str, period: str,
                  warnings: list[str]) -> list[CommissionLine]:
    candidates: list[list[tuple[str, Table]]] = []
    if kind == "pdf":
        for st in PDF_TABLE_SETTINGS:
            try:
                candidates.append([(f"p{i}", t) for i, t in enumerate(pdf_tables(data, st), 1)])
            except Exception as e:  # pragma: no cover - pdfplumber edge cases
                log.warning("pdf table strategy %s failed: %s", st, e)
    else:
        for name, t in tabular_tables(kind, data):
            candidates.append([(name, t)])
    best: list[CommissionLine] = []
    for named in candidates:
        mapping, header = None, None
        rows: list[tuple[list, str]] = []
        for _n, t in named:
            start = 0
            if mapping is None:
                i, m = find_header(t.rows, REQUIRED_FIELDS)
                if i < 0:
                    continue
                mapping, header, start = m, t.rows[i], i + 1
            rows.extend(zip(t.rows[start:], t.refs[start:]))
        if mapping is None:
            continue
        lines = rows_to_lines(rows, mapping, insurer=insurer, period=period, filename=filename, rate_unit="auto",
                              confidence=0.85, header_row=header, warnings=[])
        if len(lines) > len(best):
            best = lines
    return best


# ---------------------------------------------------------------- 3. optional LLM
LLM_PROMPT = """Extract every commission line from this Portuguese insurance commission statement.
Return ONLY a JSON array, no prose. Each element:
{"policy_number": str, "receipt_number": str|null, "client_name": str, "line_of_business": one of
["auto","home","health","life","workers_comp","liability","other"], "premium": "1234.56", "commission_rate": "0.1000"|null,
"commission_amount": "123.46", "row": str}
Numbers as strings with '.' decimal separator. Rates as fractions. Skip totals/subtotals rows.
STATEMENT:
"""


def llm_enabled() -> bool:
    return bool(os.environ.get("ANTHROPIC_API_KEY"))


def parse_llm(text: str, filename: str, insurer: str, period: str,
              post: Optional[Callable[..., dict]] = None) -> list[CommissionLine]:
    """Calls the Anthropic Messages API. `post` is injectable for tests."""
    key = os.environ.get("ANTHROPIC_API_KEY")
    if not key and post is None:
        raise ExtractionError("LLM extractor disabled (no ANTHROPIC_API_KEY)")
    body = {"model": LLM_MODEL, "max_tokens": 8000, "temperature": 0,
            "messages": [{"role": "user", "content": LLM_PROMPT + text[:150_000]}]}
    if post is None:
        import httpx

        r = httpx.post("https://api.anthropic.com/v1/messages", json=body, timeout=90,
                       headers={"x-api-key": key, "anthropic-version": "2023-06-01"})
        r.raise_for_status()
        resp = r.json()
    else:
        resp = post(body)
    txt = "".join(b.get("text", "") for b in resp.get("content", []) if b.get("type") == "text")
    m = re.search(r"\[.*\]", txt, re.S)
    if not m:
        raise ExtractionError("LLM returned no JSON array")
    items = json.loads(m.group(0))
    out = []
    for i, it in enumerate(items, 1):
        prem, amt = parse_decimal(it.get("premium")), parse_decimal(it.get("commission_amount"))
        if prem is None or amt is None or not it.get("policy_number"):
            continue
        rate = parse_decimal(it.get("commission_rate")) if it.get("commission_rate") not in (None, "") else None
        lob = it.get("line_of_business") or "other"
        out.append(CommissionLine(
            insurer=insurer, statement_period=period, policy_number=str(it["policy_number"]).strip(),
            client_name=str(it.get("client_name") or ""), line_of_business=lob if lob in
            ("auto", "home", "health", "life", "workers_comp", "liability", "other") else "other",
            receipt_number=clean_id(it.get("receipt_number")), premium=money(prem), commission_rate=rate,
            commission_amount=money(amt), confidence=0.7, source_ref=f"{filename} LLM item {it.get('row') or i}"))
    return out


# ---------------------------------------------------------------- entry point
def extract_statement(data: bytes, filename: str, known_insurers: Optional[list[str]] = None,
                      default_period: str = "", allow_llm: bool = True) -> ExtractResult:
    name = Path(filename).name
    kind = file_kind(name, data)
    known = list(known_insurers or []) + [l.insurer for l in LAYOUTS]
    try:
        text = raw_text(kind, data)
    except Exception as e:
        raise ExtractionError(f"{name}: ficheiro ilegível ou corrompido ({type(e).__name__})") from e
    period = detect_period(text, name) or default_period
    ntext = norm_text(strip_accents(text))
    warnings: list[str] = []

    # 1. known layouts
    for layout in LAYOUTS:
        if layout.kind != kind or not all(s in ntext for s in layout.signature):
            continue
        try:
            lines = parse_with_layout(layout, data, name, kind, period, warnings)
        except ExtractionError as e:
            log.info("%s: %s", name, e)
            continue
        if lines:
            ins = detect_insurer(text, name, known) or layout.insurer
            if ins != layout.insurer:
                lines = [l.model_copy(update={"insurer": ins}) for l in lines]
            log.info("%s: layout %s -> %d lines (%s)", name, layout.name, len(lines), ins)
            return ExtractResult(name, ins, period, lines, f"layout:{layout.name}", warnings)

    insurer = detect_insurer(text, name, known)
    if insurer is None:
        insurer = Path(name).stem.split("_")[0].title()
        warnings.append(f"{name}: seguradora não identificada no ficheiro; assumido '{insurer}'")

    # 2. generic heuristic
    try:
        lines = parse_generic(data, name, kind, insurer, period, warnings)
    except Exception as e:
        log.exception("generic parser failed on %s", name)
        lines = []
        warnings.append(f"{name}: leitura genérica falhou ({type(e).__name__})")
    if lines:
        log.info("%s: generic -> %d lines", name, len(lines))
        warnings.append(f"{name}: formato desconhecido lido por mapeamento automático de colunas — confirme os valores.")
        return ExtractResult(name, insurer, period, lines, "generic", warnings)

    # 3. LLM (opt-in)
    if allow_llm and llm_enabled():
        try:
            lines = parse_llm(text, name, insurer, period)
            if lines:
                warnings.append(f"{name}: extraído com IA (dados enviados à API Anthropic) — confirme os valores.")
                return ExtractResult(name, insurer, period, lines, "llm", warnings)
        except Exception as e:
            log.exception("LLM extractor failed on %s", name)
            warnings.append(f"{name}: extração com IA falhou ({type(e).__name__})")

    raise ExtractionError(f"{name}: não foi possível encontrar uma tabela de comissões neste ficheiro")


def extract_file(path: str | Path, known_insurers: Optional[list[str]] = None, default_period: str = "") -> ExtractResult:
    p = Path(path)
    return extract_statement(p.read_bytes(), p.name, known_insurers, default_period)


# used by tests / UI
__all__ = ["extract_statement", "extract_file", "ExtractResult", "ExtractionError", "LAYOUTS", "llm_enabled",
           "classify_header", "map_header", "resolve_rate", "parse_llm"]
