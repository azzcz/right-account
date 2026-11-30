"""Cross-sell and Retention modules: truth files, rules, exclusions, money, parsing, AI guards, API."""
import json
from datetime import date
from decimal import Decimal as D

import pytest
from fastapi.testclient import TestClient

from api.main import app
from connectors.email_inbox import DEMO_INBOX, DemoInbox
from core import book as bk
from core import churn, crosssell
from core.book import BookError, default_rates, euro_figures, load_demo_book, parse_book

ROOT = bk.ROOT
XS_TRUTH = json.loads((ROOT / "data/expected/crosssell_truth.json").read_text(encoding="utf-8"))
CH_TRUTH = json.loads((ROOT / "data/expected/churn_truth.json").read_text(encoding="utf-8"))
client = TestClient(app)


@pytest.fixture(scope="module")
def demo():
    b, rates, msgs = load_demo_book(), default_rates(), DemoInbox().fetch_messages("2026-10")
    ch = churn.analyse(b, rates, msgs)
    return b, rates, msgs, ch, crosssell.analyse(b, rates, ch)


# ---------------------------------------------------------------- data consistency
def test_book_is_consistent_with_receipts():
    import csv
    import io
    rec = list(csv.DictReader(io.StringIO((ROOT / "data/raw/recibos_cobrados_2026-10.csv").read_text("utf-8-sig")),
                              delimiter=";"))
    b = load_demo_book()
    pols = {(p.insurer, p.policy): p for p in b.policies}
    per_year = {"Mensal": 12, "Trimestral": 4, "Semestral": 2, "Anual": 1}
    for r in rec:
        p = pols[(r["Companhia"], r["Apólice"])]
        assert p.client_name == r["Tomador"] and p.line == r["Ramo"] and p.active
        assert p.premium == D(r["Prémio Comercial"].replace(",", ".")) * per_year[r["Fracionamento"]]
    assert b.as_of == date(2026, 10, 31) and not b.warnings


def test_generators_are_deterministic(tmp_path):
    import subprocess
    import sys
    before = [(ROOT / p).read_bytes() for p in ("data/raw/carteira_apolices_2026-10.csv",
                                               "data/expected/crosssell_truth.json", "data/expected/churn_truth.json")]
    subprocess.run([sys.executable, str(ROOT / "scripts/generate_book.py")], check=True, capture_output=True)
    after = [(ROOT / p).read_bytes() for p in ("data/raw/carteira_apolices_2026-10.csv",
                                              "data/expected/crosssell_truth.json", "data/expected/churn_truth.json")]
    assert before == after


# ---------------------------------------------------------------- churn
def test_churn_matches_truth_exactly(demo):
    *_, ch, _ = demo
    flagged = {r.client_id: r for r in ch.clients if r.band in ("high", "medium")}
    assert set(flagged) == {f["client_id"] for f in CH_TRUTH["flagged"]}  # precision = recall = 1 on the full book
    for f in CH_TRUTH["flagged"]:
        r = flagged[f["client_id"]]
        assert (r.band, r.score, r.eur_at_risk) == (f["band"], f["score"], D(f["eur_at_risk"]))
        assert sorted(s.code for s in r.signals) == f["signals"]
        assert r.score == sum(s.points for s in r.signals)  # every point is explained
    for d in CH_TRUTH["decoys"]:
        assert d["client_id"] not in flagged


def test_churn_headline_and_actions(demo):
    *_, ch, _ = demo
    assert (ch.n_high, ch.n_medium) == (3, 3)
    assert ch.eur_at_risk_flagged == sum((r.eur_at_risk for r in ch.clients if r.band != "low"), D(0))
    acts = {r.client_name.split()[0]: r.action for r in ch.clients if r.band != "low"}
    assert acts["Teresa"] == "call" and acts["Paulo"] == "call" and acts["Rui"] == "review_premium"
    rui = next(r for r in ch.clients if r.client_name.startswith("Rui Manuel Tavares"))
    assert "493,87 €" in rui.draft_pt and "612,40 €" in rui.draft_pt and rui.draft_pt.startswith("Assunto:")
    assert "Exmo(a)." in rui.draft_pt and "€493.87" in rui.draft_en
    assert ch.emails_matched == 4 and ch.email_method == "keywords"


