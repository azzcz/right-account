from decimal import Decimal as D

import pytest
from fastapi.testclient import TestClient

from api.main import MAX_FILE_BYTES, app
from core.pipeline import DATA_RAW, demo_files

client = TestClient(app)
needs_data = pytest.mark.skipif(not (DATA_RAW / "recibos_cobrados_2026-10.csv").exists(), reason="no data")


def test_health():
    r = client.get("/health")
    assert r.status_code == 200 and r.json()["status"] == "ok"


@needs_data
def test_demo_and_export():
    r = client.post("/reconcile/demo")
    assert r.status_code == 200
    j = r.json()
    assert D(j["totals"]["owed_to_broker"]) == D("1276.88")
    e = client.get(f"/export/{j['run_id']}.csv")
    assert e.status_code == 200 and e.content.startswith(b"\xef\xbb\xbf") and len(e.text.splitlines()) == 16
    assert client.get("/export/nope.csv").status_code == 404


@needs_data
def test_reconcile_upload_with_bad_and_big_files():
    stm, rec = demo_files()
    files = [("statements", (n, b)) for n, b in stm]
    files += [("statements", ("lixo.pdf", b"%PDF-1.4 broken")), ("statements", ("grande.csv", b"a" * (MAX_FILE_BYTES + 1))),
              ("statements", ("foto.png", b"\x89PNG")), ("receipts", rec)]
    r = client.post("/reconcile", files=files)
    assert r.status_code == 200, r.text
    j = r.json()
    assert D(j["totals"]["owed_to_broker"]) == D("1276.88")
    w = " ".join(j["warnings"])
    assert "lixo.pdf" in w and "grande.csv" in w and "foto.png" in w


def test_reconcile_bad_receipts():
    r = client.post("/reconcile", files=[("statements", ("a.csv", b"x;y\n")), ("receipts", ("r.csv", b"x;y\n1;2\n"))])
    assert r.status_code == 422 and "obrigat" in r.json()["detail"]


def test_reconcile_missing_receipts():
    r = client.post("/reconcile", files=[("statements", ("a.csv", b"x;y\n"))])
    assert r.status_code == 422


def test_reconcile_accepts_per_request_ai_settings_and_never_echoes_the_key(caplog):
    import logging
    from pathlib import Path
    caplog.set_level(logging.DEBUG)
    key = "sk-api-test-NEVER-LOG-55"
    root = Path(__file__).resolve().parent.parent
    sample = root / "data" / "samples" / "unknown_layout_statement.pdf"
    rec = root / "data" / "raw" / "recibos_cobrados_2026-10.csv"
    files = [("statements", (sample.name, sample.read_bytes())), ("receipts", (rec.name, rec.read_bytes()))]
    data = {"allow_llm": "true", "ai_provider": "openai_compatible", "ai_model": "m", "ai_key": key,
            "ai_base_url": "http://127.0.0.1:9/v1"}  # closed port: the AI call fails fast
    r = client.post("/reconcile", files=files, data=data)
    assert r.status_code == 200 and key not in r.text
    j = r.json()
    assert j["llm_enabled"] is True and any("leitura com IA falhou" in w for w in j["warnings"])
    assert key not in caplog.text
    for f in (root / "logs").glob("app.log*"):
        assert key not in f.read_text(errors="ignore")
    bad = client.post("/reconcile", files=files, data={**data, "ai_provider": "nope"})
    assert bad.status_code == 422 and key not in bad.text
