"""The API-to-engine boundary: states, the device report, and the wire contract.

Imported by **both** processes, which is what makes it the right home for the frame
format. ``spark_engine`` may import ``spark.interfaces``; it may not import anything else
in ``spark``, so a frame type defined on the engine side would be unreachable from the
client that has to send it.

Two things live here that look like they belong elsewhere, and the reasoning is worth
recording because both placements will look wrong to a reader who has not hit the
constraint.

**The frame codec is here, not in the engine.** It is pure — bytes in, dataclass out, no
sockets — so it does not violate the rule that ``interfaces`` performs no I/O. The
*transport* is a different matter and lives in ``bootstrap``, where concrete types are
allowed.

**The channel is a Protocol, not a class.** ``spark.memory`` and ``spark.plugins`` are
independent layers by contract, so neither may import a connection object from the other
and there is no layer below both that is permitted to open a socket. The resolution is the
same one the rest of the runtime uses: the concrete channel is constructed once in
``bootstrap`` and injected into both, and both depend on the Protocol.
"""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any, ClassVar, Final, Protocol

from spark.common.context import Deadline
from spark.common.errors import SparkError
from spark.common.units import Bytes

MAX_FRAME_BYTES: Final = 8 * 1024 * 1024
"""A frame larger than this is refused unread.

Prompts cross this boundary, so the ceiling cannot be small — but it also cannot be
absent: a length prefix is a number an attacker or a bug controls, and allocating
whatever it claims is how one malformed frame exhausts the process.
"""

LENGTH_PREFIX_BYTES: Final = 4
"""Big-endian unsigned length, ahead of every payload.

Length-prefixed rather than newline-delimited. A newline delimiter requires the payload to
never contain a newline, which is false for prompts and for any JSON that pretty-prints,
and the failure mode is a silently truncated frame rather than an error.
"""


class EngineState(StrEnum):
    """Where the engine process is, as the supervisor sees it.

    Eight states rather than "up / down", for the same reason residency has nine: the
    collapsed version cannot answer the question that matters during an incident. A
    process that is spawning holds no memory and will serve shortly. One that is
    handshaking may be about to be refused for a capability mismatch. One that is LOST
    held memory a moment ago and the ledger describing it is gone. Those are different
    situations and "down" describes none of them.
    """

    ABSENT = "absent"
    """No process. Before the first spawn, or after a clean shutdown."""

    SPAWNING = "spawning"
    HANDSHAKING = "handshaking"
    """Connected, awaiting the device report. The reconciliation gate lives here."""

    DEVICE_READY = "device_ready"
    """Device up, no model loaded. Live and **not** ready — the normal state during a
    rollout, and restarting it would be a recovery loop chasing a non-fault."""

    SERVING = "serving"
    DRAINING = "draining"

    LOST = "lost"
    """The process died or stopped answering. Admission must fail closed here.

    The tempting behaviour is to keep admitting against the last known budget so the
    service stays up. That is an advisory ledger describing memory nobody owns, at the
    moment it is least likely to be right.
    """

    FAILED = "failed"
    """Terminal without an operator. Reached by exhausting the restart budget, or by a
    device that cannot satisfy the configuration."""

    @property
    def admits(self) -> bool:
        """Only ``SERVING`` admits work. Every other state refuses."""
        return self is EngineState.SERVING

    @property
    def holds_device_memory(self) -> bool:
        """Whether a process exists that may be holding allocations.

        ``LOST`` is deliberately false: the process is gone and so are its bytes. That is
        why a restart builds a fresh ledger from a fresh probe rather than trying to
        reconcile the old one.
        """
        return self in {EngineState.DEVICE_READY, EngineState.SERVING, EngineState.DRAINING}


class EngineFailureKind(StrEnum):
    """Why the engine is not usable, in a form an operator can act on."""

    SPAWN_FAILED = "spawn_failed"
    HANDSHAKE_TIMEOUT = "handshake_timeout"

    CAPABILITY_MISMATCH = "capability_mismatch"
    """The device is not the one the configuration describes. Fail closed at boot."""

    INSUFFICIENT_MEMORY = "insufficient_memory"
    """Measured allocatable fell below the configured total beyond tolerance.

    A boot refusal, not a warning. Starting anyway means every admission decision for the
    life of the process is computed against memory that does not exist, and the first
    symptom is an out-of-memory kill under load.
    """

    TRANSPORT_ERROR = "transport_error"
    RESTART_EXHAUSTED = "restart_exhausted"
    SHUTTING_DOWN = "shutting_down"


