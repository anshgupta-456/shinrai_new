"""test_grading_eval_auth.py — eval login never uses a literal ${ENV} password.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from run_grading_eval import interpolate, resolve_login  # noqa: E402


def test_interpolate_env(monkeypatch):
    monkeypatch.setenv("SHINRAI_OPERATOR_BOOTSTRAP_EMAIL", "op@example.com")
    assert interpolate("${SHINRAI_OPERATOR_BOOTSTRAP_EMAIL}") == "op@example.com"
    assert interpolate("plain") == "plain"


def test_resolve_login_from_password_file(tmp_path: Path, monkeypatch):
    monkeypatch.delenv("SHINRAI_EVAL_PASSWORD", raising=False)
    monkeypatch.delenv("SHINRAI_OPERATOR_BOOTSTRAP_PASSWORD_FILE", raising=False)
    pw = tmp_path / "operator-password"
    pw.write_text("super-secret-password-ok", encoding="utf-8")
    email, password = resolve_login(
        {"email": "teacher@school.jp", "password": "${SHINRAI_EVAL_PASSWORD}"},
        password_file=pw,
    )
    assert email == "teacher@school.jp"
    assert password == "super-secret-password-ok"


def test_resolve_login_expands_yaml_password(monkeypatch):
    monkeypatch.setenv("SHINRAI_EVAL_PASSWORD", "from-env-secret-xx")
    email, password = resolve_login(
        {"email": "a@b.c", "password": "${SHINRAI_EVAL_PASSWORD}"},
        password_file=None,
    )
    assert email == "a@b.c"
    assert password == "from-env-secret-xx"


def test_resolve_login_requires_email(monkeypatch):
    monkeypatch.delenv("SHINRAI_OPERATOR_BOOTSTRAP_EMAIL", raising=False)
    with pytest.raises(SystemExit, match="email"):
        resolve_login({"email": "${MISSING_EMAIL}", "password": "x" * 12}, None)


def test_unexpanded_placeholder_is_not_a_password(monkeypatch):
    monkeypatch.delenv("SHINRAI_EVAL_PASSWORD", raising=False)
    with pytest.raises(SystemExit, match="password"):
        resolve_login({"email": "a@b.c", "password": "${SHINRAI_EVAL_PASSWORD}"}, None)
