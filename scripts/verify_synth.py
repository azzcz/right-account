#!/usr/bin/env python3
"""Independent self-audit of the synthetic dataset.

Re-reads every raw file (pdfplumber for PDFs, pandas for CSV/XLSX), re-implements the SPEC
matching/discrepancy rules from scratch (no imports from generate_synth.py or core/), and asserts
that the discrepancies found equal data/expected/ground_truth.json, that noise cases are not flagged,
and that every statement's totals row equals the sum of its lines.

    python scripts/verify_synth.py      # exit 0 = PASS
"""
from __future__ import annotations

import json
import re
import sys
import unicodedata
from collections import Counter
from decimal import Decimal, ROUND_HALF_UP
from difflib import SequenceMatcher
from pathlib import Path

import pandas as pd
import pdfplumber

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"
CENT = Decimal("0.01")
FAIL: list[str] = []


def check(cond, msg):
    if not cond:
        FAIL.append(msg)
        print("  FAIL:", msg)


def q(x) -> Decimal:
    return Decimal(x).quantize(CENT, rounding=ROUND_HALF_UP)


def d_pt(s: str) -> Decimal:  # '1.234,56' / '1234,56' / '10,00%'
    return Decimal(str(s).strip().rstrip("%").replace(".", "").replace(",", "."))


def d_num(x) -> Decimal:  # excel float -> Decimal 2dp
    return q(Decimal(str(round(float(x), 6))))


LOB_MAP = {
    # broker export
    "automóvel": "auto", "multirriscos habitação": "home", "saúde": "health", "vida": "life",
    "acidentes de trabalho": "workers_comp", "responsabilidade civil": "liability",
    # atlantica codes
    "auto": "auto", "mrh": "home", "sau": "health", "vid": "life", "at": "workers_comp", "rc": "liability",
    # tejo
    "habitação": "home", "vida risco": "life", "acidentes trabalho": "workers_comp", "resp. civil": "liability",
    # norte
    "01 - automóvel": "auto", "02 - multirriscos habitação": "home", "03 - saúde": "health",
    "04 - acidentes de trabalho": "workers_comp", "05 - responsabilidade civil": "liability",
}


def lob(label: str) -> str:
    return LOB_MAP[label.strip().lower()]


def norm_policy(p: str) -> str:
    p = re.sub(r"[\s\-./]", "", str(p).upper())
    return re.sub(r"(?<!\d)0+(?=\d)", "", p)


def norm_name(n: str) -> str:
    n = unicodedata.normalize("NFKD", n).encode("ascii", "ignore").decode().lower()
    return " ".join(n.split())


def line(ins, pol, rec, cl, lb, prem, rate, com, src):
    return dict(insurer=ins, policy=str(pol).strip(), receipt=("" if rec is None or str(rec) == "nan" else str(rec).strip()),
                client=str(cl).strip(), lob=lb, premium=prem, rate=rate, commission=com, src=src)


# ----------------------------------------------------------------------------- readers
def read_receipts():
    df = pd.read_csv(RAW / "recibos_cobrados_2026-10.csv", sep=";", encoding="utf-8-sig", dtype=str)
    exp = ["Companhia", "Apólice", "Recibo", "Tomador", "Ramo", "Fracionamento", "Prémio Comercial", "Prémio Total",
           "Data Cobrança", "Estado", "Período"]
    check(list(df.columns) == exp, f"receipts columns {list(df.columns)}")
    return [dict(insurer=r["Companhia"], policy=r["Apólice"], receipt=r["Recibo"], client=r["Tomador"],
                 lob=lob(r["Ramo"]), premium=d_pt(r["Prémio Comercial"])) for _, r in df.iterrows()]


def read_atlantica():
    ins, out, total = "Atlântica Seguros", [], None
    with pdfplumber.open(RAW / "atlantica_seguros_extrato_2026-10.pdf") as pdf:
        for pi, page in enumerate(pdf.pages, 1):
            txt = page.extract_text()
            check("Extrato de Comissões" in txt and "Período: 2026-10" in txt and f"Página {pi} de {len(pdf.pages)}" in txt,
                  f"atlantica page {pi} header/footer")
            for ri, row in enumerate(page.extract_table()):
                if row[0] == "Apólice":
                    check(row == ["Apólice", "Recibo", "Tomador", "Ramo", "Prémio (€)", "Taxa (%)", "Comissão (€)"], "atl header")
                    continue
                if row[0] == "TOTAL":
                    total = (d_pt(row[4]), d_pt(row[6]))
                    continue
                out.append(line(ins, row[0], row[1], row[2], lob(row[3]), d_pt(row[4]), d_pt(row[5]) / 100, d_pt(row[6]),
                                f"p{pi}r{ri}"))
    return out, total


