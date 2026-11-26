"""Module-level jobs for the round-3 timeout proof (picklable for forkserver/spawn)."""
import os
import time
from pathlib import Path


def started_then_slow(started: str, done: str, sleep_s: float = 4.0):
    Path(started).write_text(str(os.getpid()))
    time.sleep(sleep_s)
    Path(done).write_text("done")
    raise RuntimeError("never returned")
