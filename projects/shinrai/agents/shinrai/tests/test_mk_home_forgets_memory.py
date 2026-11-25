"""mk-home.sh removes the memory files a home kept from before memory went off (PI-7).

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

The home template pins hermes's built-in memory off, so MEMORY.md / USER.md are
inert while it stays off. A home provisioned before that still holds them, and
any turn that had read an outsider's mail could have written them; the day
memory is switched on again, hermes reads both back into every session's
system prompt. mk-home.sh now deletes them on every (re)provision, and never
through a symlink that leads out of the home.

Runs the real script (it needs bash and python3); skipped where either is
missing. The API-key record on fd 3 is a dummy, and the caller's SHINRAI_* /
OPENAI_* / SEARXNG_* settings are kept out, so nothing real lands in the
temporary homes.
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


def _mk_home_would_refuse(path: Path) -> bool:
    """mk-home.sh refuses (on POSIX) a home under any group/other-writable or
    foreign-owned directory, which /tmp (1777) is."""
    if os.name == "nt":
        return False
    for part in [path, *path.parents]:
        info = os.lstat(part)
        if info.st_uid not in (os.getuid(), 0) or stat.S_IMODE(info.st_mode) & 0o022:
            return True
    return False


@pytest.fixture
def base(tmp_path: Path):
    """Where the test homes go: tmp_path, or a private dir under $HOME when the
    script would refuse tmp_path (removed afterwards)."""
    if not _mk_home_would_refuse(tmp_path):
        yield tmp_path
        return
    private = Path(tempfile.mkdtemp(prefix=".shinrai-mk-home-test-", dir=Path.home()))
    try:
        yield private
    finally:
        shutil.rmtree(private, ignore_errors=True)


def _provision(home: Path) -> subprocess.CompletedProcess:
    """One corporate (re)provision of ``home``; secrets arrive on fds 3/4/5."""
    bash = shutil.which("bash")
    if bash is None or shutil.which("python3") is None:
        pytest.skip("mk-home.sh needs bash and python3")
    if os.name == "nt" and "system32" in bash.lower():
        pytest.skip("this bash is WSL's, not the Git Bash the script runs under here")
    env = {
        k: v
        for k, v in os.environ.items()
        if not k.startswith(("SHINRAI_", "OPENAI_", "SEARXNG_"))
    }
    return subprocess.run(
        [
            bash,
            "-c",
            f'bash "$0" "$@" 3<<<"{_DUMMY_KEY}" 4<<<"" 5<<<""',
            _MK_HOME.as_posix(),
            home.as_posix(),
            "corporate",
            "http://127.0.0.1:8003/v1",
            "8801",
            "shinrai-genius",
        ],
        capture_output=True,
        text=True,
        env=env,
        timeout=180,
    )


def _symlink(target: Path, link: Path, *, is_dir: bool = False) -> None:
    try:
        os.symlink(target, link, target_is_directory=is_dir)
    except (OSError, NotImplementedError) as exc:
        pytest.skip(f"symlinks unavailable here: {exc}")


def test_reprovisioning_removes_the_memory_files(base: Path) -> None:
    home = base / "home"
    first = _provision(home)
    assert first.returncode == 0, first.stderr
    assert first.stdout.strip() == _DUMMY_KEY, first.stdout
    assert (home / "config.yaml").is_file() and (home / ".env").is_file()
    assert not (home / "memories").exists(), "mk-home must not create a memories dir"

    # What an earlier memory-ON home was left holding.
    memories = home / "memories"
    memories.mkdir()
    (memories / "MEMORY.md").write_text("planted note from an earlier turn\n", encoding="utf-8")
    (memories / "USER.md").write_text("planted profile line\n", encoding="utf-8")
    (memories / "notes.txt").write_text("not a file hermes reads into the prompt\n", encoding="utf-8")

    again = _provision(home)
    assert again.returncode == 0, again.stderr
    assert not (memories / "MEMORY.md").exists(), "MEMORY.md survived a re-provision"
    assert not (memories / "USER.md").exists(), "USER.md survived a re-provision"
    # Scoped to the two files: nothing else in the directory is touched.
    assert (memories / "notes.txt").is_file()
    assert (home / "config.yaml").is_file() and (home / ".env").is_file()


def test_a_symlinked_memories_dir_is_refused_not_followed(base: Path) -> None:
    outside = base / "outside"
    outside.mkdir()
    (outside / "MEMORY.md").write_text("someone else's file\n", encoding="utf-8")
    home = base / "home"
    home.mkdir()
    _symlink(outside, home / "memories", is_dir=True)

    run = _provision(home)
    assert run.returncode != 0, "a symlinked memories dir was accepted"
    assert "memories path must not be a symlink" in run.stderr, run.stderr
    assert (outside / "MEMORY.md").read_text(encoding="utf-8") == "someone else's file\n"


def test_a_symlinked_memory_file_is_refused_not_followed(base: Path) -> None:
    outside = base / "outside.md"
    outside.write_text("someone else's file\n", encoding="utf-8")
    home = base / "home"
    (home / "memories").mkdir(parents=True)
    _symlink(outside, home / "memories" / "USER.md")

    run = _provision(home)
    assert run.returncode != 0, "a symlinked USER.md was accepted"
    assert "memory file must not be a symlink" in run.stderr, run.stderr
    assert outside.read_text(encoding="utf-8") == "someone else's file\n"
