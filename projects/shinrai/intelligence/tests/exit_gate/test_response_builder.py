"""Response Builder + exit-gate smoke (P4-M10)."""

from __future__ import annotations

from sil.dto.events import SIL_EVENT_TYPES, DegradedFlags
from sil.observability.metrics import reset_metrics_for_tests
from sil.response.builder import ResponseBuilder, ResponseBuildInput
from sil.response.frames import frame


def test_sil_event_union_frozen() -> None:
    assert "token" in SIL_EVENT_TYPES
    assert "approval_draft" in SIL_EVENT_TYPES
    assert "done" in SIL_EVENT_TYPES
    try:
        frame("not_a_real_event")
        raise AssertionError("expected ValidationError")
    except Exception as exc:
        assert "unknown" in str(exc).lower() or "sil.events" in getattr(exc, "code", "")


def test_response_builder_citations_and_draft() -> None:
    reset_metrics_for_tests()
    built = ResponseBuilder().build(
        ResponseBuildInput(
            run_id="r1",
            text="Due on the 25th [1].",
            citation_map={1: {"text": "25th", "doc_id": "c1"}},
            citation_sidecar={1: {"page": 1, "bbox": [0, 0, 1, 1]}},
            citation_required=True,
            approval_drafts=(
                {
                    "draft_id": "draft-1",
                    "action_kind": "email_send",
                    "tool_name": "shinrai_send_email",
                },
            ),
            degraded_reasons=("lexical_only",),
        )
    )
    assert built.ok is True
    assert built.grounded is True
    types = [e["type"] for e in built.events]
    assert types.count("degraded") == 1
    assert "token" in types
    assert "citation" in types
    assert "approval_draft" in types
    assert types[-1] == "done"


def test_response_builder_citation_fail() -> None:
    reset_metrics_for_tests()
    built = ResponseBuilder().build(
        ResponseBuildInput(
            run_id="r2",
            text="Claim without cite",
            citation_required=True,
        )
    )
    assert built.ok is False
    assert any(e["type"] == "error" for e in built.events)


def test_degraded_flags_dto() -> None:
    flags = DegradedFlags(dense_used=False, lexical_only=True)
    assert "dense_unused" in flags.reasons()
    assert "lexical_only" in flags.reasons()


def test_exit_gate_hermetic() -> None:
    """Hermetic orchestration only — VCS state is asserted separately below."""
    from scripts.ci_phase4_exit_gate import run_exit_gate

    report = run_exit_gate(live=False, check_tree=False)
    assert report["ok"] is True
    assert all(case["ok"] for case in report["cases"]), report["cases"]
    assert report["transport"]["primary"] == "SSE"
    assert report["transport"]["grpc_dual_support"] is False


def test_spark_tree_check_is_not_silently_skipped() -> None:
    """Regression: `_repo_root()` was parents[3] (→ projects/), so the freeze
    check looked for projects/projects/spark, never found it, and returned
    ok=skipped. It must actually resolve the tree and report a real verdict."""
    from scripts.ci_phase4_exit_gate import _repo_root, assert_spark_tree_clean

    assert (_repo_root() / "projects" / "spark").is_dir()
    out = assert_spark_tree_clean()
    assert out.get("skipped") is not True
    assert "diff_exit" in out
