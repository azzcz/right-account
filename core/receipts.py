"""Receipts export (from the broker's management system) -> list[Receipt]."""
from __future__ import annotations

import logging
import re
from datetime import date, datetime
from pathlib import Path
from typing import Optional, Union

from .models import Receipt, money
from .normalize import clean_id, norm_lob, parse_decimal
from .normalize import norm_insurer
from .tabular import find_header, is_blank_row, is_total_row, map_header, read_csv_rows, read_xlsx_sheets

log = logging.getLogger("rightaccount.receipts")

REQUIRED = {"insurer", "policy_number", "receipt_number", "premium"}


class ReceiptsError(ValueError):
    pass


def parse_date(value) -> Optional[date]:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    s = str(value).strip()
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y", "%Y/%m/%d", "%d/%m/%y"):
        try:
            return datetime.strptime(s[:10] if fmt.startswith("%Y") else s, fmt).date()
        except ValueError:
            continue
    return None


def _period(value, d: Optional[date]) -> str:
    if value:
        s = str(value).strip()
        m = re.match(r"^(\d{4})[-/](\d{1,2})", s)
        if m:
            return f"{m.group(1)}-{int(m.group(2)):02d}"
        m = re.match(r"^(\d{1,2})[-/](\d{4})", s)
        if m:
            return f"{m.group(2)}-{int(m.group(1)):02d}"
    return d.strftime("%Y-%m") if d else ""


def parse_receipts(data: bytes, filename: str = "recibos.csv") -> tuple[list[Receipt], list[str]]:
    """Returns (receipts, warnings). Raises ReceiptsError if the file is unusable."""
    name = Path(filename).name
    if name.lower().endswith((".xlsx", ".xlsm")):
        sheets = read_xlsx_sheets(data)
    else:
        sheets = [("csv", read_csv_rows(data))]
    warnings: list[str] = []
    for _sheet, rows in sheets:
        hdr, mapping = find_header(rows, REQUIRED)
        if hdr < 0:
            continue
        notes: list[str] = []
        map_header(rows[hdr], notes)
        warnings.extend(f"{name}: {n}" for n in notes)
        out: list[Receipt] = []
        seen: dict[tuple[str, str], str] = {}
        dups = 0
        for i, row in enumerate(rows[hdr + 1 :], start=hdr + 2):
            if is_blank_row(row) or is_total_row(row):
                continue

            def cell(f):
                j = mapping.get(f)
                return row[j] if j is not None and j < len(row) else None

            prem = parse_decimal(cell("premium"))
            pol = clean_id(cell("policy_number"))
            rec = clean_id(cell("receipt_number"))
            ins = clean_id(cell("insurer"))
            if prem is None or not pol or not ins:
                warnings.append(f"{name}: linha {i} ignorada (apólice, seguradora ou prémio ilegível) — confirme à mão.")
                continue
            if rec:
                k = (norm_insurer(ins), rec.strip().upper())
                if k in seen:
                    dups += 1
                    warnings.append(f"{name}: recibo {rec} repetido (linha {i} igual a {seen[k]}) — contado uma só vez.")
                    continue
                seen[k] = f"linha {i}"
            d = parse_date(cell("collected_date"))
            out.append(
                Receipt(
                    insurer=ins,
                    policy_number=pol,
                    receipt_number=rec or "",
                    client_name=str(cell("client_name") or "").strip(),
                    line_of_business=norm_lob(cell("line_of_business")),
                    premium=money(prem),
                    collected_date=d or date(1970, 1, 1),
                    period=_period(cell("period"), d),
                    source_ref=f"{name} linha {i}",
                )
            )
        log.info("receipts: %s -> %d receipts (%d duplicates skipped)", name, len(out), dups)
        if not out:
            raise ReceiptsError(f"{name}: o ficheiro de recibos não tem nenhum recibo (só cabeçalho ou linhas "
                                "ilegíveis). Exporte novamente os recibos cobrados do período.")
        return out, warnings
    raise ReceiptsError(
        f"{name}: não encontrei as colunas obrigatórias (seguradora, apólice, recibo, prémio comercial). "
        "Exporte a lista de recibos cobrados do seu programa de gestão em CSV ou Excel com estas colunas, "
        "ou experimente os dados de demonstração."
    )


def load_receipts(path: Union[str, Path]) -> tuple[list[Receipt], list[str]]:
    p = Path(path)
    return parse_receipts(p.read_bytes(), p.name)
