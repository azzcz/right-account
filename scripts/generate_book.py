"""Generate the management-system PORTFOLIO export data/raw/carteira_apolices_2026-10.csv (byte-deterministic) and the
ground truth for the cross-sell and retention modules (data/expected/crosssell_truth.json, churn_truth.json).

Consistent with data/raw/recibos_cobrados_2026-10.csv: every policy collected in October is in the book with the same
client, insurer, line and premium (annual premium = receipt commercial premium x instalments per year). Extra, seeded
clients (fictional) carry the cases the modules must find, plus decoys they must NOT flag. Background clients are
built so that they can never reach the medium/high churn bands (no unpaid receipts, no cancellations, premium rises
< 10 %), which makes full-book precision/recall measurable for churn.

Expected euro values are derived HERE, independently of core/ (plain medians and rate lookups on the raw files).
Run: python scripts/generate_book.py
"""
from __future__ import annotations

import csv
import io
import json
import random
import statistics
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RECEIPTS = ROOT / "data" / "raw" / "recibos_cobrados_2026-10.csv"
RATES = ROOT / "data" / "agreed_rates.json"
OUT = ROOT / "data" / "raw" / "carteira_apolices_2026-10.csv"
TRUTH_XS = ROOT / "data" / "expected" / "crosssell_truth.json"
TRUTH_CH = ROOT / "data" / "expected" / "churn_truth.json"
AS_OF = date(2026, 10, 31)
SEED = 20261031
C = Decimal("0.01")
PER_YEAR = {"Mensal": 12, "Trimestral": 4, "Semestral": 2, "Anual": 1}
LOB = {"Automóvel": "auto", "Multirriscos Habitação": "home", "Multirriscos Empresa": "home", "Vida": "life",
       "Saúde": "health", "Acidentes de Trabalho": "workers_comp", "Responsabilidade Civil": "liability"}
HEADER = ["Nº Cliente", "Cliente", "Tipo Cliente", "NIF (fictício)", "Apólice", "Companhia", "Ramo", "Estado",
          "Data Anulação", "Data Início", "Data Renovação", "Prémio Anual", "Prémio Ano Anterior", "Fracionamento",
          "Recibos Devolvidos 12M", "Sinistros 12M", "Cliente Desde"]

AT, LU, TE, NO, AL = "Atlântica Seguros", "Lusitânia Proteção", "Tejo Vida & Não Vida", "Norte Mútua", "Algarve Garantia"


def d(s: str) -> date:
    return date.fromisoformat(s)


