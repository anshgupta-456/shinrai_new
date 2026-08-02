"""RunStore port (P4-M5 / P5-M1 privacy).

Durable field policy (OAD-P5-4 Ruled A)
---------------------------------------
By default (``SIL_DURABLE_PAYLOAD_MODE=metadata``) implementations MUST NOT
persist raw prompt/completion bodies in **durable** projections (SQLite rows,
``dump_run``). The hot working set may retain full node outputs for live DAG
execution. Sanitization lives in ``sil.runstore.privacy``.

Allowed on durable node outputs (metadata mode): status/ids/flags/counts/
digests/aliases/draft_id/action_kind/not_spark_ocr — see
``METADATA_OUTPUT_ALLOWLIST`` and ``BODY_KEYS`` in ``sil.runstore.privacy``.

Banned body keys (stripped or redacted): prompt, message, text, body, content,
completion, messages, chunks, pages, transcript, raw.

Retention: ``SIL_RUN_RETENTION_DAYS`` (0 disables GC). Implementations expose
``gc_expired`` and invoke it on create when retention > 0.
"""

from __future__ import annotations

from typing import Protocol

from sil.dto.run import NodeResult, RunState


class RunStorePort(Protocol):
    def create(self, state: RunState) -> RunState: ...

    def get(self, run_id: str) -> RunState | None: ...

    def save(self, state: RunState) -> None: ...

    def append_event(self, run_id: str, event: dict[str, object]) -> None: ...

    def append_node(self, run_id: str, result: NodeResult) -> None: ...

    def get_by_idempotency(self, idempotency_key: str) -> NodeResult | None: ...

    def put_idempotency(self, idempotency_key: str, result: NodeResult) -> None: ...

    def gc_expired(self, *, now: str | None = None) -> int: ...
