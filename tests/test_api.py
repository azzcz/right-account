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