# Seeded clients: (key, name, type, client_since, [policy: (insurer, line, annual, prev, status, cancel, start,
# unpaid, claims)]). Premiums are commercial annual premiums.
SEEDS = [
    # --- churn: flagged ---
    ("C1", "Rui Manuel Tavares Lopes", "particular", "2023-03-15",
     [(AT, "Automóvel", "612.40", "493.87", "Ativa", None, "2023-03-15", 1, 0)]),
    ("C2", "Teresa Cristina Faria Nogueira", "particular", "2015-05-02",
     [(TE, "Multirriscos Habitação", "286.30", "281.10", "Ativa", None, "2015-05-02", 0, 1),
      (TE, "Automóvel", "534.00", "520.00", "Anulada", "2026-07-14", "2016-02-11", 0, 0)]),
    ("C3", "Paulo Jorge Antunes Brito", "particular", "2019-09-10",
     [(NO, "Automóvel", "455.00", "399.12", "Ativa", None, "2019-09-10", 0, 1),
      (NO, "Saúde", "610.00", "598.04", "Ativa", None, "2020-01-15", 0, 0)]),
    ("C4", "Helena Sofia Pires Matos", "particular", "2017-01-20",
     [(LU, "Automóvel", "702.00", "573.10", "Ativa", None, "2017-01-20", 2, 0),
      (LU, "Multirriscos Habitação", "240.00", "236.00", "Anulada", "2026-06-30", "2017-03-01", 0, 0)]),
    ("C5", "Bruno Miguel Correia Sá", "particular", "2025-04-01",
     [(AL, "Automóvel", "389.50", "347.10", "Ativa", None, "2025-04-01", 1, 0)]),
    ("C6", "Metalúrgica Ribeira, Lda", "empresa", "2012-02-01",
     [(NO, "Acidentes de Trabalho", "2480.00", "2040.00", "Ativa", None, "2012-02-01", 0, 2),
      (NO, "Responsabilidade Civil", "520.00", "515.00", "Ativa", None, "2013-06-01", 0, 0)]),
    # --- churn decoys / cross-sell cases ---
    ("D1", "Inês Margarida Rocha Pinto", "particular", "2011-04-18",
     [(TE, "Automóvel", "498.00", "480.00", "Ativa", None, "2011-04-18", 0, 0),
      (TE, "Multirriscos Habitação", "312.00", "305.00", "Ativa", None, "2012-05-03", 0, 0),
      (TE, "Vida", "420.00", "420.00", "Ativa", None, "2014-07-21", 0, 0)]),
    ("D2", "Fernando José Baptista Leal", "particular", "2014-06-09",
     [(AT, "Automóvel", "520.00", "478.00", "Ativa", None, "2014-06-09", 0, 0),
      (AT, "Multirriscos Habitação", "298.40", "290.00", "Ativa", None, "2015-02-14", 0, 0)]),
    ("D3", "Sílvia Raquel Mendes Cardoso", "particular", "2013-11-05",
     [(LU, "Saúde", "684.00", "660.00", "Ativa", None, "2013-11-05", 0, 0),
      (LU, "Automóvel", "410.00", "402.00", "Anulada", "2025-07-20", "2014-03-03", 0, 0)]),
    ("D4", "Tiago André Fonseca Vaz", "particular", "2025-02-10",
     [(AL, "Automóvel", "356.00", "345.60", "Ativa", None, "2025-02-10", 0, 1)]),
    # --- cross-sell cases ---
    ("X1", "Ana Luísa Moreira Teixeira", "particular", "2016-08-22",
     [(AT, "Automóvel", "498.20", "489.00", "Ativa", None, "2016-08-22", 0, 0)]),
    ("X3", "Padaria Flor do Campo, Lda", "empresa", "2018-03-12",
     [(LU, "Acidentes de Trabalho", "1320.00", "1290.00", "Ativa", None, "2018-03-12", 0, 0)]),
    ("Y2", "Construções Atlas, S.A.", "empresa", "2010-09-01",
     [(TE, "Acidentes de Trabalho", "3150.00", "3080.00", "Ativa", None, "2010-09-01", 0, 0),
      (TE, "Responsabilidade Civil", "890.00", "872.00", "Ativa", None, "2010-09-01", 0, 0),
      (TE, "Multirriscos Empresa", "1240.00", "1215.00", "Ativa", None, "2011-01-10", 0, 0)]),
    ("Y4", "Têxteis Vale do Ave, S.A.", "empresa", "2014-01-15",
     [(AT, "Acidentes de Trabalho", "2210.00", "2170.00", "Ativa", None, "2014-01-15", 0, 0),
      (AT, "Responsabilidade Civil", "640.00", "630.00", "Ativa", None, "2014-01-15", 0, 0),
      (AT, "Multirriscos Empresa", "980.00", "962.00", "Ativa", None, "2014-01-15", 0, 0)]),
    ("Y5", "Clínica Dentária Sorriso, Lda", "empresa", "2019-05-06",
     [(AL, "Responsabilidade Civil", "455.00", "447.00", "Ativa", None, "2019-05-06", 0, 0),
      (AL, "Multirriscos Empresa", "720.00", "708.00", "Ativa", None, "2019-05-06", 0, 0)]),
]


def is_company(name: str) -> bool:
    return any(s in name for s in (", Lda", " Lda", "S.A.", "Unipessoal"))


def q(x: Decimal) -> Decimal:
    return x.quantize(C, ROUND_HALF_UP)


def money(x: Decimal) -> str:
    return f"{q(x):.2f}".replace(".", ",")


def dd(x) -> str:
    return x.strftime("%d/%m/%Y") if x else ""


def next_anniversary(start: date) -> date:
    y = AS_OF.year
    while True:
        try:
            a = start.replace(year=y)
        except ValueError:  # 29 Feb
            a = date(y, 2, 28)
        if a > AS_OF:
            return a
        y += 1