@dataclass(frozen=True, slots=True)
class EngineFailure:
    kind: EngineFailureKind
    detail: str
    """A stable code, never a formatted message: it reaches a metric label."""


@dataclass(frozen=True, slots=True)
class DeviceReport:
    """What the engine **measured**. The input to the handshake reconciliation.

    Every field is an observation. A report that restated configuration would make the
    reconciliation gate compare a number to itself, which is the failure this type exists
    to prevent.
    """

    compute_capability: str
    architecture: str
    driver_version: str
    cuda_version: str

    allocatable_bytes: Bytes
    """Measured, not nominal. The delta against the 128 GB specification is the first real
    input to the memory budget and is frequently surprising."""

    bandwidth_bytes_per_second: Bytes
    unified_memory_coherent: bool

    hbm_used_bytes: Bytes | None = None
    """NVML ``used`` when measured. ``None`` means not measured — never invent 0."""

    hbm_free_bytes: Bytes | None = None
    """NVML ``free`` when measured. ``None`` means not measured."""

    def to_payload(self) -> dict[str, Any]:
        body: dict[str, Any] = {
            "compute_capability": self.compute_capability,
            "architecture": self.architecture,
            "driver_version": self.driver_version,
            "cuda_version": self.cuda_version,
            "allocatable_bytes": int(self.allocatable_bytes),
            "bandwidth_bytes_per_second": int(self.bandwidth_bytes_per_second),
            "unified_memory_coherent": self.unified_memory_coherent,
        }
        if self.hbm_used_bytes is not None:
            body["hbm_used_bytes"] = int(self.hbm_used_bytes)
        if self.hbm_free_bytes is not None:
            body["hbm_free_bytes"] = int(self.hbm_free_bytes)
        return body

    @classmethod
    def from_payload(cls, payload: dict[str, Any]) -> DeviceReport:
        used_raw = payload.get("hbm_used_bytes")
        free_raw = payload.get("hbm_free_bytes")
        return cls(
            compute_capability=str(payload["compute_capability"]),
            architecture=str(payload["architecture"]),
            driver_version=str(payload["driver_version"]),
            cuda_version=str(payload["cuda_version"]),
            allocatable_bytes=Bytes(int(payload["allocatable_bytes"])),
            bandwidth_bytes_per_second=Bytes(int(payload["bandwidth_bytes_per_second"])),
            unified_memory_coherent=bool(payload["unified_memory_coherent"]),
            hbm_used_bytes=Bytes(int(used_raw)) if used_raw is not None else None,
            hbm_free_bytes=Bytes(int(free_raw)) if free_raw is not None else None,
        )


# --------------------------------------------------------------------------------------
# The wire contract
# --------------------------------------------------------------------------------------


class FrameKind(StrEnum):
    """What a frame is for. A closed set, so an unrecognised kind is a refusal."""

    HANDSHAKE = "handshake"

    RESERVE = "reserve"
    COMMIT = "commit"
    RELEASE = "release"
    RENEW = "renew"
    SNAPSHOT = "snapshot"
    """Observability-only ledger view. Never an admission input."""

    DESCRIBE = "describe"
    LOAD = "load"
    EXECUTE = "execute"
    RELEASE_SESSION = "release_session"
    STATS = "stats"

    CANCEL = "cancel"
    """Out of band, and never queued behind chunk traffic.

    A cancel that waits for the stream it is cancelling is not a cancel. The server reads
    it on its own path and applies it to the correlation it names.
    """

    CHUNK = "chunk"
    """One streamed increment. Many per correlation."""

    RESULT = "result"
    """A terminal reply. Exactly one per correlation, including for a stream."""

    ERROR = "error"


