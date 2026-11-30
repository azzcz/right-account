#!/usr/bin/env python3
"""Generate the Right Account synthetic dataset (period 2026-10).

Deterministic: fixed seed, no wall-clock values in content. Re-run any time:
    python scripts/generate_synth.py

Outputs (see data/FORMATS.md for the exact file formats):
    data/raw/recibos_cobrados_2026-10.csv          broker receipts export
    data/raw/atlantica_seguros_extrato_2026-10.pdf  PDF, full grid, portrait
    data/raw/lusitania_protecao_extrato_comissoes_2026-10.pdf  PDF, rules only, landscape, grouped by ramo
    data/raw/tejo_vida_nao_vida_comissoes_2026-10.xlsx  XLSX simple header
    data/raw/norte_mutua_extrato_2026-10.xlsx       XLSX merged title rows, header on row 6
    data/raw/algarve_garantia_comissoes_202610.csv  CSV ; Latin-1
    data/agreed_rates.json
    data/expected/ground_truth.json

All names (insurers, broker, clients, NIFs) are fictional.
"""
from __future__ import annotations

import csv
import datetime as dt
import json
import random
import re
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"
EXPECTED = ROOT / "data" / "expected"

SEED = 20261025
PERIOD = "2026-10"
BROKER = "Mediadora Silva & Filhos, Lda"
BROKER_NIF = "999 555 777 (fictício)"

ATL, LUS, TEJ, NOR, ALG = (
    "Atlântica Seguros",
    "Lusitânia Proteção",
    "Tejo Vida & Não Vida",
    "Norte Mútua",
    "Algarve Garantia",
)
INSURERS = [ATL, LUS, TEJ, NOR, ALG]

FILES = {
    ATL: "atlantica_seguros_extrato_2026-10.pdf",
    LUS: "lusitania_protecao_extrato_comissoes_2026-10.pdf",
    TEJ: "tejo_vida_nao_vida_comissoes_2026-10.xlsx",
    NOR: "norte_mutua_extrato_2026-10.xlsx",
    ALG: "algarve_garantia_comissoes_202610.csv",
}
RECEIPTS_FILE = "recibos_cobrados_2026-10.csv"

# Agreed commission rates (fractions). Only LOBs each insurer sells.
RATES = {
    ATL: {"auto": "0.1000", "home": "0.1800", "health": "0.1200", "life": "0.2000", "workers_comp": "0.0800", "liability": "0.1500"},
    LUS: {"auto": "0.0950", "home": "0.1700", "health": "0.1000", "life": "0.1500", "workers_comp": "0.0700", "liability": "0.1400"},
    TEJ: {"auto": "0.1100", "home": "0.1900", "health": "0.1200", "life": "0.2500", "workers_comp": "0.0900", "liability": "0.1600"},
    NOR: {"auto": "0.1200", "home": "0.2000", "health": "0.1100", "workers_comp": "0.0850", "liability": "0.1500"},
    ALG: {"auto": "0.0850", "home": "0.1600", "health": "0.1000", "workers_comp": "0.0750", "liability": "0.1300"},
}
N_RECEIPTS = {ATL: 55, LUS: 45, TEJ: 42, NOR: 35, ALG: 38}  # 215 total

LOB_BROKER = {"auto": "Automóvel", "home": "Multirriscos Habitação", "health": "Saúde", "life": "Vida",
              "workers_comp": "Acidentes de Trabalho", "liability": "Responsabilidade Civil"}
LOB_ATL = {"auto": "AUTO", "home": "MRH", "health": "SAU", "life": "VID", "workers_comp": "AT", "liability": "RC"}
LOB_LUS = {"auto": "AUTOMÓVEL", "home": "MULTIRRISCOS HABITAÇÃO", "health": "SAÚDE", "life": "VIDA",
           "workers_comp": "ACIDENTES DE TRABALHO", "liability": "RESPONSABILIDADE CIVIL"}
LOB_TEJ = {"auto": "Automóvel", "home": "Habitação", "health": "Saúde", "life": "Vida Risco",
           "workers_comp": "Acidentes Trabalho", "liability": "Resp. Civil"}
LOB_NOR = {"auto": "01 - Automóvel", "home": "02 - Multirriscos Habitação", "health": "03 - Saúde",
           "workers_comp": "04 - Acidentes de Trabalho", "liability": "05 - Responsabilidade Civil"}
LOB_ALG = {"auto": "Automóvel", "home": "Habitação", "health": "Saúde",
           "workers_comp": "Acidentes de Trabalho", "liability": "Responsabilidade Civil"}
LOB_ORDER = ["auto", "home", "health", "life", "workers_comp", "liability"]

LOB_WEIGHTS = {"auto": 38, "home": 24, "health": 14, "life": 9, "workers_comp": 8, "liability": 7}
PREMIUM_RANGE = {"auto": (160, 980), "home": (85, 520), "health": (45, 1450), "life": (110, 960),
                 "workers_comp": (480, 3900), "liability": (140, 1350)}
TAX_LOAD = {"auto": "0.165", "home": "0.118", "health": "0.050", "life": "0.020", "workers_comp": "0.132", "liability": "0.118"}

