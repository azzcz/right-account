"""Generate data/samples/unknown_layout_statement.pdf: the Algarve Garantia October statement re-issued as a
free-text 'commission notice' letter (no table, no column headers). Neither the known-layout readers nor the generic
table reader can parse it; only the AI reader can. Same lines and totals as data/raw/algarve_garantia_comissoes_202610.csv,
so the reconciliation result is unchanged when it replaces that CSV (headline stays €1,088.96).

Run: python scripts/generate_unknown_layout.py   (needs reportlab, from requirements-dev.txt). Byte-deterministic.
"""
from __future__ import annotations

import csv
import io
from pathlib import Path

from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "data" / "raw" / "algarve_garantia_comissoes_202610.csv"
OUT = ROOT / "data" / "samples" / "unknown_layout_statement.pdf"


def pt(v: str) -> str:
    """'1542,75' -> '1.542,75'."""
    whole, frac = v.split(",")
    return f"{int(whole):,}".replace(",", ".") + "," + frac


def main() -> None:
    rows = list(csv.reader(io.StringIO(SRC.read_bytes().decode("latin-1")), delimiter=";"))
    body = [r for r in rows[1:] if r and r[0] != "TOTAL"]
    total = next(r for r in rows if r and r[0] == "TOTAL")
    OUT.parent.mkdir(parents=True, exist_ok=True)
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=20 * mm, rightMargin=20 * mm, topMargin=18 * mm,
                            bottomMargin=18 * mm, title="Aviso de comissões", author="Algarve Garantia",
                            invariant=1)
    h = ParagraphStyle("h", fontName="Helvetica-Bold", fontSize=13, leading=16)
    p = ParagraphStyle("p", fontName="Helvetica", fontSize=9.5, leading=12.5)
    story = [Paragraph("Algarve Garantia, S.A. — Aviso de comissões ao mediador", h), Spacer(1, 4 * mm),
             Paragraph("Exmos. Senhores, Mediadora Silva &amp; Filhos, Lda. Período de referência: outubro de 2026. "
                       "Comunicamos abaixo, recibo a recibo, as comissões creditadas na vossa conta corrente.", p),
             Spacer(1, 4 * mm)]
    for i, (ramo, apol, rec, cli, dt, prem, taxa, com) in enumerate(body, 1):
        story.append(Paragraph(
            f"Aviso {i}. Recibo {rec} relativo à apólice {apol} ({ramo}), tomador {cli}, cobrado em {dt}. "
            f"Prémio comercial de {pt(prem)} EUR; comissão à taxa de {taxa}% no valor de {pt(com)} EUR.", p))
        story.append(Spacer(1, 1.5 * mm))
    story += [Spacer(1, 3 * mm),
              Paragraph(f"Total de comissões do período: {pt(total[7])} EUR (prémios: {pt(total[5])} EUR).", p),
              Spacer(1, 3 * mm), Paragraph("Com os melhores cumprimentos, Departamento de Mediação.", p)]
    doc.build(story)
    OUT.write_bytes(buf.getvalue())
    print(f"wrote {OUT.relative_to(ROOT)} ({len(body)} notices)")


if __name__ == "__main__":
    main()