@pytest.mark.parametrize("text,expected", [
    ("Podem enviar o formulário de anulação?", ["cancel"]),
    ("Não quero cancelar, só mudar a morada.", []),
    ("O seguro está muito caro, já me ofereceram mais barato", ["price"]),
    ("Venho apresentar uma reclamação", ["service"]),
    ("Caro Sr. Silva, segue a fotografia do carro.", []),
    ("I want to cancel my policy, it is too expensive", ["cancel", "price"]),
    ("Mudei de casa, podem atualizar a morada?", []),
])
def test_keyword_classifier(text, expected):
    assert churn.classify_keywords(text) == expected


def test_health_line_is_never_a_signal(demo):
    *_, ch, _ = demo
    codes = {s.code for r in ch.clients for s in r.signals}
    assert codes <= set(churn.POINTS) and not any("health" in c or "saude" in c for c in codes)


def test_ai_classifier_used_and_falls_back(monkeypatch, demo):
    b, rates, msgs, *_ = demo
    monkeypatch.setattr(bk._llm, "complete", lambda *a, **k: '["service"]')
    r = churn.analyse(b, rates, msgs, ai_cfg=object())
    assert r.email_method == "ai" and all(e.method == "ai" and e.intents == ["service"] for e in r.emails)

    def boom(*a, **k):
        raise RuntimeError("down")
    monkeypatch.setattr(bk._llm, "complete", boom)
    r = churn.analyse(b, rates, msgs, ai_cfg=object())
    assert all(e.method == "keywords (AI unavailable)" for e in r.emails)
    monkeypatch.setattr(bk._llm, "complete", lambda *a, **k: '["delete everything"]')  # invalid label -> fallback
    r = churn.analyse(b, rates, msgs, ai_cfg=object())
    assert {i for e in r.emails for i in e.intents} == {"cancel", "price", "service"}


def test_email_from_unknown_or_ambiguous_sender_is_ignored(demo):
    b, rates, *_ = demo
    msgs = [{"sender": "Someone Else <x@y>", "subject": "cancelar", "body": "quero cancelar"},
            {"sender": "Atlântica Seguros <a@b>", "subject": "Extrato", "body": "anulação de recibos"}]
    assert churn.analyse(b, rates, msgs).emails_matched == 0


# ---------------------------------------------------------------- cross-sell
def test_crosssell_matches_truth(demo):
    *_, xs = demo
    by = {(o.client_id, o.rule): o for o in xs.opportunities}
    for e in XS_TRUTH["open"]:
        o = by[(e["client_id"], e["rule"])]
        assert o.status == "open" and o.product == e["product"]
        assert (o.est_premium, o.rate, o.commission, o.likelihood) == (
            D(e["est_premium"]), D(e["rate"]), D(e["commission"]), e["signals"])
    for e in XS_TRUTH["retain_first"]:
        assert by[(e["client_id"], e["rule"])].status == "retain_first"
    for d in XS_TRUTH["decoys"]:
        assert not [o for o in xs.opportunities if o.client_id == d["client_id"] and o.status == "open"]


def test_crosssell_headline_ranking_and_text(demo):
    *_, xs = demo
    open_ = [o for o in xs.opportunities if o.status == "open"]
    assert xs.total_commission == sum((o.commission for o in open_), D(0)) and xs.n_open == len(open_)
    assert [o.score for o in open_] == sorted((o.score for o in open_), reverse=True)
    assert all(o.status == "retain_first" for o in xs.opportunities[len(open_):])
    o = open_[0]
    assert o.explanation_en and o.explanation_pt and o.evidence and o.signals_en
    assert o.draft_pt.startswith("Assunto:") and ("Exmo(a)." in o.draft_pt or "Exmos." in o.draft_pt)
    assert not euro_figures(o.draft_pt)  # client-facing text never shows the broker's commission