FIRST = ["Maria", "José", "Ana", "João", "Manuel", "Francisca", "António", "Rita", "Pedro", "Catarina", "Luís",
         "Sofia", "Rui", "Inês", "Carlos", "Beatriz", "Paulo", "Marta", "Nuno", "Helena", "Jorge", "Teresa",
         "Miguel", "Joana", "Fernando", "Cláudia", "Ricardo", "Patrícia", "Tiago", "Sandra", "Hugo", "Isabel",
         "Diogo", "Filipa", "Vasco", "Leonor", "Bruno", "Mariana", "Gonçalo", "Lurdes"]
MIDDLE = ["da Conceição", "dos Santos", "de Jesus", "Maria", "Manuel", "do Rosário", "da Silva", "Augusto",
          "de Fátima", "Luís", "Filipe", "Isabel", ""]
LAST = ["Ferreira", "Pereira", "Oliveira", "Costa", "Rodrigues", "Martins", "Sousa", "Fernandes", "Gonçalves",
        "Gomes", "Lopes", "Marques", "Alves", "Almeida", "Ribeiro", "Pinto", "Carvalho", "Teixeira", "Moreira",
        "Correia", "Mendes", "Nunes", "Soares", "Vieira", "Monteiro", "Cardoso", "Rocha", "Neves", "Coelho",
        "Cruz", "Cunha", "Pires", "Ramos", "Reis", "Simões", "Antunes", "Matos", "Fonseca", "Machado", "Araújo"]
BIZ_A = ["Padaria", "Café", "Oficina", "Construções", "Talho", "Farmácia", "Restaurante", "Transportes",
         "Carpintaria", "Clínica Dentária", "Mercearia", "Serralharia", "Pastelaria", "Lavandaria", "Gráfica"]
BIZ_B = ["Estrela", "Central", "do Largo", "Ribeirinha", "Nova Era", "Bela Vista", "do Mercado", "Sol Nascente",
         "Alvorada", "Primavera", "do Castelo", "Atlântico", "Serra Verde", "Avenida", "São João"]

CENT = Decimal("0.01")


def q(x) -> Decimal:
    return Decimal(x).quantize(CENT, rounding=ROUND_HALF_UP)


def pt_num(d: Decimal) -> str:
    """1234.5 -> '1.234,50'"""
    s = f"{q(d):,.2f}"
    return s.replace(",", "X").replace(".", ",").replace("X", ".")


def comma_num(d: Decimal) -> str:
    """1234.5 -> '1234,50'"""
    return f"{q(d):.2f}".replace(".", ",")


def pct_pts(rate: Decimal) -> Decimal:
    return (rate * 100).quantize(CENT)


# --------------------------------------------------------------------------- receipts
class Gen:
    def __init__(self):
        self.r = random.Random(SEED)
        self.used_names: set[str] = set()
        self.used_pol: set[str] = set()
        self.used_rec: set[str] = set()

    def person(self) -> str:
        while True:
            f = self.r.choice(FIRST)
            m = self.r.choice([x for x in MIDDLE if x != f])
            l1, l2 = self.r.sample(LAST, 2)
            n = " ".join(p for p in [f, m, l1, l2] if p)
            if n not in self.used_names:
                self.used_names.add(n)
                return n

    def company(self) -> str:
        while True:
            n = f"{self.r.choice(BIZ_A)} {self.r.choice(BIZ_B)}, Lda"
            if n not in self.used_names:
                self.used_names.add(n)
                return n

    def client(self, lob: str) -> str:
        if lob == "workers_comp" or (lob == "liability" and self.r.random() < 0.7):
            return self.company()
        return self.person()

    def policy(self, ins: str, lob: str) -> str:
        r = self.r
        while True:
            if ins == ATL:
                p = f"{dict(auto='AU', home='MR', health='SA', life='VI', workers_comp='AT', liability='RC')[lob]}-{r.randint(10000, 999999):07d}"
            elif ins == LUS:
                p = f"{r.randint(10_000_000, 99_999_999)}"
            elif ins == TEJ:
                p = f"TV{r.randint(100000, 999999)}"
            elif ins == NOR:
                p = f"NM{r.randint(1_000_000, 9_999_999)}"
            else:
                p = f"AG{r.randint(100000, 999999)}"
            if p not in self.used_pol:
                self.used_pol.add(p)
                return p

    def receipt_no(self, ins: str) -> str:
        r = self.r
        while True:
            if ins == ATL:
                x = f"26{r.randint(1_000_000, 9_999_999)}"
            elif ins == LUS:
                x = f"LPR{r.randint(1_000_000, 9_999_999)}"
            elif ins == TEJ:
                x = f"202610{r.randint(1000, 9999)}"
            elif ins == NOR:
                x = f"NMR26-{r.randint(10000, 99999)}"
            else:
                x = f"{r.randint(10_000_000, 99_999_999)}"
            if x not in self.used_rec:
                self.used_rec.add(x)
                return x

    def lob(self, ins: str) -> str:
        lobs = [l for l in LOB_ORDER if l in RATES[ins]]
        return self.r.choices(lobs, weights=[LOB_WEIGHTS[l] for l in lobs])[0]

    def frac(self, lob: str) -> str:
        if lob == "health":
            return self.r.choice(["Mensal", "Mensal", "Trimestral", "Anual"])
        if lob in ("workers_comp",):
            return self.r.choice(["Trimestral", "Semestral", "Anual"])
        return self.r.choices(["Anual", "Semestral", "Trimestral", "Mensal"], weights=[50, 20, 20, 10])[0]

    def premium(self, lob: str, frac: str) -> Decimal:
        lo, hi = PREMIUM_RANGE[lob]
        annual = Decimal(self.r.randint(lo * 100, hi * 100)) / 100
        div = {"Anual": 1, "Semestral": 2, "Trimestral": 4, "Mensal": 12}[frac]
        return q(annual / div) if div > 1 else q(annual)

    def date(self) -> dt.date:
        return dt.date(2026, 10, self.r.randint(1, 31))


