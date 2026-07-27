"""The probe builders, and the fact validation that keeps health output content-free."""

from __future__ import annotations

import pytest

from spark.common.clock import FakeClock
from spark.common.errors import ProtocolViolationError
from spark.common.units import Nanos
from spark.health import probes
from spark.interfaces.health import NO_FACTS, Probe, ProbeDetail, Status


def test_a_probe_is_stamped_from_the_injected_clock() -> None:
    clock = FakeClock(start_ns=Nanos(1_234))

    result = probes.ok(clock)

    assert result.checked_at_ns == 1_234
    assert result.status is Status.OK
    assert result.detail.code == probes.READY
    assert result.detail.facts == NO_FACTS


def test_facts_are_carried_through_and_frozen() -> None:
    result = probes.degraded(FakeClock(), "one_model_resident", resident=1, expected=2)

    assert result.status is Status.DEGRADED
    assert dict(result.detail.facts) == {"resident": 1, "expected": 2}
    with pytest.raises(TypeError):
        result.detail.facts["resident"] = 2  # type: ignore[index]


@pytest.mark.parametrize("value", [1, 1.5, True, False, 0])
def test_numbers_and_flags_are_accepted(value: object) -> None:
    assert probes.facts(measure=value)["measure"] == value  # type: ignore[arg-type]


@pytest.mark.parametrize(
    "value",
    ["/models/gemma/weights.gguf", b"bytes", None, ["a"], {"a": 1}],
)
def test_anything_that_could_hold_content_is_refused(value: object) -> None:
    # The type says Fact; this is what makes the type's promise real at runtime, on the
    # most widely-scraped surface the process exposes.
    with pytest.raises(ProtocolViolationError, match="facts are numbers and flags only"):
        probes.facts(path=value)  # type: ignore[arg-type]


def test_no_facts_is_shared_rather_than_allocated() -> None:
    assert probes.facts() is NO_FACTS


def test_worst_of_promotes_the_single_failing_component() -> None:
    clock = FakeClock()
    rollup = probes.worst(
        [probes.ok(clock), probes.degraded(clock, "d"), probes.failing(clock, "f")]
    )

    assert rollup is Status.FAILING


def test_degraded_does_not_mask_a_healthy_majority() -> None:
    clock = FakeClock()

    assert probes.worst([probes.ok(clock), probes.ok(clock), probes.degraded(clock, "d")]) is (
        Status.DEGRADED
    )


def test_all_ok_rolls_up_to_ok() -> None:
    clock = FakeClock()

    assert probes.worst([probes.ok(clock), probes.ok(clock)]) is Status.OK


def test_no_probes_rolls_up_to_failing_because_silence_is_not_health() -> None:
    assert probes.worst([]) is Status.FAILING


def test_the_status_ranking_is_the_one_the_rollup_uses() -> None:
    assert Status.OK.rank < Status.DEGRADED.rank < Status.FAILING.rank


def test_a_probe_is_immutable() -> None:
    result = Probe(status=Status.OK, detail=ProbeDetail(code="c"), checked_at_ns=0)

    with pytest.raises(AttributeError):
        result.status = Status.FAILING  # type: ignore[misc]
