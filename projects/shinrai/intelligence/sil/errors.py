"""Fail-closed error types for SIL L1 (P4-M1)."""

from __future__ import annotations


class SilError(Exception):
    """Base SIL error."""

    def __init__(self, code: str, message: str) -> None:
        self.code = code
        self.message = message
        super().__init__(f"{code}: {message}")


class ValidationError(SilError):
    """Deterministic validation failure. Never partially normalizes."""

    def __init__(self, code: str, message: str, *, field: str | None = None) -> None:
        self.field = field
        super().__init__(code, message)


class ConfigError(SilError):
    """Invalid analyzer configuration."""