LUS_HDR = ["Data Cobr.", "N.º Recibo", "N.º Apólice", "Tomador do Seguro", "Fracc.", "Prémio Comercial", "% Com.", "Comissão"]
LUS_SEC = {"AUTOMÓVEL": "auto", "MULTIRRISCOS HABITAÇÃO": "home", "SAÚDE": "health", "VIDA": "life",
           "ACIDENTES DE TRABALHO": "workers_comp", "RESPONSABILIDADE CIVIL": "liability"}

LUS_SEC_NS = {k.replace(" ", ""): v for k, v in LUS_SEC.items()}


def lus_column_lines(page):
    """Column boundaries from header-word x positions (table has no vertical rules)."""
    words = page.extract_words()
    hdr_top = next(w["top"] for w in words if w["text"] == "Data")
    hw = sorted([w for w in words if abs(w["top"] - hdr_top) < 2], key=lambda w: w["x0"])
    xs, i = [], 0
    for label in LUS_HDR:
        first = label.split()[0]
        while hw[i]["text"] != first:
            i += 1
        xs.append(hw[i]["x0"] - 3)
        i += 1
    table_right = max(e["x1"] for e in page.horizontal_edges if e["top"] > hdr_top - 8)
    return xs + [table_right], hdr_top


def read_lusitania():
    ins, out, total, cur, subtotals = "Lusitânia Proteção", [], None, None, {}
    with pdfplumber.open(RAW / "lusitania_protecao_extrato_comissoes_2026-10.pdf") as pdf:
        for pi, page in enumerate(pdf.pages, 1):
            check(f"Pág. {pi}/{len(pdf.pages)}" in page.extract_text(), f"lusitania page {pi} footer")
            xs, hdr_top = lus_column_lines(page)
            body = page.crop((0, hdr_top - 6, page.width, page.height))  # skip page header / title rule
            tbl = body.extract_table({"vertical_strategy": "explicit", "explicit_vertical_lines": xs,
                                      "horizontal_strategy": "lines"})
            for ri, row in enumerate(tbl):
                row = [(c or "").strip() for c in row]
                # labels of section/subtotal rows span several column slots -> glue and compare without spaces
                first = "".join(row[:5]).replace(" ", "")
                if row[0] == "Data Cobr.":
                    check(row == LUS_HDR, f"lus header {row}")
                elif first in LUS_SEC_NS:
                    cur = LUS_SEC_NS[first]
                elif first.startswith("Subtotal"):
                    subtotals[LUS_SEC_NS[first[len("Subtotal"):]]] = (d_pt(row[5]), d_pt(row[7]))
                elif first.startswith("TOTALGERAL"):
                    total = (d_pt(row[5]), d_pt(row[7]))
                else:
                    out.append(line(ins, row[2], row[1], row[3], cur, d_pt(row[5]), d_pt(row[6]) / 100, d_pt(row[7]),
                                    f"p{pi}r{ri}"))
    for lb, (p, c) in subtotals.items():
        sec = [l for l in out if l["lob"] == lb]
        check(sum(l["premium"] for l in sec) == p and sum(l["commission"] for l in sec) == c, f"lus subtotal {lb}")
    return out, total


def read_tejo():
    ins = "Tejo Vida & Não Vida"
    df = pd.read_excel(RAW / "tejo_vida_nao_vida_comissoes_2026-10.xlsx", sheet_name="Comissões", header=0,
                       dtype={"Apólice": str, "Recibo": str})
    check(list(df.columns) == ["Período", "Apólice", "Recibo", "Tomador do Seguro", "Ramo", "Data Emissão",
                               "Prémio Comercial", "Taxa Comissão", "Comissão"], "tejo columns")
    tot = df[df["Apólice"] == "TOTAL"].iloc[0]
    data = df[df["Período"] == "2026-10"]
    out = [line(ins, r["Apólice"], r["Recibo"], r["Tomador do Seguro"], lob(r["Ramo"]), d_num(r["Prémio Comercial"]),
                Decimal(str(round(float(r["Taxa Comissão"]), 6))), d_num(r["Comissão"]), f"row{i + 2}")
           for i, r in data.iterrows()]
    return out, (d_num(tot["Prémio Comercial"]), d_num(tot["Comissão"]))