def make_receipts(g: Gen) -> list[dict]:
    recs = []
    for ins in INSURERS:
        for _ in range(N_RECEIPTS[ins]):
            lob = g.lob(ins)
            frac = g.frac(lob)
            recs.append(dict(insurer=ins, lob=lob, policy=g.policy(ins, lob), receipt=g.receipt_no(ins),
                             client=g.client(lob), frac=frac, premium=g.premium(lob, frac), date=g.date()))
    return recs


def first_of(recs, ins, lob, exclude):
    for r in recs:
        if r["insurer"] == ins and r["lob"] == lob and r["receipt"] not in exclude:
            return r
    raise RuntimeError(f"no receipt for {ins}/{lob}")


def rate_of(ins, lob) -> Decimal:
    return Decimal(RATES[ins][lob])


# --------------------------------------------------------------------------- scenario
def build():
    g = Gen()
    recs = make_receipts(g)
    taken: set[str] = set()

    def pick(ins, lob, premium=None, frac=None):
        try:
            r = first_of(recs, ins, lob, taken)
        except RuntimeError:  # convert a spare auto receipt into the needed line of business
            r = first_of(recs, ins, "auto", taken)
            g.used_pol.discard(r["policy"])
            r.update(lob=lob, policy=g.policy(ins, lob), client=g.client(lob))
        taken.add(r["receipt"])
        if premium is not None:
            r["premium"] = q(premium)
        if frac is not None:
            r["frac"] = frac
        return r

    # Noise case: same policy, two distinct receipts (late Sept receipt + Oct receipt), health monthly.
    split = pick(ATL, "health", premium="64.20", frac="Mensal")
    twin = dict(split)
    twin["receipt"] = g.receipt_no(ATL)
    twin["date"] = dt.date(2026, 10, 3)
    split["date"] = dt.date(2026, 10, 28)
    recs.insert(recs.index(split) + 1, twin)
    taken.add(twin["receipt"])

    errors = []   # (type, receipt_dict or None, kwargs)
    # statement overrides keyed by receipt number
    ov: dict[str, dict] = {}
    omit: set[str] = set()
    dups: list[str] = []
    extra_lines: dict[str, list[dict]] = {i: [] for i in INSURERS}

    def err(t, ins, pol, rec, delta, note):
        errors.append(dict(type=t, insurer=ins, policy_number=pol, receipt_number=rec,
                           expected_delta_eur=f"{q(delta):.2f}", note=note))

    # --- missing_commission (4)
    for ins, lob, prem, note in [
        (ATL, "workers_comp", "5860.00", "Recibo AT trimestral cobrado e não incluído no extrato."),
        (LUS, "home", "486.30", "Recibo MRH cobrado em outubro sem linha no extrato."),
        (TEJ, "life", "1840.00", "Recibo Vida Risco anual em falta no extrato."),
        (ALG, "auto", "742.80", "Recibo automóvel cobrado no fim do mês, ausente do extrato."),
    ]:
        r = pick(ins, lob, prem, frac="Anual" if lob != "workers_comp" else "Trimestral")
        omit.add(r["receipt"])
        err("missing_commission", ins, r["policy"], r["receipt"], r["premium"] * rate_of(ins, lob), note)

    # --- rate_mismatch (3): statement uses a lower rate, arithmetic consistent
    for ins, lob, prem, stated, note in [
        (ATL, "home", "612.40", "0.1500", "Taxa aplicada 15% em vez dos 18% acordados (MRH)."),
        (NOR, "workers_comp", "3850.00", "0.0700", "Taxa aplicada 7% em vez de 8,5% acordados (AT)."),
        (TEJ, "health", "1260.00", "0.1000", "Taxa de 10% aplicada; acordado 12% em Saúde."),
    ]:
        r = pick(ins, lob, prem, frac="Anual")
        sr = Decimal(stated)
        ov[r["receipt"]] = dict(rate=sr, commission=q(r["premium"] * sr))
        err("rate_mismatch", ins, r["policy"], r["receipt"],
            q(r["premium"] * rate_of(ins, lob)) - q(r["premium"] * sr), note)

    # --- amount_mismatch (2): stated rate correct, amount wrong
    r = pick(LUS, "auto", "864.50", frac="Anual")
    correct = q(r["premium"] * rate_of(LUS, "auto"))           # 82.13
    stated = correct - Decimal("54.00")                          # 28.13
    ov[r["receipt"]] = dict(commission=stated)
    err("amount_mismatch", LUS, r["policy"], r["receipt"], correct - stated,
        "Comissão 28,13 € não corresponde a 9,5% de 864,50 € (82,13 €).")
    r = pick(ALG, "liability", "1140.00", frac="Anual")
    correct = q(r["premium"] * rate_of(ALG, "liability"))      # 148.20
    stated = Decimal("184.20")
    ov[r["receipt"]] = dict(commission=stated)
    err("amount_mismatch", ALG, r["policy"], r["receipt"], correct - stated,
        "Dígitos trocados: 184,20 € pagos em vez de 148,20 € (seguradora pagou a mais).")

    # --- premium_mismatch (2): statement uses an outdated premium
    for ins, lob, rprem, sprem, note in [
        (NOR, "auto", "920.00", "760.00", "Extrato usa prémio anterior à alteração de capital (760,00 € vs 920,00 €)."),
        (ATL, "liability", "1480.00", "1295.00", "Prémio no extrato 1.295,00 € vs 1.480,00 € cobrado."),
    ]:
        r = pick(ins, lob, rprem, frac="Anual")
        sp = Decimal(sprem)
        sc = q(sp * rate_of(ins, lob))
        ov[r["receipt"]] = dict(premium=sp, commission=sc)
        err("premium_mismatch", ins, r["policy"], r["receipt"], q(r["premium"] * rate_of(ins, lob)) - sc, note)

    # --- duplicate_line (2)
    for ins, lob, note in [(TEJ, "auto", "Recibo listado duas vezes no extrato."),
                           (LUS, "home", "Linha repetida noutra página do extrato.")]:
        r = pick(ins, lob)
        dups.append(r["receipt"])
        err("duplicate_line", ins, r["policy"], r["receipt"], -q(r["premium"] * rate_of(ins, lob)), note)

    # --- unknown_policy (2): line with no receipt in broker export
    for ins, lob, prem, note in [(NOR, "home", "348.90", "Apólice não existe na carteira do mediador."),
                                 (ALG, "health", "96.50", "Recibo pago diretamente à seguradora / apólice desconhecida.")]:
        pol, rno, cl = g.policy(ins, lob), g.receipt_no(ins), g.client(lob)
        p = Decimal(prem)
        c = q(p * rate_of(ins, lob))
        extra_lines[ins].append(dict(insurer=ins, lob=lob, policy=pol, receipt=rno, client=cl, frac="Anual",
                                     premium=p, date=dt.date(2026, 10, 14), rate=rate_of(ins, lob), commission=c))
        err("unknown_policy", ins, pol, rno, -c, note)

    # --- noise cases (must NOT be flagged)
    noise = []
    r = pick(ATL, "auto")
    num = r["policy"].split("-")[1].lstrip("0")
    ov[r["receipt"]] = dict(policy=f"AU{num}", receipt="", client=r["client"].replace(" da ", " ").replace(" dos ", " ").replace(" de ", " ") if any(x in r["client"] for x in (" da ", " dos ", " de ")) else r["client"])
    noise.append(dict(id="N-01", kind="policy_format", insurer=ATL, receipt_number=r["receipt"],
                      receipt_policy_number=r["policy"], statement_policy_number=f"AU{num}",
                      statement_receipt_number="", note="Sem n.º de recibo no extrato; apólice sem hífen nem zeros à esquerda. Deve casar por fuzzy (apólice normalizada + nome + prémio)."))
    r = pick(LUS, "auto")
    p = r["policy"]
    shown = f"00{p[:2]} {p[2:5]} {p[5:]}"
    ov[r["receipt"]] = dict(policy=shown, receipt="")
    noise.append(dict(id="N-02", kind="policy_format", insurer=LUS, receipt_number=r["receipt"],
                      receipt_policy_number=p, statement_policy_number=shown, statement_receipt_number="",
                      note="Apólice com zeros à esquerda e espaços; sem recibo. Deve casar por fuzzy."))
    r = pick(ALG, "home")
    p = r["policy"]
    shown = f"ag {p[2:5]} {p[5:]}"
    ov[r["receipt"]] = dict(policy=shown, receipt="", client=r["client"].upper())
    noise.append(dict(id="N-03", kind="policy_format", insurer=ALG, receipt_number=r["receipt"],
                      receipt_policy_number=p, statement_policy_number=shown, statement_receipt_number="",
                      note="Apólice em minúsculas com espaços, nome em maiúsculas; sem recibo. Deve casar por fuzzy (comparar nomes sem diferenciar maiúsculas)."))
    r = pick(TEJ, "home")
    c = q(r["premium"] * rate_of(TEJ, "home")) + CENT
    ov[r["receipt"]] = dict(commission=c)
    noise.append(dict(id="N-04", kind="rounding_within_tolerance", insurer=TEJ, receipt_number=r["receipt"],
                      receipt_policy_number=r["policy"], statement_policy_number=r["policy"],
                      statement_receipt_number=r["receipt"],
                      note="Comissão difere 0,01 € do cálculo (arredondamento da seguradora); tolerância 0,02 €."))
    noise.append(dict(id="N-05", kind="same_policy_two_receipts", insurer=ATL,
                      receipt_number=f"{split['receipt']}|{twin['receipt']}",
                      receipt_policy_number=split["policy"], statement_policy_number=split["policy"],
                      statement_receipt_number=f"{split['receipt']}|{twin['receipt']}",
                      note="Mesma apólice (Saúde mensal) com dois recibos distintos no mês (setembro em atraso + outubro). Não é duplicado."))

    # --- statement lines
    lines: dict[str, list[dict]] = {i: [] for i in INSURERS}
    for r in recs:
        if r["receipt"] in omit:
            continue
        rate = rate_of(r["insurer"], r["lob"])
        ln = dict(r, rate=rate, commission=q(r["premium"] * rate))
        ln.update(ov.get(r["receipt"], {}))
        lines[r["insurer"]].append(ln)
    for ins in INSURERS:
        lines[ins].extend(extra_lines[ins])

    # ordering per insurer (realistic, and duplicates placed away from originals)
    lines[ATL].sort(key=lambda l: (LOB_ORDER.index(l["lob"]), l["policy"]))
    lines[LUS].sort(key=lambda l: (LOB_ORDER.index(l["lob"]), l["date"], l["receipt"] or "~"))
    lines[TEJ].sort(key=lambda l: l["receipt"])
    lines[NOR].sort(key=lambda l: l["policy"])
    lines[ALG].sort(key=lambda l: (l["date"], l["policy"]))
    for rno in dups:
        for ins in INSURERS:
            src = [l for l in lines[ins] if l["receipt"] == rno]
            if src:
                d = dict(src[0])
                if ins == LUS:  # put at end of its section (likely on another page)
                    idx = max(i for i, l in enumerate(lines[ins]) if l["lob"] == d["lob"]) + 1
                else:
                    idx = len(lines[ins]) - 3
                lines[ins].insert(idx, d)

    for i, e in enumerate(errors, 1):
        e["id"] = f"GT-{i:02d}"
    errors = [{k: e[k] for k in ["id", "type", "insurer", "policy_number", "receipt_number", "expected_delta_eur", "note"]} for e in errors]
    return recs, lines, errors, noise