def main() -> None:
    rng = random.Random(SEED)
    rows_in = list(csv.DictReader(io.StringIO(RECEIPTS.read_text(encoding="utf-8-sig")), delimiter=";"))
    seen_pol, clients, policies = set(), {}, []
    for r in rows_in:
        key = (r["Companhia"], r["Apólice"])
        if key in seen_pol:
            continue  # one row per policy (a duplicated receipt is still one policy)
        seen_pol.add(key)
        name = r["Tomador"]
        if name not in clients:
            clients[name] = {"id": f"C{len(clients) + 1:04d}", "type": "empresa" if is_company(name) else "particular"}
        coll = date(*map(int, reversed(r["Data Cobrança"].split("/"))))
        freq = r["Fracionamento"]
        annual = Decimal(r["Prémio Comercial"].replace(",", ".")) * PER_YEAR[freq]
        if freq == "Anual":  # anniversary in October, so the annual receipt falls in October
            start = coll.replace(year=rng.randint(2010, 2024))
        else:
            y = rng.randint(2010, 2025)
            start = date(y, rng.randint(1, 9 if y == 2025 else 12), rng.randint(1, 28))
        prev = q(annual / (Decimal(1) + Decimal(rng.randint(0, 90)) / Decimal(1000)))
        clients[name].setdefault("since", start)
        clients[name]["since"] = min(clients[name]["since"], start)
        policies.append(dict(client=name, policy=r["Apólice"], insurer=r["Companhia"], line=r["Ramo"], status="Ativa",
                             cancel=None, start=start, annual=q(annual), prev=prev, freq=freq, unpaid=0,
                             claims=1 if rng.random() < 0.12 else 0))
    seed_ids = {}
    used = {p["policy"] for p in policies}

    def new_policy_no(insurer: str, line: str) -> str:
        while True:
            n = rng.randint(100000, 999999)
            pn = {AT: f"{ {'Automóvel': 'AU', 'Saúde': 'SA', 'Multirriscos Habitação': 'MR', 'Vida': 'VI',
                             'Responsabilidade Civil': 'RC', 'Acidentes de Trabalho': 'AT',
                             'Multirriscos Empresa': 'ME'}[line] }-0{n}",
                  LU: f"{rng.randint(10, 99)}{n}", TE: f"TV{n}", NO: f"NM{n}{rng.randint(0, 9)}", AL: f"AG{n}"}[insurer]
            if pn not in used:
                used.add(pn)
                return pn

    for key, name, typ, since, pols in SEEDS:
        clients[name] = {"id": f"C{len(clients) + 1:04d}", "type": typ, "since": d(since)}
        seed_ids[key] = (clients[name]["id"], name)
        for ins, line, annual, prev, status, cancel, start, unpaid, claims in pols:
            policies.append(dict(client=name, policy=new_policy_no(ins, line), insurer=ins, line=line, status=status,
                                 cancel=d(cancel) if cancel else None, start=d(start), annual=Decimal(annual),
                                 prev=Decimal(prev), freq="Anual", unpaid=unpaid, claims=claims))

    # ---------- write the export (sorted by client id, then policy) ----------
    nif = {n: f"999{i:06d}" for i, n in enumerate(sorted(clients, key=lambda n: clients[n]["id"]), 1)}
    policies.sort(key=lambda p: (clients[p["client"]]["id"], p["policy"]))
    buf = io.StringIO()
    w = csv.writer(buf, delimiter=";", lineterminator="\r\n")
    w.writerow(HEADER)
    for p in policies:
        c = clients[p["client"]]
        w.writerow([c["id"], p["client"], c["type"], nif[p["client"]], p["policy"], p["insurer"], p["line"],
                    p["status"], dd(p["cancel"]), dd(p["start"]),
                    "" if p["status"] == "Anulada" else dd(next_anniversary(p["start"])), money(p["annual"]),
                    money(p["prev"]), p["freq"], p["unpaid"], p["claims"], dd(c["since"])])
    OUT.write_bytes(("﻿" + buf.getvalue()).encode("utf-8"))

    # ---------- independent expected values ----------
    rates = {}
    for r in json.loads(RATES.read_text(encoding="utf-8"))["rates"]:
        rates[(r["insurer"], r["line_of_business"])] = Decimal(r["rate"])
    active = [p for p in policies if p["status"] == "Ativa"]

    def median(line: str, typ: str) -> Decimal:
        vals = sorted(p["annual"] for p in active if p["line"] == line and clients[p["client"]]["type"] == typ)
        return q(Decimal(statistics.median(vals)))

    def main_insurer(name: str) -> str:
        tot = {}
        for p in active:
            if p["client"] == name:
                tot[p["insurer"]] = tot.get(p["insurer"], Decimal(0)) + p["annual"]
        return sorted(tot.items(), key=lambda kv: (-kv[1], kv[0]))[0][0]

    def rate_for(ins: str, line: str) -> Decimal:
        lob = LOB[line]
        if (ins, lob) in rates:
            return rates[(ins, lob)]
        return min(v for (i, l_), v in rates.items() if l_ == lob)  # insurer doesn't sell it: lowest agreed rate

    def opp(key: str, rule: str, product: str, signals: int) -> dict:
        cid, name = seed_ids[key]
        typ = clients[name]["type"]
        prem = median(product, typ)
        rate = rate_for(main_insurer(name), product)
        return {"client_id": cid, "client_name": name, "rule": rule, "product": product, "est_premium": str(prem),
                "rate": str(rate), "commission": str(q(prem * rate)), "signals": signals}

    xs = {
        "as_of": AS_OF.isoformat(),
        "note": "Seeded cases. 'open' must be listed as opportunities with these exact values; 'retain_first' must be "
                "shown as retain-first (high churn risk) and excluded from the headline; decoys must have no open "
                "opportunity.",
        "open": [opp("X1", "auto_no_home", "Multirriscos Habitação", 4),
                 opp("D2", "home_no_life", "Vida", 3),
                 opp("X3", "workcomp_no_liability", "Responsabilidade Civil", 4),
                 opp("X3", "workcomp_no_property", "Multirriscos Empresa", 4),
                 opp("C3", "auto_no_home", "Multirriscos Habitação", 3),
                 opp("C6", "workcomp_no_property", "Multirriscos Empresa", 3),
                 opp("D4", "auto_no_home", "Multirriscos Habitação", 3)],
        "retain_first": [{"client_id": seed_ids["C1"][0], "client_name": seed_ids["C1"][1], "rule": "auto_no_home"},
                         {"client_id": seed_ids["C2"][0], "client_name": seed_ids["C2"][1], "rule": "home_no_life"}],
        "decoys": [{"client_id": seed_ids[k][0], "client_name": seed_ids[k][1], "reason": why} for k, why in [
            ("D1", "already holds car, home and life"), ("Y2", "company already holds liability and property"),
            ("Y4", "company already holds liability and property"),
            ("C4", "home policy cancelled 4 months ago: do not re-offer it; also high churn risk"),
            ("D3", "health-only client: no gap rule applies")]],
    }

    def at_risk(name: str) -> str:
        tot = Decimal(0)
        for p in active:
            if p["client"] == name:
                tot += q(p["annual"] * rate_for(p["insurer"], p["line"]))
        return str(tot)

    def flag(key: str, band: str, score: int, signals: list[str]) -> dict:
        cid, name = seed_ids[key]
        return {"client_id": cid, "client_name": name, "band": band, "score": score, "eur_at_risk": at_risk(name),
                "signals": sorted(signals)}

    ch = {
        "as_of": AS_OF.isoformat(),
        "note": "Every client in the book that should be medium or high risk (background clients are built to stay "
                "low). Decoys must stay low.",
        "flagged": [flag("C1", "high", 65, ["premium_up_20", "unpaid_1", "single_policy", "email_price"]),
                    flag("C2", "high", 70, ["cancelled_12m", "claim_12m", "email_cancel", "single_policy"]),
                    flag("C3", "medium", 45, ["premium_up_10", "claim_12m", "email_service"]),
                    flag("C4", "high", 70, ["premium_up_20", "unpaid_2", "cancelled_12m", "single_policy"]),
                    flag("C5", "medium", 40, ["premium_up_10", "unpaid_1", "short_tenure", "single_policy"]),
                    flag("C6", "medium", 35, ["premium_up_20", "claim_12m"])],
        "decoys": [{"client_id": seed_ids[k][0], "client_name": seed_ids[k][1], "reason": why} for k, why in [
            ("D1", "sent a neutral email (address change)"), ("D2", "premium up 8.8 %, below the 10 % threshold"),
            ("D3", "policy cancelled 15 months ago, outside the 12-month window"),
            ("D4", "claim + short tenure + single policy = 25 points, still low")]],
    }
    for path, obj in ((TRUTH_XS, xs), (TRUTH_CH, ch)):
        path.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"wrote {len(policies)} policies / {len(clients)} clients to {OUT.relative_to(ROOT)} + 2 truth files")


if __name__ == "__main__":
    main()