def read_norte():
    ins = "Norte Mútua"
    xl = pd.ExcelFile(RAW / "norte_mutua_extrato_2026-10.xlsx")
    check(xl.sheet_names[0] == "Extrato Mediador", "norte first sheet")
    df = pd.read_excel(xl, sheet_name="Extrato Mediador", header=5, dtype={"Nº Apólice": str, "Nº Recibo": str})
    check(list(df.columns) == ["Nº Apólice", "Nº Recibo", "Segurado", "Ramo", "Início Período", "Fim Período",
                               "Prémio Simples", "Comissão (%)", "Valor Comissão"], f"norte columns {list(df.columns)}")
    tot = df[df["Nº Apólice"] == "Total do Extrato"].iloc[0]
    data = df[df["Nº Recibo"].notna() & df["Valor Comissão"].notna()]
    out = [line(ins, r["Nº Apólice"], r["Nº Recibo"], r["Segurado"], lob(r["Ramo"]), d_num(r["Prémio Simples"]),
                Decimal(str(round(float(r["Comissão (%)"]), 4))) / 100, d_num(r["Valor Comissão"]), f"row{i + 7}")
           for i, r in data.iterrows()]
    return out, (d_num(tot["Prémio Simples"]), d_num(tot["Valor Comissão"]))


def read_algarve():
    ins = "Algarve Garantia"
    df = pd.read_csv(RAW / "algarve_garantia_comissoes_202610.csv", sep=";", encoding="latin-1", dtype=str,
                     keep_default_na=False)
    check(list(df.columns) == ["Ramo", "Apolice", "Recibo", "Cliente", "Dt Cobranca", "Premio", "Taxa Com", "Comissao"],
          "algarve columns")
    tot = df[df["Ramo"] == "TOTAL"].iloc[0]
    data = df[df["Ramo"] != "TOTAL"]
    out = [line(ins, r["Apolice"], r["Recibo"], r["Cliente"], lob(r["Ramo"]), d_pt(r["Premio"]),
                d_pt(r["Taxa Com"]) / 100, d_pt(r["Comissao"]), f"row{i + 2}") for i, r in data.iterrows()]
    return out, (d_pt(tot["Premio"]), d_pt(tot["Comissao"]))


# ----------------------------------------------------------------------------- reconciliation
def reconcile(receipts, lines, rates):
    found, matched_receipts, noise_match = [], set(), {}
    by_ins = {}
    for r in receipts:
        by_ins.setdefault(r["insurer"], []).append(r)
    seen = set()
    for l in lines:
        ins = l["insurer"]
        if l["receipt"] and (ins, l["receipt"]) in seen:
            found.append(("duplicate_line", ins, l["receipt"], -l["commission"]))
            continue
        if l["receipt"]:
            seen.add((ins, l["receipt"]))
        cands = by_ins.get(ins, [])
        m = next((r for r in cands if l["receipt"] and r["receipt"] == l["receipt"]), None)
        how = "exact"
        if m is None:
            m = next((r for r in cands if r["policy"] == l["policy"] and abs(r["premium"] - l["premium"]) <= CENT
                      and r["receipt"] not in matched_receipts), None)
        if m is None:
            how = "fuzzy"
            m = next((r for r in cands if norm_policy(r["policy"]) == norm_policy(l["policy"])
                      and SequenceMatcher(None, norm_name(r["client"]), norm_name(l["client"])).ratio() >= 0.85
                      and abs(r["premium"] - l["premium"]) <= r["premium"] / 100
                      and r["receipt"] not in matched_receipts), None)
        if m is None:
            found.append(("unknown_policy", ins, l["receipt"], -l["commission"]))
            continue
        matched_receipts.add(m["receipt"])
        noise_match[m["receipt"]] = how
        check(m["lob"] == l["lob"], f"lob differs {l['src']} {ins}")
        agreed = rates[(ins, m["lob"])]
        exp = q(m["premium"] * agreed)
        if abs(l["premium"] - m["premium"]) > m["premium"] / 100:
            found.append(("premium_mismatch", ins, m["receipt"], exp - l["commission"]))
        elif abs(l["rate"] - agreed) > Decimal("0.0005"):
            found.append(("rate_mismatch", ins, m["receipt"], exp - l["commission"]))
        elif abs(l["commission"] - q(l["premium"] * l["rate"])) > Decimal("0.02"):
            found.append(("amount_mismatch", ins, m["receipt"], exp - l["commission"]))
    for r in receipts:
        if r["receipt"] not in matched_receipts:
            found.append(("missing_commission", r["insurer"], r["receipt"], q(r["premium"] * rates[(r["insurer"], r["lob"])])))
    return found, noise_match


