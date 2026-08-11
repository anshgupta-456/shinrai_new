"""B2/C1 operator status snapshot — observability without advisory allocation.

GPU device bytes from NVML are intentionally **not** imported here (control-plane
import contracts forbid ``pynvml``). Device figures come from the memory ledger
snapshot when available; otherwise fields are ``null`` with an explicit capability.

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


def _tagged(value: Any, provenance: str) -> dict[str, Any]:
    return {"value": value, "provenance": provenance}


def build_status_report(sources: StatusSources) -> dict[str, Any]:
    """JSON-safe status document for ``GET /v1/status`` / ``GET /admin/status``."""
    engine = sources.engine_state()
    snap = sources.memory_snapshot()
    depths = dict(sources.queue_depths())
    total_q = sum(depths.values())
    cfg = dict(sources.resource_config() or {})

    physical = cfg.get("physical_hbm_bytes")
    spark_managed = cfg.get("spark_managed_capacity_bytes")
    external = cfg.get("external_reserved_capacity_bytes", 0)
    safety = cfg.get("safety_reserve_bytes")

    budget: dict[str, Any]
    kv_block: dict[str, Any]
    weights_block: dict[str, Any]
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
        kv_block = {
            "kv_capacity_bytes": _tagged(
                int(kv_usage.ceiling) if kv_usage is not None else None,
                "SPARK-LEDGER" if kv_usage is not None else "UNAVAILABLE",
            ),
            "kv_reserved_bytes": _tagged(
                int(kv_usage.outstanding) if kv_usage is not None else None,
                "SPARK-LEDGER" if kv_usage is not None else "UNAVAILABLE",
            ),
            "kv_available_bytes": _tagged(
                int(kv_usage.headroom) if kv_usage is not None else None,
                "SPARK-LEDGER" if kv_usage is not None else "UNAVAILABLE",
            ),
        }
        weights_block = {
            "weights_committed_bytes": _tagged(
                int(weights_usage.outstanding) if weights_usage is not None else None,
                "SPARK-LEDGER" if weights_usage is not None else "UNAVAILABLE",
            ),
            "weights_available_bytes": _tagged(
                int(weights_usage.headroom) if weights_usage is not None else None,
                "SPARK-LEDGER" if weights_usage is not None else "UNAVAILABLE",
            ),
        }

    resources = {
        "physical_hbm_bytes": _tagged(
            physical,
            "CONFIGURED" if physical is not None else "UNAVAILABLE",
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
        "hardware_utilization": _tagged(None, "UNAVAILABLE"),
        "note": (
            "physical HBM and NVML utilization are never invented; "
            "admission uses configured Spark managed capacity + ledger"
        ),
    }

    # NVML is forbidden in the control plane; advertise honesty rather than invent numbers.
    gpu = {
        "capability": "ledger_only",
        "gpu_id": None,
        "utilization": None,
        "memory_used_bytes": int(snap.outstanding) if snap is not None else None,
        "memory_total_bytes": int(snap.allocatable) if snap is not None else None,
        "memory_free_bytes": int(snap.headroom) if snap is not None else None,
        "temperature_c": None,
        "note": "device NVML not exposed on Spark control plane; ledger figures only",
    }

    views = list(sources.residency_views())
    view_by_digest = {str(v.get("digest")): v for v in views if v.get("digest")}

    models: list[dict[str, Any]] = []
    for record in sources.residency_records():
        state = record.state if isinstance(record.state, ResidencyState) else record.state
        state_val = state.value if hasattr(state, "value") else str(state)
        digest = str(record.digest)
        extra = view_by_digest.get(digest, {})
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
        aliases.append({"alias": str(alias), "digest": digest, "bound": digest is not None})

    # Match AdmissionController: refuse only LOST/ABSENT/DRAINING. B1 remote plane runs
    # DEVICE_READY (not SERVING); EngineState.admits is SERVING-only and would lie here.
    engine_blocks = engine in {
        EngineState.LOST,
        EngineState.ABSENT,
        EngineState.DRAINING,
    }
    has_ready_model = any(m["ready"] for m in models)
    admission_possible = (not engine_blocks) and has_ready_model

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
