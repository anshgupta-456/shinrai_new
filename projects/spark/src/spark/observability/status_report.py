"""B2/C1 operator status snapshot — observability without advisory allocation.

GPU device bytes from NVML are intentionally **not** imported here (control-plane
import contracts forbid ``pynvml``). Live HBM used/free arrive on the engine SNAPSHOT
wire as ``device_hbm`` and are surfaced with provenance ``NVML``. When absent, fields
are ``null`` with an explicit capability — never invented.

This module must not import ``spark.memory`` (import-linter: observability ↛ memory).
Snapshot shape is duck-typed via injected callables from the composition root.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from spark.common.context import WorkloadClass
from spark.common.ids import ModelAlias
from spark.interfaces.engine import EngineState
from spark.interfaces.model_manager import ResidencyState


@dataclass(frozen=True, slots=True)
class StatusSources:
    """Injected callables — bootstrap wires concrete managers; gateway stays Protocols."""

    engine_state: Callable[[], EngineState]
    memory_snapshot: Callable[[], Any | None]
    queue_depths: Callable[[], Mapping[str, int]]
    pending_completions: Callable[[], int]
    list_aliases: Callable[[], tuple[ModelAlias, ...]]
    alias_digest: Callable[[ModelAlias], str | None]
    residency_records: Callable[[], tuple[Any, ...]]
    request_path_residency: bool
    resource_config: Callable[[], Mapping[str, Any] | None] = lambda: None
    """CONFIGURED capacity fields (physical HBM, external reserve, spark managed)."""

    residency_views: Callable[[], Sequence[Mapping[str, Any]]] = lambda: ()
    """Enriched residency rows (eviction eligibility, weight claims)."""

    alias_chat_template: Callable[[ModelAlias], Mapping[str, Any] | None] = lambda _alias: None
    """The prompt framing declared by whatever model is bound to this alias, or None.

    Status carries it because status is where an alias already resolves to a model, and the
    consumer that needs it — the Core BE, which renders prompts for the raw /v1/generate
    surface — asks for a ROLE and must never learn the model's name. Defaults to None so a
    caller that wires no source keeps working and simply publishes no template.
    """


def _tagged(value: Any, provenance: str) -> dict[str, Any]:
    return {"value": value, "provenance": provenance}


def _device_hbm(snap: Any | None) -> Mapping[str, Any] | None:
    if snap is None:
        return None
    raw = getattr(snap, "device_hbm", None)
    return raw if isinstance(raw, Mapping) else None


def build_status_report(sources: StatusSources) -> dict[str, Any]:
    """JSON-safe status document for ``GET /v1/status`` / ``GET /admin/status``."""
    engine = sources.engine_state()
    snap = sources.memory_snapshot()
    depths = dict(sources.queue_depths())
    total_q = sum(depths.values())
    cfg = dict(sources.resource_config() or {})
    hbm = _device_hbm(snap)

    physical_cfg = cfg.get("physical_hbm_bytes")
    spark_managed = cfg.get("spark_managed_capacity_bytes")
    external = cfg.get("external_reserved_capacity_bytes", 0)
    safety = cfg.get("safety_reserve_bytes")

    budget: dict[str, Any]
    kv_block: dict[str, Any]
    weights_block: dict[str, Any]
    kv_outstanding: int | None = None
    weights_outstanding: int | None = None
    if snap is None:
        budget = {
            "capability": "unavailable",
            "total_device_bytes": None,
            "reserve_bytes": None,
            "allocatable_bytes": None,
            "outstanding_bytes": None,
            "headroom_bytes": None,
            "utilisation": None,
            "leases": None,
            "pools": None,
        }
        kv_block = {
            "kv_capacity_bytes": _tagged(None, "UNAVAILABLE"),
            "kv_reserved_bytes": _tagged(None, "UNAVAILABLE"),
            "kv_available_bytes": _tagged(None, "UNAVAILABLE"),
        }
        weights_block = {
            "weights_committed_bytes": _tagged(None, "UNAVAILABLE"),
            "weights_available_bytes": _tagged(None, "UNAVAILABLE"),
        }
    else:
        pools = {
            name: {
                "ceiling_bytes": int(usage.ceiling),
                "outstanding_bytes": int(usage.outstanding),
                "headroom_bytes": int(usage.headroom),
                "utilisation": usage.utilisation,
                "leases": usage.leases,
            }
            for name, usage in snap.pools.items()
        }
        budget = {
            "capability": "ledger",
            "total_device_bytes": int(snap.total),
            "reserve_bytes": int(snap.reserve),
            "allocatable_bytes": int(snap.allocatable),
            "outstanding_bytes": int(snap.outstanding),
            "headroom_bytes": int(snap.headroom),
            "utilisation": snap.utilisation,
            "leases": snap.leases,
            "pools": pools,
        }
        kv_usage = None
        weights_usage = None
        for name, usage in snap.pools.items():
            key = name.value if hasattr(name, "value") else str(name)
            if key == "kv":
                kv_usage = usage
            elif key == "weights":
                weights_usage = usage
        if kv_usage is not None:
            kv_outstanding = int(kv_usage.outstanding)
        if weights_usage is not None:
            weights_outstanding = int(weights_usage.outstanding)
        kv_block = {
            "kv_capacity_bytes": _tagged(
                int(kv_usage.ceiling) if kv_usage is not None else None,
                "SPARK-LEDGER" if kv_usage is not None else "UNAVAILABLE",
            ),
            "kv_reserved_bytes": _tagged(
                kv_outstanding,
                "SPARK-LEDGER" if kv_usage is not None else "UNAVAILABLE",
            ),
            "kv_available_bytes": _tagged(
                int(kv_usage.headroom) if kv_usage is not None else None,
                "SPARK-LEDGER" if kv_usage is not None else "UNAVAILABLE",
            ),
        }
        weights_block = {
            "weights_committed_bytes": _tagged(
                weights_outstanding,
                "SPARK-LEDGER" if weights_usage is not None else "UNAVAILABLE",
            ),
            "weights_available_bytes": _tagged(
                int(weights_usage.headroom) if weights_usage is not None else None,
                "SPARK-LEDGER" if weights_usage is not None else "UNAVAILABLE",
            ),
        }

    # Prefer live NVML total when the engine attached device_hbm; else CONFIGURED; else null.
    if hbm is not None and hbm.get("total_bytes") is not None:
        physical_value: Any = int(hbm["total_bytes"])
        physical_prov = "NVML"
    elif physical_cfg is not None:
        physical_value = physical_cfg
        physical_prov = "CONFIGURED"
    else:
        physical_value = None
        physical_prov = "UNAVAILABLE"

    used_hbm = int(hbm["used_bytes"]) if hbm is not None and hbm.get("used_bytes") is not None else None
    free_hbm = int(hbm["free_bytes"]) if hbm is not None and hbm.get("free_bytes") is not None else None
    total_hbm = int(hbm["total_bytes"]) if hbm is not None and hbm.get("total_bytes") is not None else None

    accounted = None
    if weights_outstanding is not None or kv_outstanding is not None:
        accounted = int(weights_outstanding or 0) + int(kv_outstanding or 0)

    fragmentation: int | None = None
    unaccounted: int | None = None
    if used_hbm is not None and accounted is not None:
        unaccounted = used_hbm - accounted
        fragmentation = max(0, unaccounted)

    util_pct: float | None = None
    if used_hbm is not None and total_hbm is not None and total_hbm > 0:
        util_pct = used_hbm / total_hbm

    resources = {
        "physical_hbm_bytes": _tagged(physical_value, physical_prov),
        "total_hbm_bytes": _tagged(
            total_hbm, "NVML" if total_hbm is not None else "UNAVAILABLE"
        ),
        "used_hbm_bytes": _tagged(
            used_hbm, "NVML" if used_hbm is not None else "UNAVAILABLE"
        ),
        "free_hbm_bytes": _tagged(
            free_hbm, "NVML" if free_hbm is not None else "UNAVAILABLE"
        ),
        "model_weight_bytes": _tagged(
            weights_outstanding,
            "SPARK-LEDGER" if weights_outstanding is not None else "UNAVAILABLE",
        ),
        "kv_cache_bytes": _tagged(
            kv_outstanding,
            "SPARK-LEDGER" if kv_outstanding is not None else "UNAVAILABLE",
        ),
        "fragmentation_estimate_bytes": _tagged(
            fragmentation,
            "DERIVED" if fragmentation is not None else "UNAVAILABLE",
        ),
        "unaccounted_hbm_bytes": _tagged(
            unaccounted,
            "DERIVED" if unaccounted is not None else "UNAVAILABLE",
        ),
        "spark_managed_capacity_bytes": _tagged(
            spark_managed if spark_managed is not None else (int(snap.total) if snap else None),
            "CONFIGURED" if spark_managed is not None else ("SPARK-LEDGER" if snap else "UNAVAILABLE"),
        ),
        "external_reserved_capacity_bytes": _tagged(int(external or 0), "CONFIGURED"),
        "safety_reserve_bytes": _tagged(
            safety if safety is not None else (int(snap.reserve) if snap else None),
            "CONFIGURED" if safety is not None else ("SPARK-LEDGER" if snap else "UNAVAILABLE"),
        ),
        "headroom_bytes": _tagged(
            int(snap.headroom) if snap is not None else None,
            "SPARK-LEDGER" if snap is not None else "UNAVAILABLE",
        ),
        **weights_block,
        **kv_block,
        "hardware_utilization": _tagged(
            util_pct, "NVML" if util_pct is not None else "UNAVAILABLE"
        ),
        "note": (
            "physical HBM used/free come from engine SNAPSHOT device_hbm (NVML) when present; "
            "never invented on the control plane; admission uses configured Spark managed "
            "capacity + ledger"
        ),
    }

    if hbm is not None and used_hbm is not None:
        gpu = {
            "capability": "nvml",
            "gpu_id": None,
            "utilization": util_pct,
            "memory_used_bytes": used_hbm,
            "memory_total_bytes": total_hbm,
            "memory_free_bytes": free_hbm,
            "temperature_c": None,
            "note": "HBM figures from engine NVML probe via SNAPSHOT; control plane has no pynvml",
        }
    else:
        gpu = {
            "capability": "ledger_only",
            "gpu_id": None,
            "utilization": None,
            "memory_used_bytes": int(snap.outstanding) if snap is not None else None,
            "memory_total_bytes": int(snap.allocatable) if snap is not None else None,
            "memory_free_bytes": int(snap.headroom) if snap is not None else None,
            "temperature_c": None,
            "note": "device NVML not attached on SNAPSHOT; ledger figures only",
        }

    views = list(sources.residency_views())
    view_by_digest = {str(v.get("digest")): v for v in views if v.get("digest")}

    models: list[dict[str, Any]] = []
    claimed_weight = 0
    ready_holding = 0
    for record in sources.residency_records():
        state = record.state if isinstance(record.state, ResidencyState) else record.state
        state_val = state.value if hasattr(state, "value") else str(state)
        digest = str(record.digest)
        extra = view_by_digest.get(digest, {})
        if bool(record.holds_memory) and bool(record.can_serve):
            ready_holding += 1
            floor = extra.get("weight_bytes_with_floor")
            if floor is not None:
                claimed_weight += int(floor)
        models.append(
            {
                "digest": digest,
                "state": state_val,
                "ready": bool(record.can_serve),
                "holds_memory": bool(record.holds_memory),
                "generation": int(record.generation),
                "reason": record.reason,
                "since_ns": int(record.since_ns),
                "lease": str(record.lease) if record.lease is not None else None,
                "tier": extra.get("tier"),
                "residency_class": extra.get("residency_class"),
                "weight_bytes_with_floor": extra.get("weight_bytes_with_floor"),
                "inflight": extra.get("inflight"),
                "eviction_eligible": extra.get("eviction_eligible"),
                "eviction_blocked_reason": extra.get("eviction_blocked_reason"),
                "eviction_priority": extra.get("eviction_priority"),
                "load_priority": extra.get("load_priority"),
                "minimum_residency": extra.get("minimum_residency"),
                "why_loaded": extra.get("why_loaded", record.reason),
            }
        )

    aliases: list[dict[str, Any]] = []
    for alias in sources.list_aliases():
        digest = sources.alias_digest(alias)
        aliases.append(
            {
                "alias": str(alias),
                "digest": digest,
                "bound": digest is not None,
                # Published per ALIAS, not per model: the consumer holds a role and must be
                # able to render a prompt without ever resolving which family serves it.
                "chat_template": sources.alias_chat_template(alias),
            }
        )

    # Match AdmissionController: refuse only LOST/ABSENT/DRAINING. B1 remote plane runs
    # DEVICE_READY (not SERVING); EngineState.admits is SERVING-only and would lie here.
    engine_blocks = engine in {
        EngineState.LOST,
        EngineState.ABSENT,
        EngineState.DRAINING,
    }
    has_ready_model = any(m["ready"] for m in models)
    admission_possible = (not engine_blocks) and has_ready_model

    divergence_warning: str | None = None
    if ready_holding > 0 and (weights_outstanding is None or weights_outstanding == 0):
        divergence_warning = (
            "residency READY/holding memory but weights_committed_bytes is 0 — "
            "WEIGHTS lease likely expired without renewal"
        )
    elif (
        weights_outstanding is not None
        and claimed_weight > 0
        and abs(weights_outstanding - claimed_weight) > max(1, int(0.05 * claimed_weight))
    ):
        divergence_warning = (
            "ledger weights_committed_bytes differs from residency weight claims by >5%"
        )

    accounting = {
        "ledger_outstanding_bytes": int(snap.outstanding) if snap is not None else None,
        "model_weight_bytes": weights_outstanding,
        "kv_cache_bytes": kv_outstanding,
        "accounted_bytes": accounted,
        "actual_nvml_used_bytes": used_hbm,
        "unaccounted_bytes": unaccounted,
        "residency_claimed_weight_bytes": claimed_weight if claimed_weight else None,
        "divergence_warning": divergence_warning,
    }

    return {
        "spark": {
            "alive": True,
            "engine_state": engine.value,
            "ready": admission_possible,
            "admission_possible": admission_possible,
            "request_path_residency": sources.request_path_residency,
        },
        "gpu": gpu,
        "resources": resources,
        "budget": budget,
        "accounting": accounting,
        "queues": {
            "depths": depths,
            "total_depth": total_q,
            "workload_classes": [wc.value for wc in WorkloadClass],
        },
        "dispatch": {
            "pending_completions": sources.pending_completions(),
        },
        "aliases": aliases,
        "models": models,
        "workload_priority_doctrine": {
            "INTERACTIVE": ["genius"],
            "RETRIEVAL": ["embed", "rerank"],
            "FACTORY": ["factory-vlm"],
            "DOCUMENT": ["ocr-service-owned"],
            "note": (
                "soft doctrine only — WorkloadClass enum unchanged; "
                "PINNED genius never pressure-evicted; OCR not Spark-managed"
            ),
        },
    }
