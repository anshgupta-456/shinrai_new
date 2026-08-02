"""Admin enable/flip must not 500 on EnableError (no .message field)."""

from __future__ import annotations

from spark.interfaces.model_manager import ConflictError, EnableError, EnableFailure
from spark.gateway.routes.admin import _enable_err_payload


def test_enable_error_payload_has_message_without_attr() -> None:
    err = EnableError(failure=EnableFailure.UNSIGNED, code="unsigned")
    payload = _enable_err_payload(err)
    assert payload["code"] == "unsigned"
    assert payload["message"] == "unsigned"
    assert payload["failure"] == "unsigned"
    assert not hasattr(err, "message")


def test_conflict_error_payload() -> None:
    err = ConflictError(expected_fence=1, actual_fence=2)
    payload = _enable_err_payload(err)
    assert payload["code"] == "alias_flip_conflict"
    assert payload["expected_fence"] == 1
    assert payload["actual_fence"] == 2