# --------------------------------------------------------------------------- writers
def write_receipts(recs):
    path = RAW / RECEIPTS_FILE
    rows = sorted(recs, key=lambda r: (r["date"], r["insurer"], r["receipt"]))
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f, delimiter=";", lineterminator="\r\n")
        w.writerow(["Companhia", "Apólice", "Recibo", "Tomador", "Ramo", "Fracionamento", "Prémio Comercial",
                    "Prémio Total", "Data Cobrança", "Estado", "Período"])
        for r in rows:
            total = q(r["premium"] * (1 + Decimal(TAX_LOAD[r["lob"]])))
            w.writerow([r["insurer"], r["policy"], r["receipt"], r["client"], LOB_BROKER[r["lob"]], r["frac"],
                        comma_num(r["premium"]), comma_num(total), r["date"].strftime("%d/%m/%Y"), "Cobrado", PERIOD])


def write_algarve(lines):
    path = RAW / FILES[ALG]
    with open(path, "w", encoding="latin-1", newline="") as f:
        w = csv.writer(f, delimiter=";", lineterminator="\r\n")
        w.writerow(["Ramo", "Apolice", "Recibo", "Cliente", "Dt Cobranca", "Premio", "Taxa Com", "Comissao"])
        for l in lines:
            w.writerow([LOB_ALG[l["lob"]], l["policy"], l["receipt"], l["client"], l["date"].strftime("%d-%m-%Y"),
                        comma_num(l["premium"]), comma_num(pct_pts(l["rate"])), comma_num(l["commission"])])
        w.writerow(["TOTAL", "", "", "", "", comma_num(sum(l["premium"] for l in lines)), "",
                    comma_num(sum(l["commission"] for l in lines))])


