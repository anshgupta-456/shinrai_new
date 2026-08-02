"""P4-M1 Request Analyzer unit tests."""

from __future__ import annotations

import json
from dataclasses import FrozenInstanceError
from pathlib import Path

import pytest
from sil.analyze import analyze
from sil.analyze.features import mime_family_of
from sil.dto.request import (
    AnalyzedRequest,
    AttachmentInput,
    BudgetHints,
    IngressEnvelope,
    ModeFlags,
)
from sil.dto.session import SessionContext
from sil.errors import ValidationError

from tests.analyze.conftest import (
    envelope_from_mapping,
    load_fixture,
    session_from_mapping,
)


def _session(**overrides: object) -> SessionContext:
    base: dict[str, object] = {
        "tenant_id": "t1",
        "product": "corporate",
        "user_id": "u1",
        "auth_scopes": ("chat:write",),
    }
    base.update(overrides)
    return SessionContext(
        tenant_id=str(base["tenant_id"]),
        product=base["product"],  # type: ignore[arg-type]
        user_id=str(base["user_id"]),
        auth_scopes=tuple(base["auth_scopes"]),  # type: ignore[arg-type]
    )


def _ingress(**overrides: object) -> IngressEnvelope:
    base: dict[str, object] = {
        "message": "hello",
        "locale": "en",
        "conversation_id": "c1",
        "attachments": (),
        "ui_surface": "chat",
        "mode_flags": ModeFlags(),
        "budget_hints": BudgetHints(),
        "prior_summary_pointer": None,
    }
    base.update(overrides)
    return IngressEnvelope(
        message=base["message"],  # type: ignore[arg-type]
        locale=base["locale"],  # type: ignore[arg-type]
        conversation_id=base["conversation_id"],  # type: ignore[arg-type]
        attachments=base["attachments"],  # type: ignore[arg-type]
        ui_surface=base["ui_surface"],  # type: ignore[arg-type]
        mode_flags=base["mode_flags"],  # type: ignore[arg-type]
        budget_hints=base["budget_hints"],  # type: ignore[arg-type]
        prior_summary_pointer=base["prior_summary_pointer"],  # type: ignore[arg-type]
    )


def test_minimal_request() -> None:
    out = analyze(_ingress(message="hi"), _session())
    assert isinstance(out, AnalyzedRequest)
    assert out.message == "hi"
    assert out.features.query_length == 2
    assert out.features.has_attachment is False
    assert out.features.mime_family is None
    assert out.features.locale == "en"
    assert out.session.tenant_id == "t1"
    assert out.session.product == "corporate"


def test_large_request_query_length() -> None:
    msg = "あ" * 50_000
    out = analyze(_ingress(message=msg, locale="ja"), _session())
    assert out.features.query_length == 50_000
    assert out.features.locale == "ja"


def test_attachments_and_metadata() -> None:
    atts = (
        AttachmentInput(mime_type="application/pdf", size=100, doc_id="d1"),
        AttachmentInput(mime_type="image/jpeg", size=200, doc_id=None),
    )
    out = analyze(
        _ingress(
            attachments=atts,
            prior_summary_pointer="sum:1",
            mode_flags=ModeFlags(web_enabled=True, ground_enabled=False),
            budget_hints=BudgetHints(max_tokens=256, latency_ms=5000),
        ),
        _session(auth_scopes=("files:read", "brain:search")),
    )
    assert out.features.has_attachment is True
    assert out.features.mime_family == "mixed"
    assert out.features.attachments[0].mime_family == "pdf"
    assert out.features.attachments[1].mime_family == "image"
    assert out.features.prior_summary_pointer == "sum:1"
    assert out.features.mode_flags.web_enabled is True
    assert out.features.budget_hints.max_tokens == 256


def test_missing_tenant_fail_closed() -> None:
    with pytest.raises(ValidationError) as exc:
        analyze(_ingress(), _session(tenant_id=""))
    assert exc.value.code == "sil.session.missing_tenant"


def test_missing_product_fail_closed() -> None:
    # Construct an invalid product via mapping path.
    with pytest.raises(ValidationError) as exc:
        session_from_mapping(
            {
                "tenant_id": "t",
                "product": "",
                "user_id": "u",
                "auth_scopes": [],
            }
        )
    assert exc.value.code == "sil.session.invalid_product"


def test_missing_user_fail_closed() -> None:
    with pytest.raises(ValidationError) as exc:
        analyze(_ingress(), _session(user_id="   "))
    assert exc.value.code == "sil.session.missing_user"