def main():
    gt = json.loads((ROOT / "data" / "expected" / "ground_truth.json").read_text(encoding="utf-8"))
    rj = json.loads((ROOT / "data" / "agreed_rates.json").read_text(encoding="utf-8"))
    rates = {(r["insurer"], r["line_of_business"]): Decimal(r["rate"]) for r in rj["rates"]}

    print("Reading receipts export ...")
    receipts = read_receipts()
    check(180 <= len(receipts) <= 250, f"receipt count {len(receipts)}")
    check(len({r["receipt"] for r in receipts}) == len(receipts), "receipt numbers unique")
    check(all((r["insurer"], r["lob"]) in rates for r in receipts), "every receipt has an agreed rate")

    lines = []
    for name, fn in [("Atlântica", read_atlantica), ("Lusitânia", read_lusitania), ("Tejo", read_tejo),
                     ("Norte", read_norte), ("Algarve", read_algarve)]:
        ls, total = fn()
        print(f"Read {name}: {len(ls)} lines, total row premium={total[0]} commission={total[1]}")
        check(total == (sum(l["premium"] for l in ls), sum(l["commission"] for l in ls)), f"{name} totals row = sum of lines")
        pi = next(p for p in gt["per_insurer"] if p["insurer"].startswith(name))
        check(pi["statement_lines"] == len(ls), f"{name} line count vs ground truth")
        lines += ls

    found, how = reconcile(receipts, lines, rates)
    got = Counter((t, i, rn, f"{q(dl):.2f}") for t, i, rn, dl in found)
    want = Counter((e["type"], e["insurer"], e["receipt_number"], e["expected_delta_eur"]) for e in gt["errors"])
    check(got == want, f"discrepancies differ:\n    unexpected={sorted(got - want)}\n    missing={sorted(want - got)}")

    # every GT error's policy_number points to the right policy
    pol_of = {(r["insurer"], r["receipt"]): r["policy"] for r in receipts}
    pol_of.update({(l["insurer"], l["receipt"]): l["policy"] for l in lines if l["receipt"]})
    for e in gt["errors"]:
        check(pol_of.get((e["insurer"], e["receipt_number"])) == e["policy_number"], f"{e['id']} policy_number")

    # noise cases: matched, not flagged; policy-format ones must need fuzzy matching
    flagged = {rn for _, _, rn, _ in found}
    for n in gt["noise_cases"]:
        for rn in n["receipt_number"].split("|"):
            check(rn not in flagged, f"noise {n['id']} flagged")
            check(rn in how, f"noise {n['id']} not matched")
            if n["kind"] == "policy_format":
                check(how.get(rn) == "fuzzy", f"noise {n['id']} should need fuzzy match, got {how.get(rn)}")

    pos = sum((Decimal(e["expected_delta_eur"]) for e in gt["errors"] if Decimal(e["expected_delta_eur"]) > 0), Decimal(0))
    neg = -sum((Decimal(e["expected_delta_eur"]) for e in gt["errors"] if Decimal(e["expected_delta_eur"]) < 0), Decimal(0))
    check(f"{pos:.2f}" == gt["summary"]["total_owed_to_broker"], "summary owed")
    check(f"{neg:.2f}" == gt["summary"]["total_overpaid_by_insurer"], "summary overpaid")
    check(Decimal(800) <= pos <= Decimal(2500), "headline owed in 800-2500")
    types = Counter(e["type"] for e in gt["errors"])
    check(len(types) == 6 and 12 <= len(gt["errors"]) <= 15, f"error type coverage {types}")

    print(f"\nDiscrepancies recomputed: {len(found)} | by type: {dict(Counter(t for t, *_ in found))}")
    print(f"Owed to broker: {pos:.2f} EUR | overpaid by insurer: {neg:.2f} EUR | fuzzy matches: "
          f"{sum(1 for v in how.values() if v == 'fuzzy')}")
    if FAIL:
        print(f"\nVERIFY FAILED ({len(FAIL)} problems)")
        sys.exit(1)
    print("\nVERIFY PASSED")


if __name__ == "__main__":
    main()
