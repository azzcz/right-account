"""BE-R-04 regression: 10 parallel demo runs against a live uvicorn server, 3 rounds, 0 hangs/504s.
(Workers start via forkserver/spawn, never fork() from the threaded server.)"""
import socket
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import httpx
import pytest

from core.pipeline import DATA_RAW

ROOT = Path(__file__).resolve().parent.parent
pytestmark = pytest.mark.skipif(not (DATA_RAW / "recibos_cobrados_2026-10.csv").exists(), reason="no data")


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture(scope="module")
def live_api():
    port = _free_port()
    p = subprocess.Popen([sys.executable, "-m", "uvicorn", "api.main:app", "--port", str(port), "--log-level", "warning"],
                         cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    url = f"http://127.0.0.1:{port}"
    for _ in range(100):
        try:
            if httpx.get(url + "/health", timeout=1).status_code == 200:
                break
        except httpx.HTTPError:
            time.sleep(0.1)
    yield url
    p.terminate()
    p.wait(10)


@pytest.mark.parametrize("round_", [1, 2, 3])
def test_ten_parallel_demo_runs_no_hang(live_api, round_):
    def call(_):
        r = httpx.post(live_api + "/reconcile/demo", timeout=50)
        return r.status_code, r.json().get("totals", {}).get("owed_to_broker")

    with ThreadPoolExecutor(10) as ex:
        res = list(ex.map(call, range(10)))
    assert res == [(200, "1276.88")] * 10, res