def _fix_props(wb):
    fixed = dt.datetime(2026, 11, 2, 9, 0, 0)
    wb.properties.created = fixed
    wb.properties.modified = fixed
    wb.properties.creator = "Sistema de Extratos"


def _save_xlsx(wb, path):
    """Save with fixed zip entry timestamps so the bytes are reproducible."""
    import io
    import zipfile
    buf = io.BytesIO()
    wb.save(buf)
    zin = zipfile.ZipFile(io.BytesIO(buf.getvalue()))
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zout:
        for item in zin.infolist():
            zi = zipfile.ZipInfo(item.filename, date_time=(2026, 11, 2, 9, 0, 0))
            zi.compress_type = zipfile.ZIP_DEFLATED
            data = zin.read(item.filename)
            if item.filename == "docProps/core.xml":  # openpyxl stamps 'modified' with now() on save
                data = re.sub(rb"(<dcterms:modified[^>]*>)[^<]*", rb"\g<1>2026-11-02T09:00:00Z", data)
            zout.writestr(zi, data)


def write_tejo(lines):
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill
    wb = Workbook()
    _fix_props(wb)
    ws = wb.active
    ws.title = "Comissões"
    hdr = ["Período", "Apólice", "Recibo", "Tomador do Seguro", "Ramo", "Data Emissão", "Prémio Comercial",
           "Taxa Comissão", "Comissão"]
    ws.append(hdr)
    for c in ws[1]:
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = PatternFill("solid", fgColor="1F5C99")
    for l in lines:
        ws.append([PERIOD, l["policy"], l["receipt"], l["client"], LOB_TEJ[l["lob"]],
                   l["date"] - dt.timedelta(days=12), float(l["premium"]), float(l["rate"]), float(l["commission"])])
        row = ws.max_row
        ws.cell(row, 6).number_format = "dd/mm/yyyy"
        ws.cell(row, 7).number_format = "#,##0.00"
        ws.cell(row, 8).number_format = "0.00%"
        ws.cell(row, 9).number_format = "#,##0.00"
    ws.append([])
    ws.append([None, "TOTAL", None, None, None, None, float(sum(l["premium"] for l in lines)), None,
               float(sum(l["commission"] for l in lines))])
    for c in ws[ws.max_row]:
        c.font = Font(bold=True)
    ws.cell(ws.max_row, 7).number_format = "#,##0.00"
    ws.cell(ws.max_row, 9).number_format = "#,##0.00"
    for col, w in zip("ABCDEFGHI", [9, 11, 13, 38, 18, 13, 16, 14, 12]):
        ws.column_dimensions[col].width = w
    ws.freeze_panes = "A2"
    _save_xlsx(wb, RAW / FILES[TEJ])


