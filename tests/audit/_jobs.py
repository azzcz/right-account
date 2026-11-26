"""Module-level (picklable) jobs used by API timeout tests: workers start via forkserver/spawn, so a monkeypatched
closure can't be sent to the child (BE-R-04)."""
import os
import time
from pathlib import Path


def slow_job(marker: str = ""):
    time.sleep(1.0)
    if marker:
        Path(marker).write_text("done")
    raise RuntimeError("never returned")


def marker_path() -> str:
    return os.environ.get("CC_SLOW_MARKER", "")
