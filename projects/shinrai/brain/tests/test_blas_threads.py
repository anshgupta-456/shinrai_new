"""GBrain runs numpy's BLAS on one thread unless the deployment says otherwise.

Measured 2026-11-08 on a 16-thread laptop: importing numpy with OpenBLAS's default (one thread per core) committed ~500 MB before
GBrain did anything — most of the 611 MB the service held — while the only BLAS work here is one matrix-vector product per
search batch, which is memory-bound: one thread searched the 17,722-vector mailbox namespace just as fast (0.9 s).
"""
from __future__ import annotations

import os
import subprocess
import sys


def _threads_seen_by_numpy(env: dict) -> str:
    code = "import shinrai_gbrain, os; import numpy; print(os.environ.get('OPENBLAS_NUM_THREADS', '<unset>'))"
    out = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True, timeout=120, check=True)
    return out.stdout.strip()


def _env_without(*names: str) -> dict:
    return {k: v for k, v in os.environ.items() if k not in names}


def test_one_thread_by_default():
    assert _threads_seen_by_numpy(_env_without("OPENBLAS_NUM_THREADS")) == "1"


def test_a_deployment_can_choose_more():
    env = _env_without("OPENBLAS_NUM_THREADS")
    env["OPENBLAS_NUM_THREADS"] = "4"
    assert _threads_seen_by_numpy(env) == "4"