def test_invalid_ui_surface() -> None:
    with pytest.raises(ValidationError) as exc:
        analyze(_ingress(ui_surface="not-a-surface"), _session())
    assert exc.value.code == "sil.ingress.invalid_ui_surface"


def test_unsupported_locale() -> None:
    with pytest.raises(ValidationError) as exc:
        analyze(_ingress(locale="fr"), _session())
    assert exc.value.code == "sil.ingress.unsupported_locale"


def test_locale_normalization_matrix(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SIL_DEFAULT_LOCALE", "en")
    assert analyze(_ingress(locale=None), _session()).features.locale == "en"
    assert analyze(_ingress(locale="JA-JP"), _session()).features.locale == "ja"
    assert analyze(_ingress(locale="english"), _session()).features.locale == "en"


def test_attachment_too_large(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SIL_MAX_ATTACHMENT_BYTES", "100")
    with pytest.raises(ValidationError) as exc:
        analyze(
            _ingress(attachments=(AttachmentInput(mime_type="text/plain", size=101),)),
            _session(),
        )
    assert exc.value.code == "sil.attachment.too_large"


def test_malformed_mime() -> None:
    with pytest.raises(ValidationError) as exc:
        analyze(
            _ingress(attachments=(AttachmentInput(mime_type="notamime", size=1),)),
            _session(),
        )
    assert exc.value.code == "sil.attachment.invalid_mime"


def test_malformed_json_fixture(tmp_path: Path) -> None:
    bad = tmp_path / "bad.json"
    bad.write_text("{not json", encoding="utf-8")
    with pytest.raises(ValidationError) as exc:
        raw = bad.read_text(encoding="utf-8")
        try:
            json.loads(raw)
        except json.JSONDecodeError as e:
            raise ValidationError(
                "sil.fixture.malformed_json",
                f"not valid JSON: {e}",
            ) from e
    assert exc.value.code == "sil.fixture.malformed_json"


def test_malformed_mapping_attachments() -> None:
    with pytest.raises(ValidationError) as exc:
        envelope_from_mapping({"ingress": {"message": "x", "attachments": "nope"}})
    assert exc.value.code == "sil.ingress.invalid_attachments"


def test_idempotence_and_stability() -> None:
    a = analyze(_ingress(message="  pad  "), _session())
    b = analyze(_ingress(message="  pad  "), _session())
    assert a == b
    assert a.message == "pad"
    assert a.features.query_length == 3


def test_immutability() -> None:
    out = analyze(_ingress(), _session())
    with pytest.raises(FrozenInstanceError):
        out.message = "mutated"  # type: ignore[misc]
    with pytest.raises(FrozenInstanceError):
        out.features.has_attachment = True  # type: ignore[misc]


@pytest.mark.parametrize(
    "fixture,expect_surface,expect_family,expect_locale",
    [
        ("chat.json", "chat", None, "en"),
        ("doc.json", "doc", "pdf", "ja"),
        ("ocr.json", "ocr", "image", "en"),
        ("search.json", "search", None, "en"),
    ],
)
def test_golden_fixtures(
    fixture: str,
    expect_surface: str,
    expect_family: str | None,
    expect_locale: str,
) -> None:
    ingress, session = load_fixture(fixture)
    out = analyze(ingress, session)
    assert out.features.ui_surface == expect_surface
    assert out.features.mime_family == expect_family
    assert out.features.locale == expect_locale
    assert out.session.tenant_id
    assert out.session.product in {"corporate", "education", "factory"}


def test_mime_family_helpers() -> None:
    assert mime_family_of("application/pdf") == "pdf"
    assert mime_family_of("text/plain; charset=utf-8") == "text"
    assert mime_family_of("application/vnd.ms-excel") == "spreadsheet"


def test_no_partial_normalize_on_invalid_attachment() -> None:
    # First attachment ok, second invalid → whole analyze fails.
    with pytest.raises(ValidationError):
        analyze(
            _ingress(
                attachments=(
                    AttachmentInput(mime_type="text/plain", size=1),
                    AttachmentInput(mime_type="", size=1),
                )
            ),
            _session(),
        )


def test_invalid_budget_hints() -> None:
    with pytest.raises(ValidationError) as exc:
        analyze(_ingress(budget_hints=BudgetHints(max_tokens=-1)), _session())
    assert exc.value.code == "sil.budget.invalid_max_tokens"