def _months(frac):
    return {"Anual": 12, "Semestral": 6, "Trimestral": 3, "Mensal": 1}[frac]


def write_norte(lines):
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill, Border, Side
    wb = Workbook()
    _fix_props(wb)
    ws = wb.active
    ws.title = "Extrato Mediador"
    titles = ["NORTE MÚTUA - Mútua de Seguros", "Extrato de Comissões de Mediação",
              f"Mediador: {BROKER} | NIF {BROKER_NIF}", "Período: 01/10/2026 a 31/10/2026"]
    for i, t in enumerate(titles, 1):
        ws.cell(i, 1, t)
        ws.merge_cells(start_row=i, start_column=1, end_row=i, end_column=9)
        ws.cell(i, 1).font = Font(bold=(i <= 2), size=14 if i == 1 else 11, color="0B3D2E")
        ws.cell(i, 1).alignment = Alignment(horizontal="center")
    hdr = ["Nº Apólice", "Nº Recibo", "Segurado", "Ramo", "Início Período", "Fim Período", "Prémio Simples",
           "Comissão (%)", "Valor Comissão"]
    thin = Side(style="thin", color="999999")
    for j, h in enumerate(hdr, 1):
        c = ws.cell(6, j, h)
        c.font = Font(bold=True)
        c.fill = PatternFill("solid", fgColor="D9EAD3")
        c.border = Border(bottom=thin, top=thin)
    row = 7
    for l in lines:
        start = dt.date(2026, 10, 1)
        m = _months(l["frac"])
        y, mo = divmod(9 + m, 12)
        end = dt.date(2026 + y, mo + 1, 1) - dt.timedelta(days=1)
        vals = [l["policy"], l["receipt"], l["client"], LOB_NOR[l["lob"]], start, end, float(l["premium"]),
                float(pct_pts(l["rate"])), float(l["commission"])]
        for j, v in enumerate(vals, 1):
            c = ws.cell(row, j, v)
            if j in (5, 6):
                c.number_format = "dd/mm/yyyy"
            elif j in (7, 9):
                c.number_format = "#,##0.00"
            elif j == 8:
                c.number_format = "0.00"
        row += 1
    row += 1
    ws.cell(row, 1, "Total do Extrato").font = Font(bold=True)
    ws.cell(row, 7, float(sum(l["premium"] for l in lines))).number_format = "#,##0.00"
    ws.cell(row, 9, float(sum(l["commission"] for l in lines))).number_format = "#,##0.00"
    ws.cell(row, 7).font = ws.cell(row, 9).font = Font(bold=True)
    row += 2
    ws.cell(row, 1, "Valores em EUR. Comissões isentas de IVA (art.º 9.º, n.º 28 do CIVA). Documento gerado automaticamente.")
    for col, w in zip("ABCDEFGHI", [14, 14, 36, 28, 14, 14, 15, 13, 15]):
        ws.column_dimensions[col].width = w
    rs = wb.create_sheet("Resumo")
    rs.append(["Resumo do extrato", None])
    rs.append(["N.º de recibos", len(lines)])
    rs.append(["Total prémios", float(sum(l["premium"] for l in lines))])
    rs.append(["Total comissões", float(sum(l["commission"] for l in lines))])
    rs.append(["Data de liquidação", dt.date(2026, 11, 10)])
    rs.cell(5, 2).number_format = "dd/mm/yyyy"
    _save_xlsx(wb, RAW / FILES[NOR])


# ---- PDFs
def _pdf_common():
    from reportlab import rl_config
    rl_config.invariant = 1  # deterministic bytes (no timestamps / random ids)


def _chunks(seq, n):
    return [seq[i:i + n] for i in range(0, len(seq), n)]


