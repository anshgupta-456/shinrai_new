"""S3-M4 — the bandwidth ledger, and the per-model caps that read the manifest."""

from __future__ import annotations

from spark.common.units import Bytes, Tokens
from spark.interfaces.scheduler import Cost, DispatchBudget
from spark.scheduler.bandwidth import BandwidthLedger, BandwidthSample


def test_a_model_that_has_never_reported_is_unknown_not_free() -> None:
    """**"No data" and "no traffic" are different facts.**

    A ledger that returned a zero sample for an unmeasured model would let a scheduler treat it
    as costing nothing, which is the one reading that turns a missing measurement into admitted
    load.
    """
    assert BandwidthLedger().latest("m") is None


def test_the_ledger_reports_the_latest_sample_not_an_average() -> None:
    """A mean over a window smooths exactly the signal this exists to catch.

    GPU OS §1.4 measured ~2.2 GB/step at batch 1 rising to ~15 GB/step once the expert union
    closes at batch ~32. An operator investigating a latency spike needs the value *at* the
    spike, not one diluted by the quiet steps around it.
    """
    ledger = BandwidthLedger()
    ledger.record("m", BandwidthSample(bytes_per_step=Bytes(2_200_000_000), batch_width=1))
    ledger.record("m", BandwidthSample(bytes_per_step=Bytes(15_000_000_000), batch_width=32))

    sample = ledger.latest("m")
    assert sample is not None
    assert int(sample.bytes_per_step) == 15_000_000_000
    assert sample.batch_width == 32


def test_forgetting_a_model_clears_its_history() -> None:
    """A model evicted at high batch width must not leave its last sample to be read after a
    reload that has not yet reported anything — the one case where stale data beats none."""
    ledger = BandwidthLedger()
    ledger.record("m", BandwidthSample(bytes_per_step=Bytes(1), batch_width=1))

    ledger.forget("m")

    assert ledger.latest("m") is None


def test_models_do_not_share_a_ledger_entry() -> None:
    ledger = BandwidthLedger()
    ledger.record("a", BandwidthSample(bytes_per_step=Bytes(1), batch_width=1))
    ledger.record("b", BandwidthSample(bytes_per_step=Bytes(2), batch_width=2))

    first = ledger.latest("a")
    second = ledger.latest("b")
    assert first is not None and second is not None
    assert int(first.bytes_per_step) == 1
    assert int(second.bytes_per_step) == 2


# -- C4: the per-model batch-width cap -------------------------------------------------------


def test_a_model_that_declares_no_width_is_uncapped() -> None:
    """A default here would be a guess about a property of somebody else's artefact."""
    budget = DispatchBudget(max_requests=8, max_prefill_tokens=Tokens(1), max_cost=Cost(1))

    assert budget.admits(10_000)


def test_the_cap_refuses_rather_than_clamps() -> None:
    """Clamping would silently serve a narrower batch than asked for, leaving nothing to
    observe. A refusal is a decision the queue can act on and the metrics can count."""
    budget = DispatchBudget(
        max_requests=8, max_prefill_tokens=Tokens(1), max_cost=Cost(1), max_batch_width=32
    )

    assert budget.admits(31)
    assert not budget.admits(32)
