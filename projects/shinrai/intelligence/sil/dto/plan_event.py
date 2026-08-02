"""Plan preview payload for future run `plan` events (P4-M4)."""

from __future__ import annotations

from dataclasses import dataclass

from sil.dto.dag import ExecutionDAG, SparkModelRef


@dataclass(frozen=True, slots=True)
class PlanPreview:
    """Illustrative plan event body — no digests, no free-form DAG source."""

    recipe_id: str
    recipe_version: str
    intent: str
    capability_ids: tuple[str, ...]
    node_ids: tuple[str, ...]
    routing_aliases: tuple[str, ...]
    tool_allowlist: tuple[str, ...]

    @classmethod
    def from_dag(
        cls,
        *,
        dag: ExecutionDAG,
        intent: str,
        capability_ids: frozenset[str],
    ) -> PlanPreview:
        return cls(
            recipe_id=dag.run_recipe_id,
            recipe_version=dag.recipe_version,
            intent=intent,
            capability_ids=tuple(sorted(capability_ids)),
            node_ids=tuple(n.node_id for n in dag.nodes),
            routing_aliases=tuple(sorted(ref.alias for ref in dag.routing_snapshot.values())),
            tool_allowlist=dag.tool_allowlist,
        )


def routing_aliases(snapshot: dict[str, SparkModelRef]) -> tuple[str, ...]:
    return tuple(sorted({ref.alias for ref in snapshot.values()}))
