"""A home for a runtime on a shared server: unsigned intents, an ephemeral session store, and no moat secret.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

2026-11-08: the runtimes moved to the shared GPU server, which must store none of the user's data and should not hold the
approval-signing secret. With SHINRAI_MOAT_UNSIGNED_INTENT=1 the mint tools emit unsigned intents that Core signs, so the
home must not carry MOAT_SECRET even when one is offered; with SHINRAI_SESSIONDB_EPHEMERAL=1 the home's .env carries the
flag that makes the gateway wipe its session store and session files between runs. Before, the ephemeral flag was written
only under SHINRAI_LOCAL_FIRST=1. Runs the real mk-home.sh (bash + python3), as test_mk_home_forgets_memory.py does.
"""
from __future__ import annotations

import os
import shutil
import stat
import subprocess
import tempfile
from pathlib import Path

import pytest

_MK_HOME = Path(__file__).resolve().parents[2] / "runtime" / "mk-home.sh"
_DUMMY_KEY = "test" + "0" * 60
_MOAT = "m" * 64
_SERVICE = "s" * 48


@pytest.fixture
def base(tmp_path: Path):
    """tmp_path, or a private dir under $HOME when mk-home.sh would refuse tmp_path (a 1777 /tmp on POSIX)."""
    refuse = os.name != "nt" and any(
        os.lstat(p).st_uid not in (os.getuid(), 0) or stat.S_IMODE(os.lstat(p).st_mode) & 0o022 for p in [tmp_path, *tmp_path.parents]
    )
    if not refuse:
        yield tmp_path
        return
    private = Path(tempfile.mkdtemp(prefix=".shinrai-mk-home-test-", dir=Path.home()))
    try:
        yield private
    finally:
        shutil.rmtree(private, ignore_errors=True)


def _provision(home: Path, extra_env: dict) -> subprocess.CompletedProcess:
    bash = shutil.which("bash")
    if bash is None or shutil.which("python3") is None:
        pytest.skip("mk-home.sh needs bash and python3")
    if os.name == "nt" and "system32" in bash.lower():
        pytest.skip("this bash is WSL's, not the Git Bash the script runs under here")
    env = {k: v for k, v in os.environ.items() if not k.startswith(("SHINRAI_", "OPENAI_", "SEARXNG_"))}
    env.update(extra_env)
    return subprocess.run(
        [bash, "-c", f'bash "$0" "$@" 3<<<"{_DUMMY_KEY}" 4<<<"{_MOAT}" 5<<<"{_SERVICE}"', _MK_HOME.as_posix(), home.as_posix(),
         "corporate", "http://127.0.0.1:8009/v1", "8801", "shinrai-genius"],
        capture_output=True, text=True, env=env, timeout=180,
    )


def _env_keys(home: Path) -> dict:
    out = {}
    for line in (home / ".env").read_text(encoding="utf-8").splitlines():
        if "=" in line:
            k, v = line.split("=", 1)
            out[k] = v
    return out


def test_a_server_home_is_unsigned_ephemeral_and_has_no_moat_secret(base: Path) -> None:  # noqa: F811
    home = base / "server-home"
    r = _provision(home, {"SHINRAI_MOAT_UNSIGNED_INTENT": "1", "SHINRAI_SESSIONDB_EPHEMERAL": "1",
                          "SHINRAI_CORE_INTERNAL_URL": "http://127.0.0.1:13011/internal/read"})
    assert r.returncode == 0, r.stderr
    env = _env_keys(home)
    assert env.get("SHINRAI_MOAT_UNSIGNED_INTENT") == "1"
    assert env.get("SHINRAI_SESSIONDB_EPHEMERAL") == "1"
    assert "MOAT_SECRET" not in env, "Core signs; the server never holds the secret"
    assert env.get("SHINRAI_CORE_INTERNAL_URL") == "http://127.0.0.1:13011/internal/read"
    assert env.get("SHINRAI_RUNTIME_SERVICE_KEY") == _SERVICE


def test_a_laptop_home_is_unchanged(base: Path) -> None:  # noqa: F811
    home = base / "laptop-home"
    r = _provision(home, {})
    assert r.returncode == 0, r.stderr
    env = _env_keys(home)
    assert env.get("MOAT_SECRET") == _MOAT
    assert "SHINRAI_SESSIONDB_EPHEMERAL" not in env and "SHINRAI_MOAT_UNSIGNED_INTENT" not in env
