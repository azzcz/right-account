"""Build an N-times larger input set in memory (Algarve CSV, Tejo XLSX, Norte XLSX and their receipts replicated
with suffixed policy/receipt numbers; the two PDFs kept once). Seeded errors replicate, so for the replicated
insurers the owed/overpaid amounts must scale exactly by N."""
from __future__ import annotations

import io

import openpyxl

from . import mutations as M

SCALED = {"algarve garantia": M.ALG, "tejo vida e nao vida": M.TEJO, "norte mutua": M.NORTE}


def _sfx(v, c):
    return v if v in (None, "") else f"{v}X{c}"


def _scale_csv(data: bytes, n: int) -> bytes:
    rows = M._csv_rows(data, "latin-1")
    hdr, body = rows[0], [r for r in rows[1:] if r and not r[0].upper().startswith("TOTAL")]
    out = [hdr]
    for c in range(n):
        out += [[r[0], _sfx(r[1], c), _sfx(r[2], c), *r[3:]] for r in body]
    return M._csv_bytes(out, "latin-1")


def _scale_xlsx(data: bytes, n: int, sheet: str, pol_hdr: str, rec_hdr: str) -> bytes:
    wb = openpyxl.load_workbook(io.BytesIO(data))
    ws = wb[sheet]
    rows = [list(r) for r in ws.iter_rows(values_only=True)]
    h = next(i for i, r in enumerate(rows) if pol_hdr in r)
    ip, ir = rows[h].index(pol_hdr), rows[h].index(rec_hdr)
    end = h + 1
    while end < len(rows) and any(v not in (None, "") for v in rows[end]):
        end += 1
    body = rows[h + 1:end]
    extra = []
    for c in range(1, n):
        for r in body:
            r2 = list(r)
            r2[ip], r2[ir] = _sfx(r[ip], c), _sfx(r[ir], c)
            extra.append(r2)
    # first copy gets suffix X0 as well
    for i in range(h + 1, end):
        ws.cell(i + 1, ip + 1).value = _sfx(rows[i][ip], 0)
        ws.cell(i + 1, ir + 1).value = _sfx(rows[i][ir], 0)
    ws.insert_rows(end + 1, len(extra))
    for k, r in enumerate(extra):
        for j, v in enumerate(r):
            ws.cell(end + 1 + k, j + 1).value = v
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def scaled(n: int):
    stm, (rn, rb) = M.base()
    stm = M._put(stm, M.ALG, _scale_csv(M._get(stm, M.ALG), n))
    stm = M._put(stm, M.TEJO, _scale_xlsx(M._get(stm, M.TEJO), n, "Comissões", "Apólice", "Recibo"))
    stm = M._put(stm, M.NORTE, _scale_xlsx(M._get(stm, M.NORTE), n, "Extrato Mediador", "Nº Apólice", "Nº Recibo"))
    from core.normalize import norm_insurer
    rr = M._csv_rows(rb, "utf-8-sig")
    out = [rr[0]]
    for r in rr[1:]:
        if norm_insurer(r[0]) in SCALED:
            out += [[r[0], _sfx(r[1], c), _sfx(r[2], c), *r[3:]] for c in range(n)]
        else:
            out.append(r)
    return stm, (rn, M._csv_bytes(out, "utf-8-sig"))
