"""Test defaults. The sidecar parses in worker processes (parse_pool.py); the suite's many in-process apps would each start three, so
tests parse in-process unless they build a ProcessParser themselves (tests/test_parse_pool.py)."""
import os

os.environ.setdefault("SHINRAI_INGEST_PARSE_WORKERS", "0")