def write_atlantica(lines):
    _pdf_common()
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas
    from reportlab.platypus import Table, TableStyle

    W, H = A4
    path = RAW / FILES[ATL]
    c = canvas.Canvas(str(path), pagesize=A4, invariant=1)
    c.setTitle("Extrato de Comissões - Atlântica Seguros - 2026-10")
    c.setAuthor("Atlântica Seguros (fictícia)")
    hdr = ["Apólice", "Recibo", "Tomador", "Ramo", "Prémio (€)", "Taxa (%)", "Comissão (€)"]
    rows = [[l["policy"], l["receipt"], l["client"], LOB_ATL[l["lob"]], pt_num(l["premium"]),
             pt_num(pct_pts(l["rate"])), pt_num(l["commission"])] for l in lines]
    tot_p, tot_c = sum(l["premium"] for l in lines), sum(l["commission"] for l in lines)
    pages = _chunks(rows, 36)
    navy = colors.HexColor("#0E2A47")
    for pi, chunk in enumerate(pages, 1):
        last = pi == len(pages)
        # header block
        c.setFillColor(navy)
        c.rect(0, H - 70, W, 70, stroke=0, fill=1)
        c.setFillColor(colors.white)
        c.setFont("Helvetica-Bold", 16)
        c.drawString(40, H - 38, "Atlântica Seguros, S.A.")
        c.setFont("Helvetica", 8)
        c.drawString(40, H - 54, "Av. do Oceano Fictício, 100 · 1000-000 Lisboa · NIF: 999 000 101 (fictício)")
        c.setFont("Helvetica-Bold", 13)
        c.drawRightString(W - 40, H - 38, "Extrato de Comissões")
        c.setFont("Helvetica", 9)
        c.drawRightString(W - 40, H - 54, "Período: 2026-10")
        c.setFillColor(colors.black)
        c.setFont("Helvetica", 8.5)
        c.drawString(40, H - 92, f"Mediador: {BROKER}  ·  NIF: {BROKER_NIF}  ·  Código mediador: ATL-000417")
        c.drawString(40, H - 105, "Data de emissão: 05/11/2026  ·  Moeda: EUR  ·  Documento n.º EC-2026-10-000417")
        data = [hdr] + chunk
        if last:
            data.append(["TOTAL", "", "", "", pt_num(tot_p), "", pt_num(tot_c)])
        t = Table(data, colWidths=[68, 62, 182, 38, 66, 44, 60], rowHeights=15)
        st = [("FONT", (0, 0), (-1, 0), "Helvetica-Bold", 7.5),
              ("FONT", (0, 1), (-1, -1), "Helvetica", 7.5),
              ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#DCE6F1")),
              ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#7F8FA6")),
              ("ALIGN", (4, 0), (6, -1), "RIGHT"),
              ("VALIGN", (0, 0), (-1, -1), "MIDDLE")]
        if last:
            st += [("FONT", (0, -1), (-1, -1), "Helvetica-Bold", 7.5),
                   ("BACKGROUND", (0, -1), (-1, -1), colors.HexColor("#F2F2F2"))]
        t.setStyle(TableStyle(st))
        tw, th = t.wrapOn(c, W, H)
        top = H - 120
        t.drawOn(c, 40, top - th)
        if last:
            y = top - th - 24
            c.setFont("Helvetica", 9)
            c.drawString(40, y, f"Total de comissões: {pt_num(tot_c)} €")
            c.drawString(40, y - 13, "IVA: Isento (art.º 9.º, n.º 28 do CIVA)")
            c.setFont("Helvetica-Bold", 9)
            c.drawString(40, y - 26, f"Valor a liquidar: {pt_num(tot_c)} €")
            c.setFont("Helvetica", 7)
            c.drawString(40, y - 46, "Liquidação por transferência bancária até 15/11/2026. Reclamações no prazo de 30 dias.")
        c.setFont("Helvetica", 7)
        c.setFillColor(colors.HexColor("#555555"))
        c.drawString(40, 28, "Atlântica Seguros, S.A. — entidade fictícia para fins de demonstração.")
        c.drawRightString(W - 40, 28, f"Página {pi} de {len(pages)}")
        c.setFillColor(colors.black)
        c.showPage()
    c.save()