def test_rules_respect_exclusions():
    csv_ = ("Nº Cliente;Cliente;Tipo Cliente;Apólice;Companhia;Ramo;Estado;Data Anulação;Prémio Anual;"
            "Prémio Ano Anterior;Cliente Desde\n"
            "1;Ana;particular;P1;Atlântica Seguros;Automóvel;Ativa;;400,00;400,00;01/01/2015\n"
            "1;Ana;particular;P2;Atlântica Seguros;Multirriscos Habitação;Anulada;01/08/2026;300,00;300,00;\n"
            "2;Rita;particular;P3;Atlântica Seguros;Automóvel;Ativa;;400,00;400,00;01/01/2015\n"
            "3;Bia;particular;P4;Atlântica Seguros;Multirriscos Habitação;Ativa;;200,00;200,00;01/01/2015\n"
            "3;Bia;particular;P5;Atlântica Seguros;Automóvel;Ativa;;500,00;500,00;01/01/2015\n").encode()
    b = parse_book(csv_, "carteira_2026-10.csv")
    xs = crosssell.analyse(b, default_rates(), churn.analyse(b, default_rates()))
    got = {(o.client_name, o.rule) for o in xs.opportunities}
    # Ana cancelled home 3 months ago: not re-offered. Bia holds home + car, but nobody in the book holds Vida, so
    # there is no basis for an estimate: no opportunity (never a guessed premium).
    assert got == {("Rita", "auto_no_home")}
    # Rita: home median comes from ACTIVE home policies of individuals only (Bia's 200,00; Ana's is cancelled)
    rita = xs.opportunities[0]
    assert rita.est_premium == D("200.00") and rita.commission == D("36.00") and rita.likelihood == 4


def test_life_rate_falls_back_to_lowest_when_insurer_has_none():
    r, fb = bk.rate_for(default_rates(), "Norte Mútua", "Vida")
    assert fb and r == D("0.1500")
    r, fb = bk.rate_for(default_rates(), "Tejo Vida & Não Vida", "Vida")
    assert not fb and r == D("0.2500")


# ---------------------------------------------------------------- parsing
def test_book_columns_mapped_by_meaning_not_position():
    src = (ROOT / "data/raw/carteira_apolices_2026-10.csv").read_text("utf-8-sig").splitlines()
    rows = [line.split(";") for line in src]
    order = list(reversed(range(len(rows[0]))))
    swapped = "\n".join(";".join(r[i] for i in order) for r in rows).encode()
    a, b = load_demo_book(), parse_book(swapped, "carteira_apolices_2026-10.csv")
    assert [(p.policy, p.premium, p.prev_premium, p.active, p.client_type) for p in a.policies] == \
           [(p.policy, p.premium, p.prev_premium, p.active, p.client_type) for p in b.policies]


def test_bad_rows_are_warned_not_guessed():
    csv_ = ("Cliente;Apólice;Companhia;Ramo;Prémio Anual;Estado\n"
            "Ana;P1;Atlântica Seguros;Automóvel;12x,00;Ativa\n"
            "Ana;P2;Atlântica Seguros;Vida;300,00;Ativa\n"
            "Ana;P2;Atlântica Seguros;Vida;300,00;Ativa\n").encode()
    b = parse_book(csv_, "c.csv")
    assert [p.policy for p in b.policies] == ["P2"] and len(b.warnings) == 2
    for bad in (b"", b"a;b;c\n1;2;3\n", b"\x00\x01garbage"):
        with pytest.raises(BookError):
            parse_book(bad, "x.csv")


