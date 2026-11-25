"""API probes (backend-auditor). Uses TestClient; live uvicorn probes are in audits/backend_audit.md."""
import glob
import threading
import time

import pytest
from fastapi.testclient import TestClient

import api.main as apimain
from core.pipeline import DATA_RAW, demo_files

client = TestClient(apimain.app)
needs_data = pytest.mark.skipif(not (DATA_RAW / "recibos_cobrados_2026-10.csv").exists(), reason="no data")


@needs_data
def test_path_traversal_filename_is_basename_only(tmp_path):
    stm, rec = demo_files()
    alg = next(b for n, b in stm if n.startswith("algarve"))
    r = client.post("/reconcile", files=[("statements", ("../../../../tmp/cc_audit_pwn.csv", alg)),
                                         ("receipts", ("../../etc/passwd", rec[1]))])
    assert r.status_code == 200
    assert list(r.json()["extraction_methods"]) == ["cc_audit_pwn.csv"]
    assert not glob.glob("/tmp/cc_audit_pwn.csv")


def test_malformed_multipart_is_4xx():
    r = client.post("/reconcile", content=b"--X\r\nContent-Disposition: form-data; name=\"statements\"",
                    headers={"Content-Type": "multipart/form-data; boundary=X"})
    assert 400 <= r.status_code < 500


def test_export_unknown_and_traversal_404():
    assert client.get("/export/..%2F..%2Fetc%2Fpasswd.csv").status_code == 404
    assert client.get("/export/000000000000.csv").status_code == 404


def test_no_cors_headers():
    r = client.options("/reconcile", headers={"Origin": "http://evil.example", "Access-Control-Request-Method": "POST"})
    assert "access-control-allow-origin" not in r.headers


@needs_data
def test_temp_dirs_cleaned():
    stm, rec = demo_files()
    before = set(glob.glob("/tmp/contacerta_*"))
    client.post("/reconcile", files=[("statements", s) for s in stm] + [("receipts", rec)])
    assert set(glob.glob("/tmp/contacerta_*")) == before


@needs_data
@pytest.mark.xfail(strict=True, reason="AUDIT-12 request size not bounded: 25 MB statement accepted (200) instead of 413")
def test_oversized_request_rejected_early():
    _, rec = demo_files()
    r = client.post("/reconcile", files=[("statements", ("big.csv", b"a" * (25 * 1024 * 1024))), ("receipts", rec)])
    assert r.status_code == 413


@pytest.mark.xfail(strict=True, reason="AUDIT-13 504 timeout does not stop the worker thread")
def test_timeout_cancels_work(monkeypatch):
    done = threading.Event()

    def slow():
        time.sleep(1.0)
        done.set()
        raise RuntimeError("never returned")
    monkeypatch.setattr(apimain, "RUN_TIMEOUT_S", 0.2)
    monkeypatch.setattr(apimain, "reconcile_demo", slow)
    r = client.post("/reconcile/demo")
    assert r.status_code == 504
    time.sleep(1.3)
    assert not done.is_set()


@pytest.mark.xfail(strict=True, reason="AUDIT-19 422 validation error echoes uploaded file content back")
def test_validation_error_does_not_echo_file_content():
    r = client.post("/reconcile", files=[("statements", ("", b"Ana Cliente;123456789")), ("receipts", ("r.csv", b"x"))])
    assert r.status_code == 422 and "Ana Cliente" not in r.text


@needs_data
def test_demo_run_id_is_predictable():
    """BE-16 (low): run_id = sha256(inputs)[:12]; anyone with the same files can fetch /export without auth."""
    a = client.post("/reconcile/demo").json()["run_id"]
    assert client.get(f"/export/{a}.csv").status_code == 200