def write_lusitania(lines):
    _pdf_common()
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.pdfgen import canvas
    from reportlab.platypus import Table, TableStyle

    W, H = landscape(A4)
    path = RAW / FILES[LUS]
    c = canvas.Canvas(str(path), pagesize=(W, H), invariant=1)
    c.setTitle("Extrato de Comissões de Mediação - Lusitânia Proteção - Outubro 2026")
    hdr = ["Data Cobr.", "N.º Recibo", "N.º Apólice", "Tomador do Seguro", "Fracc.", "Prémio Comercial", "% Com.", "Comissão"]
    # flatten into typed rows
    rows = []  # (kind, cells)
    for lob in LOB_ORDER:
        sec = [l for l in lines if l["lob"] == lob]
        if not sec:
            continue
        rows.append(("section", [LOB_LUS[lob], "", "", "", "", "", "", ""]))
        for l in sec:
            rows.append(("data", [l["date"].strftime("%d/%m/%Y"), l["receipt"], l["policy"], l["client"], l["frac"],
                                  pt_num(l["premium"]), pt_num(pct_pts(l["rate"])) + "%", pt_num(l["commission"])]))
        rows.append(("subtotal", [f"Subtotal {LOB_LUS[lob]}", "", "", "", "", pt_num(sum(l["premium"] for l in sec)), "",
                                  pt_num(sum(l["commission"] for l in sec))]))
    rows.append(("total", ["TOTAL GERAL", "", "", "", "", pt_num(sum(l["premium"] for l in lines)), "",
                           pt_num(sum(l["commission"] for l in lines))]))
    pages = _chunks(rows, 24)
    green = colors.HexColor("#1B5E4B")
    for pi, chunk in enumerate(pages, 1):
        c.setFont("Helvetica-Bold", 15)
        c.setFillColor(green)
        c.drawString(36, H - 40, "Lusitânia Proteção - Companhia de Seguros, S.A.")
        c.setFillColor(colors.black)
        c.setFont("Helvetica", 8)
        c.drawString(36, H - 53, "Rua da Proteção Fictícia, 25 · 4000-000 Porto · NIF 999 000 202 (fictício) · Capital social 10.000.000,00 €")
        c.setFont("Helvetica-Bold", 12)
        c.drawRightString(W - 36, H - 40, "Extrato de Comissões de Mediação")
        c.setFont("Helvetica", 9)
        c.drawRightString(W - 36, H - 53, "Período de referência: Outubro 2026 (2026-10)")
        c.setStrokeColor(green)
        c.setLineWidth(1.2)
        c.line(36, H - 62, W - 36, H - 62)
        c.setFont("Helvetica", 8.5)
        c.drawString(36, H - 76, f"Mediador: {BROKER} · NIF {BROKER_NIF} · Ref. mediador LP-88213")
        data = [hdr] + [cells for _, cells in chunk]
        t = Table(data, colWidths=[62, 78, 82, 230, 62, 90, 58, 74], rowHeights=16)
        st = [("FONT", (0, 0), (-1, 0), "Helvetica-Bold", 8),
              ("FONT", (0, 1), (-1, -1), "Helvetica", 8),
              ("LINEABOVE", (0, 0), (-1, 0), 1, green),
              ("LINEBELOW", (0, 0), (-1, 0), 1, green),
              ("LINEBELOW", (0, 1), (-1, -1), 0.3, colors.HexColor("#B7C9C1")),
              ("ALIGN", (5, 0), (7, -1), "RIGHT"),
              ("VALIGN", (0, 0), (-1, -1), "MIDDLE")]
        for ri, (kind, _) in enumerate(chunk, 1):
            if kind == "section":
                st += [("FONT", (0, ri), (0, ri), "Helvetica-Bold", 8),
                       ("BACKGROUND", (0, ri), (-1, ri), colors.HexColor("#E3EFEA"))]
            elif kind in ("subtotal", "total"):
                st += [("FONT", (0, ri), (-1, ri), "Helvetica-Bold", 8),
                       ("LINEABOVE", (0, ri), (-1, ri), 0.8, green)]
        t.setStyle(TableStyle(st))
        tw, th = t.wrapOn(c, W, H)
        t.drawOn(c, 36, H - 90 - th)
        c.setFont("Helvetica", 7)
        c.setFillColor(colors.HexColor("#555555"))
        c.drawString(36, 22, "Comissões isentas de IVA (art.º 9.º, n.º 28 do CIVA). Entidade fictícia — dados de demonstração.")
        c.drawRightString(W - 36, 22, f"Pág. {pi}/{len(pages)}")
        c.setFillColor(colors.black)
        c.showPage()
    c.save()


def write_rates():
    out = {"broker": BROKER, "valid_from": "2026-01-01", "currency": "EUR",
           "rates": [{"insurer": i, "line_of_business": l, "rate": RATES[i][l]} for i in INSURERS for l in LOB_ORDER if l in RATES[i]]}
    (ROOT / "data" / "agreed_rates.json").write_text(json.dumps(out, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def write_ground_truth(errors, noise, recs, lines):
    pos = sum(Decimal(e["expected_delta_eur"]) for e in errors if Decimal(e["expected_delta_eur"]) > 0)
    neg = -sum(Decimal(e["expected_delta_eur"]) for e in errors if Decimal(e["expected_delta_eur"]) < 0)
    by_type: dict[str, int] = {}
    for e in errors:
        by_type[e["type"]] = by_type.get(e["type"], 0) + 1
    per_ins = []
    for i in INSURERS:
        per_ins.append(dict(insurer=i, file=FILES[i], receipts=sum(1 for r in recs if r["insurer"] == i),
                            statement_lines=len(lines[i]),
                            statement_premium_total=f"{sum(l['premium'] for l in lines[i]):.2f}",
                            statement_commission_total=f"{sum(l['commission'] for l in lines[i]):.2f}"))
    gt = dict(period=PERIOD, seed=SEED, broker=BROKER,
              delta_convention="positive = owed to broker; see data/FORMATS.md section 8",
              errors=errors, noise_cases=noise,
              summary=dict(total_owed_to_broker=f"{pos:.2f}", total_overpaid_by_insurer=f"{neg:.2f}",
                           error_count=len(errors), errors_by_type=by_type, receipts=len(recs)),
              per_insurer=per_ins)
    (EXPECTED / "ground_truth.json").write_text(json.dumps(gt, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return pos, neg


def main():
    RAW.mkdir(parents=True, exist_ok=True)
    EXPECTED.mkdir(parents=True, exist_ok=True)
    recs, lines, errors, noise = build()
    write_receipts(recs)
    write_atlantica(lines[ATL])
    write_lusitania(lines[LUS])
    write_tejo(lines[TEJ])
    write_norte(lines[NOR])
    write_algarve(lines[ALG])
    write_rates()
    pos, neg = write_ground_truth(errors, noise, recs, lines)
    assert Decimal("800") <= pos <= Decimal("2500"), pos
    print(f"receipts={len(recs)} lines=" + ",".join(f"{i.split()[0]}:{len(lines[i])}" for i in INSURERS))
    print(f"errors={len(errors)} owed_to_broker={pos:.2f} overpaid_by_insurer={neg:.2f}")


if __name__ == "__main__":
    main()