def test_receipts_export_is_not_a_book():
    assert not bk.looks_like_book((ROOT / "data/raw/recibos_cobrados_2026-10.csv").read_bytes(), "recibos.csv")
    assert bk.looks_like_book((ROOT / "data/raw/carteira_apolices_2026-10.csv").read_bytes(), "c.csv")


# ---------------------------------------------------------------- AI wording guard
def test_ai_rewrite_guard(monkeypatch, demo):
    *_, ch, xs = demo
    rui = next(r for r in ch.clients if r.client_name.startswith("Rui Manuel Tavares"))
    ok = rui.draft_pt.replace("Verificámos", "Reparámos")
    monkeypatch.setattr(bk._llm, "complete", lambda *a, **k: ok)
    out = churn.personalise(rui, object())
    assert out.draft_method == "ai" and out.draft_pt == ok
    bad = rui.draft_pt.replace("612,40 €", "499,00 €")  # invented amount
    monkeypatch.setattr(bk._llm, "complete", lambda *a, **k: bad)
    assert churn.personalise(rui, object()).draft_pt == rui.draft_pt
    o = xs.opportunities[0]
    monkeypatch.setattr(bk._llm, "complete", lambda *a, **k: o.draft_pt + "\nDesconto de 50 € no 1.º ano!")
    out = crosssell.personalise(o, object())
    assert out.draft_method == "template" and out.draft_pt == o.draft_pt
    monkeypatch.setattr(bk._llm, "complete", lambda *a, **k: "Assunto: x\n\nOlá")  # dropped the product
    assert crosssell.personalise(o, object()).draft_method == "template"
    assert crosssell.personalise(o, None).draft_method == "template"


# ---------------------------------------------------------------- API
def test_api_demo_endpoints():
    a = client.post("/crosssell/demo")
    b = client.post("/churn/demo")
    assert a.status_code == 200 and b.status_code == 200
    xs, ch = a.json(), b.json()
    loc = crosssell.run_job(None, "", None)
    assert D(xs["total_commission"]) == loc.total_commission and xs["n_open"] == loc.n_open
    assert (ch["n_high"], ch["n_medium"]) == (3, 3) and D(ch["eur_at_risk_flagged"]) == D(
        sum(D(f["eur_at_risk"]) for f in CH_TRUTH["flagged"]))


def test_api_upload_matches_demo_and_is_hardened():
    data = (ROOT / "data/raw/carteira_apolices_2026-10.csv").read_bytes()
    emls = [("emails", (p.name, p.read_bytes(), "message/rfc822")) for p in sorted(DEMO_INBOX.glob("1*_client*.eml"))]
    emls += [("emails", ("09.eml", (DEMO_INBOX / "09_client_email.eml").read_bytes(), "message/rfc822"))]
    r = client.post("/churn", files=[("portfolio", ("carteira_apolices_2026-10.csv", data, "text/csv"))] + emls)
    assert r.status_code == 200 and (r.json()["n_high"], r.json()["n_medium"]) == (3, 3)
    r = client.post("/crosssell", files=[("portfolio", ("carteira_apolices_2026-10.csv", data, "text/csv"))])
    assert r.status_code == 200 and r.json()["n_open"] > 0
    secret = "SEGREDO-CLIENTE-123"
    for path in ("/churn", "/crosssell"):
        r = client.post(path, files=[("portfolio", ("x.csv", f"a;b\n{secret};2\n".encode(), "text/csv"))])
        assert r.status_code == 422 and secret not in r.text
        assert client.post(path, files=[("portfolio", ("x.pdf", b"%PDF", "application/pdf"))]).status_code == 422
        assert client.post(path, files=[("portfolio", ("x.csv", b"", "text/csv"))]).status_code == 422
        big = b"a" * (11 * 1024 * 1024)
        assert client.post(path, files=[("portfolio", ("x.csv", big, "text/csv"))]).status_code == 413
        r = client.post(path, data={"allow_llm": "true", "ai_provider": "nope"},
                        files=[("portfolio", ("x.csv", data, "text/csv"))])
        assert r.status_code == 422