@dataclass(frozen=True, slots=True)
class Frame:
    """One message. Correlated, so a single connection can carry every call.

    A connection per request would make the admission path pay a connect on every call,
    inside a 200 ms budget.
    """

    correlation: str
    kind: FrameKind
    payload: dict[str, Any] = field(default_factory=dict)

    def encode(self) -> bytes:
        """Length-prefixed JSON.

        JSON rather than a binary codec because the payloads are small and legible, and
        because a wire format an operator can read during an incident is worth more than
        the bytes it costs. The prefix is what makes it a frame rather than a stream.
        """
        body = json.dumps(
            {"correlation": self.correlation, "kind": self.kind.value, "payload": self.payload},
            separators=(",", ":"),
        ).encode("utf-8")
        if len(body) > MAX_FRAME_BYTES:
            raise FrameError(f"frame of {len(body)} bytes exceeds the {MAX_FRAME_BYTES} ceiling")
        return len(body).to_bytes(LENGTH_PREFIX_BYTES, "big") + body

    @classmethod
    def decode(cls, body: bytes) -> Frame:
        """Parse one frame body. The length prefix is consumed by the reader.

        Every failure is a ``FrameError`` rather than a ``json`` or ``KeyError``: this is
        the boundary at which bytes the process did not author enter it, and a caller that
        has to catch three exception types will catch one.
        """
        try:
            document = json.loads(body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise FrameError("frame body is not valid UTF-8 JSON") from exc
        if not isinstance(document, dict):
            raise FrameError("frame body is not a JSON object")
        try:
            kind = FrameKind(str(document["kind"]))
        except (KeyError, ValueError) as exc:
            raise FrameError(f"unknown or missing frame kind: {document.get('kind')!r}") from exc
        payload = document.get("payload", {})
        if not isinstance(payload, dict):
            raise FrameError("frame payload is not a JSON object")
        return cls(correlation=str(document["correlation"]), kind=kind, payload=payload)


class FrameError(SparkError):
    """A frame could not be encoded or decoded. Always a protocol violation."""

    code: ClassVar[str] = "engine.frame_malformed"


class EngineChannel(Protocol):
    """A multiplexed connection to the engine.

    A Protocol because ``spark.memory`` and ``spark.plugins`` are independent layers and
    cannot share a concrete connection object; ``bootstrap`` builds one and injects it into
    both. It is also what lets every test above this line run against a fake channel with
    no socket at all.
    """

    async def call(self, frame: Frame, deadline: Deadline) -> Frame:
        """One request, one reply. Raises ``EngineUnavailableError`` if the engine is gone."""

    def stream(self, frame: Frame, deadline: Deadline) -> AsyncIterator[Frame]:
        """A request that yields many frames, terminated by ``RESULT`` or ``ERROR``.

        Not ``async def``: it returns the iterator directly, so a caller can attach to the
        stream without first awaiting a coroutine that has already started work — the same
        reasoning as ``ModelRunner.execute``.
        """

    async def cancel(self, correlation: str) -> None:
        """Send an out-of-band cancel. Best-effort and never raises.

        Best-effort because a lost cancel is not a leak: the engine's own deadline and the
        lease TTL both reclaim. The frame is the fast path; the timeouts are the backstop.
        """


class EngineUnavailableError(SparkError):
    """The engine could not be reached. Distinct from a refusal *by* the engine.

    A denial means the authority considered the request and said no. This means there is
    no authority, and the correct response is to fail closed rather than to substitute a
    local answer.
    """

    code: ClassVar[str] = "engine.unavailable"


class EngineControl(Protocol):
    """The supervisor, as the rest of the runtime sees it."""

    @property
    def state(self) -> EngineState: ...

    async def start(self, deadline: Deadline) -> DeviceReport:
        """Spawn, connect, handshake. Raises ``EngineStartupError`` on failure."""

    async def stop(self, deadline: Deadline) -> None:
        """SIGTERM, then kill at the deadline. A hung engine must not hold shutdown open."""


class EngineStartupError(SparkError):
    """The engine could not be brought up.

    Carries the ``EngineFailure`` rather than encoding it in the message, because the
    supervisor's caller decides between "refuse to boot" and "retry" on the *kind*, and
    parsing that back out of a string is how a decision path acquires a regex.
    """

    code: ClassVar[str] = "engine.startup_failed"

    def __init__(self, failure: EngineFailure) -> None:
        super().__init__(f"{failure.kind.value}: {failure.detail}")
        self.failure = failure
