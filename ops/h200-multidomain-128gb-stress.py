#!/usr/bin/env python3
"""Shinrai 128GB unified-memory multi-domain validation harness.

Exercises Corporate + Education + Factory AND the Spark resource plane
(POST /v1/generate|embed|rerank) so ledger outstanding/KV actually moves.

Does NOT change Spark policy, force Linux OOM, or invent NVML.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

hmac = __import__("hmac")

# ── config ──────────────────────────────────────────────────────────────────

PHYSICAL_CEILING_GB = float(os.environ.get("PHYSICAL_MEMORY_CEILING_GB", "128"))
MAX_TOTAL = int(os.environ.get("MAX_TOTAL_CONCURRENCY", "16"))
MODE = os.environ.get("HARNESS_MODE", "full")  # dry-run|prove-plane|concurrency|pressure|full|ceiling
INTENSITY = os.environ.get("WORKLOAD_INTENSITY", "HEAVY").upper()  # LIGHT|MEDIUM|HEAVY|PRESSURE

CORE = os.environ.get("CORE_URL", "http://127.0.0.1:3001").rstrip("/")
FACTORY = os.environ.get("FACTORY_URL", "http://127.0.0.1:8420").rstrip("/")
SPARK = os.environ.get("SPARK_URL", "http://127.0.0.1:8900").rstrip("/")
SPARK_TOKEN = os.environ.get("SHINRAI_SPARK_TOKEN", "<redacted: rotate and supply via environment>")
JWT_SECRET = os.environ.get("SUPABASE_JWT_SECRET", "")

REPO = Path(os.environ.get("REPO_ROOT", Path(__file__).resolve().parents[1]))
ARTIFACTS_ROOT = Path(os.environ.get("ARTIFACTS_ROOT", REPO / "artifacts" / "multidomain-128gb"))

DOC_TIMEOUT_S = float(os.environ.get("DOC_WORKLOAD_TIMEOUT_S", "180"))
FACTORY_TIMEOUT_S = float(os.environ.get("FACTORY_JOB_TIMEOUT_S", "420"))
SPARK_REQ_TIMEOUT_S = float(os.environ.get("SPARK_REQ_TIMEOUT_S", "300"))
POLL_S = float(os.environ.get("POLL_INTERVAL_S", "2"))
TIMELINE_S = float(os.environ.get("RESOURCE_SAMPLE_INTERVAL", os.environ.get("RESOURCE_SNAPSHOT_INTERVAL_S", "1")))
SUSTAINED_S = float(os.environ.get("SUSTAINED_PRESSURE_S", "300"))
# Laptop+H200 cutover: host MemAvailable is the CLIENT laptop, not H200 HBM.
# Default: treat host stop as advisory only (do not halt Spark pressure waves).
MEASUREMENT_HOST_IS_CLIENT = os.environ.get("MEASUREMENT_HOST_IS_CLIENT", "1") == "1"
HARD_AVAIL_STOP_BYTES = int(os.environ.get("HARD_PHYSICAL_STOP_AVAILABLE_BYTES", str(512 * 1024**2)))
# Only enforce host MemAvailable abort when measuring on the same box as Spark.
ENFORCE_HOST_PHYSICAL_STOP = os.environ.get(
    "ENFORCE_HOST_PHYSICAL_STOP",
    "0" if MEASUREMENT_HOST_IS_CLIENT else "1",
) == "1"
ACCOUNTING_DIVERGENCE_RATIO = float(os.environ.get("ACCOUNTING_DIVERGENCE_RATIO", "3.0"))
ACCOUNTING_DIVERGENCE_MIN_BYTES = int(os.environ.get("ACCOUNTING_DIVERGENCE_MIN_BYTES", str(2 * 1024**3)))
# ~0.57–0.83 GB KV reserved per long-context generate (genius measured coeffs).
# 90 GB KV pool ⇒ dozens of concurrent held streams needed to approach admission.
SPARK_PRESSURE_CONCURRENCY = int(os.environ.get("SPARK_PRESSURE_CONCURRENCY", "128"))
SPARK_HOLD_S = float(os.environ.get("SPARK_HOLD_S", "12"))
# Ceiling mode: hold TCP open without draining SSE so dispatched slots stall and
# queued admissions keep KV leases longer (until Spark request_timeout ~30s).
HOLD_NO_CONSUME = os.environ.get("SPARK_HOLD_NO_CONSUME", "1" if os.environ.get("HARNESS_MODE") == "ceiling" else "0") == "1"
ENABLE_SUSTAINED = os.environ.get("ENABLE_SUSTAINED", "0") == "1"
# Skip long domain 4/8 baselines + heavy mixed matrix (already proven in prior concurrency run).
SKIP_HEAVY_DOMAIN_RAMPS = os.environ.get("SKIP_HEAVY_DOMAIN_RAMPS", "0") == "1"
# Genius measured (base.toml): 13440 B/tok + 120 MiB/seq — used only for planning notes.
KV_BYTES_PER_TOKEN = int(os.environ.get("SPARK_KV_BYTES_PER_TOKEN", "13440"))
KV_SEQ_CONST_BYTES = int(os.environ.get("SPARK_KV_SEQ_CONST_BYTES", str(125829120)))
PINNED_ALIASES = ("genius", "embed", "rerank")
WARM_ALIASES = ("factory-vlm",)

CORP_TENANTS = [f"corp-stress-{i:03d}" for i in range(1, 9)]
EDU_TENANTS = [f"edu-stress-{i:03d}" for i in range(1, 9)]
FAC_TENANTS = [f"factory-stress-{i:03d}" for i in range(1, 9)]

FACTORY_FIXTURES = list(
    (REPO / "projects/shinrai/factory/eval/corpus/handwritten-sketch/images").glob("*.png")
)
MARKER = "SHINRAI-STRESS-MARKER"
PRESSURE_BANDS = [0.50, 0.60, 0.70, 0.75, 0.80, 0.85, 0.90, 0.93, 0.95, 0.97]

# Intensity → domain docs + Spark generate/embed/rerank knobs.
# Spark fairness charges est_prompt_tokens only; KV reserves prompt+output.
# Keep spark prompt short under pressure so the tenant bucket is not the false ceiling.
PROFILES: dict[str, dict[str, Any]] = {
    "LIGHT": {
        "doc_chars": 400,
        "prompt_chars": 800,
        "max_tokens": 512,
        "hold_s": 6,
        "embed_chars": 800,
        "rerank_n": 4,
    },
    "MEDIUM": {
        "doc_chars": 4_000,
        "prompt_chars": 1_600,
        "max_tokens": 4_096,
        "hold_s": 10,
        "embed_chars": 4_000,
        "rerank_n": 12,
    },
    "HEAVY": {
        "doc_chars": 16_000,
        "prompt_chars": 2_400,
        "max_tokens": 16_384,
        "hold_s": 16,
        "embed_chars": 12_000,
        "rerank_n": 24,
    },
    "PRESSURE": {
        "doc_chars": 32_000,
        "prompt_chars": 1_200,
        "max_tokens": 32_768,
        "hold_s": 24,
        "embed_chars": 8_000,
        "rerank_n": 16,
    },
}


def profile() -> dict[str, Any]:
    return PROFILES.get(INTENSITY, PROFILES["HEAVY"])


# ── helpers ─────────────────────────────────────────────────────────────────

def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def mint_jwt(tenant: str, product: str, ttl_s: int = 12 * 3600) -> str:
    if not JWT_SECRET:
        raise RuntimeError("SUPABASE_JWT_SECRET required to mint stress JWTs")
    header = b64url(json.dumps({"alg": "HS256", "typ": "JWT"}, separators=(",", ":")).encode())
    payload = {
        "sub": tenant,
        "tid": tenant,
        "prd": product,
        "role": "authenticated",
        "iat": int(time.time()),
        "exp": int(time.time()) + ttl_s,
    }
    body = b64url(json.dumps(payload, separators=(",", ":")).encode())
    sig = b64url(hmac.new(JWT_SECRET.encode(), f"{header}.{body}".encode(), hashlib.sha256).digest())
    return f"{header}.{body}.{sig}"


def http_json(
    method: str,
    url: str,
    *,
    headers: dict[str, str] | None = None,
    body: bytes | None = None,
    timeout: float = 60,
) -> tuple[int, Any, float]:
    hdrs = dict(headers or {})
    req = urllib.request.Request(url, data=body, headers=hdrs, method=method)
    t0 = time.perf_counter()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read()
            ms = (time.perf_counter() - t0) * 1000
            if not raw:
                return resp.status, None, ms
            try:
                return resp.status, json.loads(raw.decode()), ms
            except json.JSONDecodeError:
                return resp.status, raw.decode("utf-8", errors="replace")[:500], ms
    except urllib.error.HTTPError as exc:
        ms = (time.perf_counter() - t0) * 1000
        raw = exc.read()
        try:
            parsed = json.loads(raw.decode()) if raw else {"error": str(exc)}
        except json.JSONDecodeError:
            parsed = {"error": raw.decode("utf-8", errors="replace")[:500]}
        return exc.code, parsed, ms
    except Exception as exc:  # noqa: BLE001
        ms = (time.perf_counter() - t0) * 1000
        return 0, {"error": str(exc)}, ms


def resource_value(node: Any) -> Any:
    if isinstance(node, dict) and "value" in node:
        return node.get("value")
    return node


def percentile(values: list[float], pct: float) -> float | None:
    if not values:
        return None
    xs = sorted(values)
    if len(xs) == 1:
        return xs[0]
    k = (pct / 100.0) * (len(xs) - 1)
    f = int(k)
    c = min(f + 1, len(xs) - 1)
    if f == c:
        return xs[f]
    return xs[f] + (xs[c] - xs[f]) * (k - f)


def bytes_to_gb(n: Any) -> float | None:
    if n is None:
        return None
    try:
        return round(float(n) / (1000**3), 3)  # decimal GB for Spark CONFIGURED totals
    except (TypeError, ValueError):
        return None


def bytes_to_gib(n: Any) -> float | None:
    if n is None:
        return None
    try:
        return round(float(n) / (1024**3), 3)
    except (TypeError, ValueError):
        return None


def host_memory_bytes() -> dict[str, Any]:
    out: dict[str, Any] = {
        "provenance": "UNAVAILABLE",
        "total": None,
        "available": None,
        "used": None,
        "MemFree": None,
        "Cached": None,
        "SwapTotal": None,
        "SwapFree": None,
        "unit": "bytes",
    }
    try:
        import psutil  # type: ignore

        vm = psutil.virtual_memory()
        swap = psutil.swap_memory()
        out.update(
            {
                "provenance": "PSUTIL",
                "total": int(vm.total),
                "available": int(vm.available),
                "used": int(vm.used),
                "percent": float(vm.percent),
                "SwapTotal": int(swap.total),
                "SwapFree": int(swap.free),
            }
        )
        return out
    except Exception:
        pass
    meminfo = Path("/proc/meminfo")
    if meminfo.exists():
        vals: dict[str, int] = {}
        for line in meminfo.read_text(encoding="utf-8").splitlines():
            parts = line.split()
            if len(parts) >= 2 and parts[0].endswith(":"):
                try:
                    vals[parts[0][:-1]] = int(parts[1]) * 1024
                except ValueError:
                    pass
        total = vals.get("MemTotal")
        avail = vals.get("MemAvailable")
        if total and avail is not None:
            out.update(
                {
                    "provenance": "PROC_MEMINFO",
                    "total": total,
                    "available": avail,
                    "used": total - avail,
                    "MemFree": vals.get("MemFree"),
                    "Cached": vals.get("Cached"),
                    "SwapTotal": vals.get("SwapTotal"),
                    "SwapFree": vals.get("SwapFree"),
                }
            )
            return out
    try:
        r = subprocess.run(
            ["wmic", "OS", "get", "FreePhysicalMemory,TotalVisibleMemorySize", "/value"],
            capture_output=True,
            text=True,
            timeout=8,
            check=False,
        )
        kv: dict[str, int] = {}
        for line in r.stdout.splitlines():
            if "=" in line:
                k, v = line.strip().split("=", 1)
                if v.isdigit():
                    kv[k] = int(v) * 1024
        if "TotalVisibleMemorySize" in kv and "FreePhysicalMemory" in kv:
            total = kv["TotalVisibleMemorySize"]
            avail = kv["FreePhysicalMemory"]
            out.update({"provenance": "WMIC", "total": total, "available": avail, "used": total - avail})
    except Exception:
        pass
    return out


def process_rss_bytes() -> dict[str, Any]:
    """Best-effort RSS for known process name substrings. Never invents GPU HBM."""
    needles = {
        "spark": ("spark", "uvicorn"),
        "factory": ("factory", "8420"),
        "ocr": ("unlimited-ocr", "paddle"),
        "gbrain": ("gbrain",),
        "embed": ("embed", "bge-m3"),
        "rerank": ("rerank",),
        "core": ("core-be", "node"),
    }
    found: dict[str, list[dict[str, Any]]] = {k: [] for k in needles}
    try:
        import psutil  # type: ignore

        for p in psutil.process_iter(["pid", "name", "cmdline", "memory_info"]):
            try:
                info = p.info
                blob = " ".join(
                    [
                        str(info.get("name") or ""),
                        " ".join(info.get("cmdline") or []),
                    ]
                ).lower()
                rss = int(getattr(info.get("memory_info"), "rss", 0) or 0)
                if rss <= 0:
                    continue
                for key, toks in needles.items():
                    if any(t in blob for t in toks):
                        found[key].append({"pid": info.get("pid"), "rss_bytes": rss, "name": info.get("name")})
            except (psutil.Error, TypeError, ValueError):
                continue
    except Exception:
        return {"provenance": "UNAVAILABLE", "by_role": {}, "total_matched_rss_bytes": 0}
    totals = {k: sum(x["rss_bytes"] for x in v) for k, v in found.items()}
    return {
        "provenance": "PSUTIL",
        "by_role": found,
        "totals_bytes": totals,
        "total_matched_rss_bytes": sum(totals.values()),
        "unit": "bytes",
    }


def git_commit() -> str | None:
    try:
        r = subprocess.run(
            ["git", "-C", str(REPO), "rev-parse", "HEAD"],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
        return (r.stdout or "").strip() or None
    except Exception:
        return None


def classify_spark_reject(code: int, body: Any) -> str:
    blob = json.dumps(body).lower() if body is not None else ""
    msg = ""
    if isinstance(body, dict):
        msg = str(body.get("message") or body.get("reason") or "").lower()
    if "resource_exhausted" in blob:
        return "RESOURCE_EXHAUSTED"
    if "memory_denied" in blob or msg == "memory_denied":
        return "RESOURCE_EXHAUSTED"
    if "tenant_throttled" in blob or msg == "tenant_throttled":
        return "TENANT_THROTTLED"
    if code in (429, 503) and ("queue_full" in blob or msg == "queue_full"):
        return "ADMISSION_REJECTED"
    if code in (429, 503):
        return "ADMISSION_REJECTED"
    if code in (500, 502):
        return "HTTP_5XX"
    if 400 <= code < 500:
        return "HTTP_4XX"
    if code == 0:
        return "SERVICE_UNAVAILABLE"
    return "FAILED"


def is_memory_protective(taxonomy: str, admission: str) -> bool:
    """True only for resource/queue protection — not fairness tenant throttling."""
    if taxonomy in {"RESOURCE_EXHAUSTED", "QUEUED"}:
        return True
    if taxonomy == "ADMISSION_REJECTED":
        return True
    if admission in {"RESOURCE_EXHAUSTED", "QUEUED"}:
        return True
    return False


def estimate_kv_reserve_bytes(prompt_chars: int, max_tokens: int) -> int:
    """Planning estimate using measured genius coefficients (not authoritative)."""
    prompt_tok = max(1, prompt_chars // 4)
    return int(prompt_tok + max_tokens) * KV_BYTES_PER_TOKEN + KV_SEQ_CONST_BYTES


def doc_bytes(tenant: str, product: str, chars: int) -> bytes:
    pad = ("stress-pad " * 40)[: max(0, chars - 200)]
    text = (
        f"{MARKER}\ntenant={tenant}\nproduct={product}\nts={now_iso()}\n"
        f"intensity={INTENSITY}\n"
        "SHINRAI multi-domain stress document.\n"
        f"{pad}\n"
    )
    return text.encode("utf-8")[:chars]


def pick_factory_fixture(i: int) -> Path:
    if not FACTORY_FIXTURES:
        raise RuntimeError("No Factory handwritten-sketch PNG fixtures found")
    return FACTORY_FIXTURES[i % len(FACTORY_FIXTURES)]


# ── spark / timeline ────────────────────────────────────────────────────────

def extract_ledger(body: dict[str, Any]) -> dict[str, Any]:
    res = body.get("resources") or {}
    budget = body.get("budget") or {}
    pools = (budget.get("pools") or {}) if isinstance(budget, dict) else {}
    kv_pool = pools.get("kv") or {}
    accounting = body.get("accounting") or {}
    gpu = body.get("gpu") or {}

    def tagged_prov(key: str) -> str:
        raw = res.get(key)
        if isinstance(raw, dict):
            return str(raw.get("provenance") or "UNAVAILABLE")
        return "UNAVAILABLE"

    return {
        "spark_managed_capacity_bytes": resource_value(res.get("spark_managed_capacity_bytes")),
        "headroom_bytes": resource_value(res.get("headroom_bytes")),
        "kv_capacity_bytes": resource_value(res.get("kv_capacity_bytes")),
        "kv_reserved_bytes": resource_value(res.get("kv_reserved_bytes")),
        "kv_available_bytes": resource_value(res.get("kv_available_bytes")),
        "weights_committed_bytes": resource_value(res.get("weights_committed_bytes")),
        "physical_hbm_bytes": resource_value(res.get("physical_hbm_bytes")),
        "physical_hbm_provenance": tagged_prov("physical_hbm_bytes"),
        "total_hbm_bytes": resource_value(res.get("total_hbm_bytes")),
        "used_hbm_bytes": resource_value(res.get("used_hbm_bytes")),
        "free_hbm_bytes": resource_value(res.get("free_hbm_bytes")),
        "model_weight_bytes": resource_value(res.get("model_weight_bytes")),
        "kv_cache_bytes": resource_value(res.get("kv_cache_bytes")),
        "fragmentation_estimate_bytes": resource_value(res.get("fragmentation_estimate_bytes")),
        "unaccounted_hbm_bytes": resource_value(res.get("unaccounted_hbm_bytes")),
        "hardware_utilization": resource_value(res.get("hardware_utilization")),
        "hardware_utilization_provenance": tagged_prov("hardware_utilization"),
        "gpu_capability": gpu.get("capability"),
        "accounting": accounting if isinstance(accounting, dict) else {},
        "budget_total_device_bytes": budget.get("total_device_bytes") if isinstance(budget, dict) else None,
        "budget_allocatable_bytes": budget.get("allocatable_bytes") if isinstance(budget, dict) else None,
        "budget_outstanding_bytes": budget.get("outstanding_bytes") if isinstance(budget, dict) else None,
        "budget_headroom_bytes": budget.get("headroom_bytes") if isinstance(budget, dict) else None,
        "budget_utilisation": budget.get("utilisation") if isinstance(budget, dict) else None,
        "kv_pool_ceiling_bytes": kv_pool.get("ceiling_bytes") if isinstance(kv_pool, dict) else None,
        "kv_pool_outstanding_bytes": kv_pool.get("outstanding_bytes") if isinstance(kv_pool, dict) else None,
        "kv_pool_utilisation": kv_pool.get("utilisation") if isinstance(kv_pool, dict) else None,
        "queues": body.get("queues"),
        "admission_possible": (body.get("spark") or {}).get("admission_possible"),
        "engine_state": (body.get("spark") or {}).get("engine_state"),
        "ready": (body.get("spark") or {}).get("ready"),
    }


@dataclass
class SparkSnap:
    ts: str
    host_memory: dict[str, Any]
    processes: dict[str, Any]
    resources: dict[str, Any]
    ledger: dict[str, Any]
    budget: Any
    queues: Any
    aliases: list[dict[str, Any]]
    models: list[dict[str, Any]]
    raw_error: str | None = None


def snapshot_spark() -> SparkSnap:
    code, body, _ = http_json(
        "GET",
        f"{SPARK}/v1/status",
        headers={"Authorization": f"Bearer {SPARK_TOKEN}"},
        timeout=20,
    )
    host = host_memory_bytes()
    procs = process_rss_bytes()
    if code != 200 or not isinstance(body, dict):
        return SparkSnap(
            ts=now_iso(),
            host_memory=host,
            processes=procs,
            resources={},
            ledger={},
            budget=None,
            queues=None,
            aliases=[],
            models=[],
            raw_error=f"http={code} body={body!r}"[:400],
        )
    alias_map = {a.get("digest"): a.get("alias") for a in (body.get("aliases") or []) if isinstance(a, dict)}
    models = []
    for m in body.get("models") or []:
        if not isinstance(m, dict):
            continue
        models.append(
            {
                "alias": alias_map.get(m.get("digest")),
                "digest": m.get("digest"),
                "state": m.get("state"),
                "ready": m.get("ready"),
                "inflight": m.get("inflight"),
            }
        )
    return SparkSnap(
        ts=now_iso(),
        host_memory=host,
        processes=procs,
        resources=body.get("resources") or {},
        ledger=extract_ledger(body),
        budget=body.get("budget"),
        queues=body.get("queues"),
        aliases=list(body.get("aliases") or []),
        models=models,
    )


class EventLog:
    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.queue_events: list[dict[str, Any]] = []
        self.admission_events: list[dict[str, Any]] = []
        self.preemption_events: list[dict[str, Any]] = []
        self.residency_events: list[dict[str, Any]] = []

    def add(self, kind: str, event: dict[str, Any]) -> None:
        with self.lock:
            if kind == "queue":
                self.queue_events.append(event)
            elif kind == "admission":
                self.admission_events.append(event)
            elif kind == "preemption":
                self.preemption_events.append(event)
            elif kind == "residency":
                self.residency_events.append(event)


class Timeline:
    def __init__(self, events: EventLog) -> None:
        self.lock = threading.Lock()
        self.points: list[dict[str, Any]] = []
        self.memory_points: list[dict[str, Any]] = []
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self.events = events
        self.oom_risk = False  # measurement-host MemAvailable below threshold
        self.host_pressure_warned = False
        self.peak_outstanding = 0
        self.peak_kv = 0
        self.peak_kv_util = 0.0
        self.peak_budget_util = 0.0
        self.peak_host_used = 0
        self.peak_rss = 0
        self.min_headroom: int | None = None
        self.bands_reached: dict[str, str] = {f"{int(b*100)}%": "NOT_REACHED" for b in PRESSURE_BANDS}
        self._prev_models: dict[str, Any] = {}

    def start(self) -> None:
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, name="resource-timeline", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=TIMELINE_S + 2)

    def _loop(self) -> None:
        while not self._stop.is_set():
            self.capture()
            self._stop.wait(TIMELINE_S)

    def capture(self, jobs_meta: dict[str, Any] | None = None) -> dict[str, Any]:
        snap = snapshot_spark()
        led = snap.ledger or {}
        outstanding = int(led.get("budget_outstanding_bytes") or 0)
        kv = int(led.get("kv_reserved_bytes") or 0)
        headroom = led.get("budget_headroom_bytes")
        util = float(led.get("budget_utilisation") or 0.0)
        kv_util = float(led.get("kv_pool_utilisation") or 0.0)
        host_used = int((snap.host_memory or {}).get("used") or 0)
        host_avail = (snap.host_memory or {}).get("available")
        rss = int((snap.processes or {}).get("total_matched_rss_bytes") or 0)

        self.peak_outstanding = max(self.peak_outstanding, outstanding)
        self.peak_kv = max(self.peak_kv, kv)
        self.peak_kv_util = max(self.peak_kv_util, kv_util)
        self.peak_budget_util = max(self.peak_budget_util, util)
        self.peak_host_used = max(self.peak_host_used, host_used)
        self.peak_rss = max(self.peak_rss, rss)
        if isinstance(headroom, (int, float)):
            self.min_headroom = int(headroom) if self.min_headroom is None else min(self.min_headroom, int(headroom))

        for b in PRESSURE_BANDS:
            key = f"{int(b*100)}%"
            if self.bands_reached[key] == "NOT_REACHED" and (util >= b or kv_util >= b):
                self.bands_reached[key] = "OBSERVED"

        if isinstance(host_avail, int) and host_avail < HARD_AVAIL_STOP_BYTES:
            self.host_pressure_warned = True
            if ENFORCE_HOST_PHYSICAL_STOP:
                self.oom_risk = True
            # Client laptop MemAvailable must not abort remote H200 Spark pressure.

        # residency deltas
        cur = {m.get("alias"): m for m in snap.models if m.get("alias")}
        for alias, m in cur.items():
            prev = self._prev_models.get(alias)
            if prev and (prev.get("state") != m.get("state") or prev.get("ready") != m.get("ready")):
                self.events.add(
                    "residency",
                    {
                        "timestamp": snap.ts,
                        "model": alias,
                        "before_state": prev.get("state"),
                        "during_state": m.get("state"),
                        "ready": m.get("ready"),
                        "inflight": m.get("inflight"),
                    },
                )
        self._prev_models = cur

        qdepth = 0
        if isinstance(snap.queues, dict):
            qdepth = int(snap.queues.get("total_depth") or 0)
            if qdepth > 0:
                self.events.add("queue", {"timestamp": snap.ts, "total_depth": qdepth, "depths": snap.queues.get("depths")})

        point = {
            "timestamp": snap.ts,
            "spark": asdict(snap),
            "host_memory": snap.host_memory,
            "processes": {
                "provenance": (snap.processes or {}).get("provenance"),
                "total_matched_rss_bytes": rss,
                "totals_bytes": (snap.processes or {}).get("totals_bytes"),
            },
            "jobs": jobs_meta or {},
            "queues": snap.queues,
            "residents": snap.models,
            "ledger_outstanding_bytes": outstanding,
            "ledger_kv_reserved_bytes": kv,
            "budget_utilisation": util,
            "kv_pool_utilisation": kv_util,
        }
        mem_point = {
            "timestamp": snap.ts,
            "host": snap.host_memory,
            "ledger": led,
            "rss_total_bytes": rss,
            "unit": "bytes",
        }
        with self.lock:
            self.points.append(point)
            self.memory_points.append(mem_point)
        return point


# ── workload records ────────────────────────────────────────────────────────

@dataclass
class WorkRecord:
    domain: str
    tenant: str
    product: str
    intensity: str
    submitted_at: str
    accepted_at: str | None = None
    queued_at: str | None = None
    started_at: str | None = None
    first_status_at: str | None = None
    preempted_at: str | None = None
    resumed_at: str | None = None
    terminal_at: str | None = None
    admission: str = "UNKNOWN"
    taxonomy: str = "PENDING"
    status: str = "pending"
    http_submit: int | None = None
    error: str | None = None
    file_id: str | None = None
    job_id: str | None = None
    request_id: str | None = None
    retrieval_ids: list[str] = field(default_factory=list)
    retry_after: Any = None
    upload_ms: float | None = None
    ingest_ms: float | None = None
    query_ms: float | None = None
    queue_delay_ms: float | None = None
    time_to_first_status_ms: float | None = None
    time_to_terminal_ms: float | None = None
    factory_outcome: str | None = None
    spark_kv_reserved_during: int | None = None


# ── domain + spark workloads ────────────────────────────────────────────────

def run_doc_workload(domain: str, tenant: str, product: str, intensity: str) -> WorkRecord:
    prof = PROFILES.get(intensity, profile())
    rec = WorkRecord(
        domain=domain, tenant=tenant, product=product, intensity=intensity, submitted_at=now_iso()
    )
    token = mint_jwt(tenant, product)
    headers = {
        "Authorization": f"Bearer {token}",
        "x-shinrai-product": product,
        "Content-Type": "application/octet-stream",
    }
    data = doc_bytes(tenant, product, int(prof["doc_chars"]))
    fname = f"stress-{domain}-{tenant}-{intensity.lower()}.txt"
    url = f"{CORE}/agent/ingest?{urllib.parse.urlencode({'filename': fname})}"
    code, body, ms = http_json("POST", url, headers=headers, body=data, timeout=DOC_TIMEOUT_S)
    rec.http_submit = code
    rec.upload_ms = ms
    if code in (201, 200) and isinstance(body, dict) and isinstance(body.get("file"), dict):
        rec.admission = "ACCEPTED"
        rec.taxonomy = "SUCCESS"
        rec.accepted_at = now_iso()
        rec.file_id = body["file"].get("file_id")
        rec.status = "done"
        rec.first_status_at = rec.accepted_at
        rec.time_to_first_status_ms = ms
        rec.ingest_ms = ms
        meta = {}
        try:
            meta = json.loads(body["file"].get("meta") or "{}")
        except json.JSONDecodeError:
            meta = {}
        if str(meta.get("status") or "") == "failed":
            rec.status = "failed"
            rec.taxonomy = "FAILED"
            rec.error = str(meta.get("reason") or "ingest_failed")[:300]
    elif code == 202 and isinstance(body, dict) and isinstance(body.get("file"), dict):
        rec.admission = "ACCEPTED"
        rec.taxonomy = "QUEUED"
        rec.accepted_at = now_iso()
        rec.file_id = body["file"].get("file_id")
        rec.status = "processing"
    elif code in (429, 503):
        tax = classify_spark_reject(code, body)
        rec.admission = "RESOURCE_EXHAUSTED" if tax == "RESOURCE_EXHAUSTED" else "REJECTED"
        rec.taxonomy = tax
        rec.error = json.dumps(body)[:400]
        rec.retry_after = (body or {}).get("retry_after") or (body or {}).get("retry_after_ms") if isinstance(body, dict) else None
        rec.terminal_at = now_iso()
        return rec
    elif code in (0, 502, 500):
        rec.admission = "FAILED"
        rec.taxonomy = "HTTP_5XX" if code else "SERVICE_UNAVAILABLE"
        rec.error = json.dumps(body)[:400]
        rec.terminal_at = now_iso()
        return rec
    else:
        rec.admission = "REJECTED"
        rec.taxonomy = "HTTP_4XX"
        rec.error = json.dumps(body)[:400]
        rec.terminal_at = now_iso()
        return rec

    if rec.status == "processing" and rec.file_id:
        t0 = time.perf_counter()
        while (time.perf_counter() - t0) < DOC_TIMEOUT_S:
            fcode, fbody, _ = http_json(
                "GET",
                f"{CORE}/agent/files/{rec.file_id}",
                headers={"Authorization": f"Bearer {token}", "x-shinrai-product": product},
                timeout=30,
            )
            if fcode == 200 and isinstance(fbody, dict):
                meta = {}
                try:
                    meta = json.loads(fbody.get("meta") or "{}")
                except json.JSONDecodeError:
                    meta = {}
                st = str(meta.get("status") or fbody.get("status") or "")
                if rec.first_status_at is None and st:
                    rec.first_status_at = now_iso()
                    rec.time_to_first_status_ms = (time.perf_counter() - t0) * 1000
                if st in ("done", "failed"):
                    rec.status = st
                    rec.taxonomy = "SUCCESS" if st == "done" else "FAILED"
                    rec.ingest_ms = (time.perf_counter() - t0) * 1000
                    if st == "failed":
                        rec.error = str(meta.get("reason") or "ingest_failed")[:300]
                    break
            time.sleep(POLL_S)
        else:
            rec.status = "timeout"
            rec.admission = "TIMEOUT"
            rec.taxonomy = "TIMEOUT"
            rec.error = "doc_poll_timeout"
            rec.terminal_at = now_iso()
            rec.time_to_terminal_ms = (time.perf_counter() - t0) * 1000 + (rec.upload_ms or 0)
            return rec
    elif rec.status == "failed":
        rec.terminal_at = now_iso()
        rec.time_to_terminal_ms = rec.upload_ms
        return rec

    q = MARKER if product == "corporate" else f"tenant={tenant}"
    qcode, qbody, qms = http_json(
        "POST",
        f"{CORE}/agent/brain/search",
        headers={
            "Authorization": f"Bearer {token}",
            "x-shinrai-product": product,
            "Content-Type": "application/json",
        },
        body=json.dumps({"query": q}).encode(),
        timeout=60,
    )
    rec.query_ms = qms
    if qcode == 200 and isinstance(qbody, dict):
        results = qbody.get("results") or qbody.get("chunks") or []
        if isinstance(results, list):
            for r in results:
                if isinstance(r, dict):
                    rid = r.get("document_id") or r.get("chunk_id") or r.get("file_id")
                    if isinstance(rid, str):
                        rec.retrieval_ids.append(rid)
    elif qcode == 503:
        rec.error = (rec.error or "") + ";brain_unavailable"
    elif qcode not in (200, 503):
        rec.error = (rec.error or "") + f";search_http_{qcode}"

    rec.terminal_at = now_iso()
    rec.time_to_terminal_ms = (rec.upload_ms or 0) + (rec.query_ms or 0)
    if rec.time_to_first_status_ms is None:
        rec.time_to_first_status_ms = rec.upload_ms
    rec.queue_delay_ms = 0.0
    if rec.taxonomy == "PENDING":
        rec.taxonomy = "SUCCESS"
    return rec


def run_factory_workload(tenant: str, idx: int, intensity: str) -> WorkRecord:
    product = "factory"
    rec = WorkRecord(
        domain="factory", tenant=tenant, product=product, intensity=intensity, submitted_at=now_iso()
    )
    fixture = pick_factory_fixture(idx)
    data = fixture.read_bytes()
    boundary = "----shinrai-stress"
    body = (
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="file"; filename="{fixture.name}"\r\n'
        f"Content-Type: image/png\r\n\r\n"
    ).encode() + data + f"\r\n--{boundary}--\r\n".encode()
    headers = {
        "Content-Type": f"multipart/form-data; boundary={boundary}",
        "X-Shinrai-Tenant": tenant,
        "X-Shinrai-Product": product,
    }
    code, resp, ms = http_json("POST", f"{FACTORY}/jobs", headers=headers, body=body, timeout=120)
    rec.http_submit = code
    rec.upload_ms = ms
    if code in (200, 202) and isinstance(resp, dict) and resp.get("id"):
        rec.admission = "ACCEPTED"
        rec.accepted_at = now_iso()
        rec.job_id = str(resp["id"])
        rec.status = str(resp.get("status") or "extracting")
        rec.first_status_at = now_iso()
        rec.time_to_first_status_ms = ms
        rec.taxonomy = "SUCCESS"
    elif code in (429, 503):
        tax = classify_spark_reject(code, resp)
        rec.admission = "RESOURCE_EXHAUSTED" if tax == "RESOURCE_EXHAUSTED" else "REJECTED"
        rec.taxonomy = tax
        rec.error = json.dumps(resp)[:400]
        rec.retry_after = resp.get("retry_after") or resp.get("retry_after_ms") if isinstance(resp, dict) else None
        rec.terminal_at = now_iso()
        return rec
    else:
        rec.admission = "FAILED" if code in (0, 500, 502) else "REJECTED"
        rec.taxonomy = "HTTP_5XX" if code in (0, 500, 502) else "HTTP_4XX"
        rec.error = json.dumps(resp)[:400]
        rec.terminal_at = now_iso()
        return rec

    t0 = time.perf_counter()
    assert rec.job_id
    terminal = {"ready", "needs_clarify", "failed", "error"}
    while (time.perf_counter() - t0) < FACTORY_TIMEOUT_S:
        jcode, jbody, _ = http_json(
            "GET",
            f"{FACTORY}/jobs/{rec.job_id}",
            headers={"X-Shinrai-Tenant": tenant, "X-Shinrai-Product": product},
            timeout=30,
        )
        if jcode == 200 and isinstance(jbody, dict):
            st = str(jbody.get("status") or "")
            rec.status = st
            if st in terminal:
                rec.factory_outcome = st if st != "error" else "failed"
                rec.taxonomy = "CLARIFY" if st == "needs_clarify" else ("SUCCESS" if st == "ready" else "FAILED")
                rec.terminal_at = now_iso()
                rec.time_to_terminal_ms = (time.perf_counter() - t0) * 1000 + (rec.upload_ms or 0)
                if st == "failed":
                    errs = jbody.get("errors") or []
                    rec.error = json.dumps(errs)[:300]
                return rec
        elif jcode == 404:
            rec.error = "job_404_during_poll"
            rec.admission = "FAILED"
            rec.taxonomy = "FAILED"
            rec.terminal_at = now_iso()
            return rec
        time.sleep(POLL_S)

    rec.factory_outcome = "timeout"
    rec.admission = "TIMEOUT"
    rec.taxonomy = "TIMEOUT"
    rec.status = "timeout"
    rec.error = "factory_poll_timeout"
    rec.terminal_at = now_iso()
    rec.time_to_terminal_ms = FACTORY_TIMEOUT_S * 1000
    return rec


def run_spark_generate(
    *,
    intensity: str,
    tenant: str,
    hold_s: float | None = None,
    events: EventLog | None = None,
    timeline: Timeline | None = None,
    workload_class: str = "interactive",
    model: str = "genius",
    hold_no_consume: bool | None = None,
) -> WorkRecord:
    """Real Spark gateway generate — reserves KV on the ledger while stream is held."""
    prof = PROFILES.get(intensity, profile())
    hold = float(hold_s if hold_s is not None else prof["hold_s"])
    no_consume = HOLD_NO_CONSUME if hold_no_consume is None else hold_no_consume
    rec = WorkRecord(
        domain="spark-generate",
        tenant=tenant,
        product="spark",
        intensity=intensity,
        submitted_at=now_iso(),
    )
    prompt = ("SHINRAI spark pressure. " * 2000)[: int(prof["prompt_chars"])]
    payload = {
        "model": model,
        "prompt": prompt,
        "max_tokens": int(prof["max_tokens"]),
        "stream": True,
        "workload_class": workload_class,
    }
    raw = json.dumps(payload).encode()
    req = urllib.request.Request(
        f"{SPARK}/v1/generate",
        data=raw,
        headers={
            "Authorization": f"Bearer {SPARK_TOKEN}",
            "Content-Type": "application/json",
            "Accept": "text/event-stream",
        },
        method="POST",
    )
    t0 = time.perf_counter()
    try:
        with urllib.request.urlopen(req, timeout=SPARK_REQ_TIMEOUT_S) as resp:
            rec.http_submit = getattr(resp, "status", 200) or 200
            rec.admission = "ACCEPTED"
            rec.accepted_at = now_iso()
            rec.started_at = rec.accepted_at
            rec.first_status_at = rec.accepted_at
            rec.time_to_first_status_ms = (time.perf_counter() - t0) * 1000
            if timeline:
                led = (timeline.capture().get("spark") or {}).get("ledger") or {}
                rec.spark_kv_reserved_during = led.get("kv_reserved_bytes")
            # Hold the connection so the KV lease stays outstanding.
            deadline = time.perf_counter() + hold
            if no_consume:
                # Do not drain SSE: TCP backpressure stalls decode; queued admits keep leases.
                while time.perf_counter() < deadline:
                    time.sleep(0.25)
            else:
                while time.perf_counter() < deadline:
                    line = resp.readline()
                    if not line:
                        break
                    if rec.request_id is None and b"request_id" in line:
                        try:
                            chunk = json.loads(line.decode().removeprefix("data: ").strip())
                            if isinstance(chunk, dict):
                                rec.request_id = chunk.get("request_id")
                        except Exception:
                            pass
            rec.taxonomy = "SUCCESS"
            rec.status = "done"
            rec.terminal_at = now_iso()
            rec.time_to_terminal_ms = (time.perf_counter() - t0) * 1000
            return rec
    except urllib.error.HTTPError as exc:
        ms = (time.perf_counter() - t0) * 1000
        raw_b = exc.read()
        try:
            body = json.loads(raw_b.decode()) if raw_b else {"error": str(exc)}
        except json.JSONDecodeError:
            body = {"error": raw_b.decode("utf-8", errors="replace")[:400]}
        rec.http_submit = exc.code
        tax = classify_spark_reject(exc.code, body)
        rec.taxonomy = tax
        rec.admission = "RESOURCE_EXHAUSTED" if tax == "RESOURCE_EXHAUSTED" else "REJECTED"
        rec.error = json.dumps(body)[:400]
        rec.retry_after = body.get("retry_after_ms") or body.get("retry_after") if isinstance(body, dict) else None
        rec.terminal_at = now_iso()
        rec.time_to_terminal_ms = ms
        if events:
            events.add(
                "admission",
                {
                    "timestamp": now_iso(),
                    "domain": "spark-generate",
                    "tenant": tenant,
                    "model": model,
                    "http": exc.code,
                    "taxonomy": tax,
                    "body": body,
                    "intensity": intensity,
                },
            )
            if "queue" in json.dumps(body).lower():
                events.add("queue", {"timestamp": now_iso(), "source": "generate_reject", "body": body})
        return rec
    except Exception as exc:  # noqa: BLE001
        rec.http_submit = 0
        rec.admission = "FAILED"
        rec.taxonomy = "SERVICE_UNAVAILABLE"
        rec.error = str(exc)[:400]
        rec.terminal_at = now_iso()
        rec.time_to_terminal_ms = (time.perf_counter() - t0) * 1000
        return rec


def ensure_residents(out_dir: Path, timeline: Timeline, events: EventLog) -> dict[str, Any]:
    """Best-effort promote PINNED + WARM aliases so weight residency is in play."""
    before = snapshot_spark()
    results: list[dict[str, Any]] = []
    # embed / rerank via real APIs
    results.append(asdict(run_spark_embed("LIGHT", "spark-stress-001", events)))
    results.append(asdict(run_spark_rerank("LIGHT", "spark-stress-001", events)))
    # genius + factory-vlm via short generate (factory may cold-promote)
    for model in ("genius", "factory-vlm"):
        rec = run_spark_generate(
            intensity="LIGHT",
            tenant="spark-stress-001",
            hold_s=3.0,
            events=events,
            timeline=timeline,
            workload_class="interactive",
            model=model,
            hold_no_consume=False,
        )
        results.append(asdict(rec))
    after = snapshot_spark()
    aliases = {m.get("alias"): m for m in after.models if m.get("alias")}
    report = {
        "name": "ensure-residents",
        "before_aliases": before.models,
        "after_aliases": after.models,
        "weights_before": (before.ledger or {}).get("weights_committed_bytes"),
        "weights_after": (after.ledger or {}).get("weights_committed_bytes"),
        "ready": {
            a: bool(aliases.get(a, {}).get("ready"))
            for a in list(PINNED_ALIASES) + list(WARM_ALIASES)
        },
        "requests": results,
        "isolation_ok": True,
        "protective_admission_seen": False,
        "admissions": sorted({r.get("admission") for r in results}),
        "taxonomies": sorted({r.get("taxonomy") for r in results if r.get("taxonomy")}),
        "corp_n": 0,
        "edu_n": 0,
        "fac_n": 0,
        "spark_n": len(results),
        "corporate": summarize_domain([]),
        "education": summarize_domain([]),
        "factory": summarize_domain([]),
    }
    # avoid fragile WorkRecord rebuild — summarize from dicts lightly
    report["spark"] = {
        "submitted": len(results),
        "accepted": sum(1 for r in results if r.get("admission") == "ACCEPTED"),
        "rejected": sum(1 for r in results if r.get("admission") in ("REJECTED", "RESOURCE_EXHAUSTED")),
        "failed": sum(1 for r in results if r.get("admission") == "FAILED"),
        "taxonomies": sorted({r.get("taxonomy") for r in results if r.get("taxonomy")}),
    }
    (out_dir / "ensure-residents.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(
        f"[phase] ensure-residents ready={report['ready']} "
        f"weights_after={bytes_to_gb(report['weights_after'])}GB"
    )
    return {"phase": report, "records": [], "isolation": {"ok": True, "checks": []}}


def run_spark_embed(intensity: str, tenant: str, events: EventLog | None = None) -> WorkRecord:
    prof = PROFILES.get(intensity, profile())
    rec = WorkRecord(
        domain="spark-embed", tenant=tenant, product="spark", intensity=intensity, submitted_at=now_iso()
    )
    text = ("embed-pad " * 2000)[: int(prof["embed_chars"])]
    code, body, ms = http_json(
        "POST",
        f"{SPARK}/v1/embed",
        headers={"Authorization": f"Bearer {SPARK_TOKEN}", "Content-Type": "application/json"},
        body=json.dumps({"model": "embed", "input": text, "workload_class": "interactive"}).encode(),
        timeout=SPARK_REQ_TIMEOUT_S,
    )
    rec.http_submit = code
    rec.upload_ms = ms
    rec.time_to_terminal_ms = ms
    rec.terminal_at = now_iso()
    if code == 200:
        rec.admission = "ACCEPTED"
        rec.taxonomy = "SUCCESS"
        rec.status = "done"
        rec.accepted_at = now_iso()
    elif code in (429, 503):
        tax = classify_spark_reject(code, body)
        rec.admission = "RESOURCE_EXHAUSTED" if tax == "RESOURCE_EXHAUSTED" else "REJECTED"
        rec.taxonomy = tax
        rec.error = json.dumps(body)[:400]
        rec.retry_after = (body or {}).get("retry_after_ms") if isinstance(body, dict) else None
        if events:
            events.add("admission", {"timestamp": now_iso(), "domain": "spark-embed", "http": code, "body": body})
    else:
        rec.admission = "FAILED" if code in (0, 500, 502) else "REJECTED"
        rec.taxonomy = "HTTP_5XX" if code in (0, 500, 502) else "HTTP_4XX"
        rec.error = json.dumps(body)[:400]
    return rec


def run_spark_rerank(intensity: str, tenant: str, events: EventLog | None = None) -> WorkRecord:
    prof = PROFILES.get(intensity, profile())
    n = int(prof["rerank_n"])
    rec = WorkRecord(
        domain="spark-rerank", tenant=tenant, product="spark", intensity=intensity, submitted_at=now_iso()
    )
    passages = [f"passage-{i} " + ("x" * 200) for i in range(n)]
    code, body, ms = http_json(
        "POST",
        f"{SPARK}/v1/rerank",
        headers={"Authorization": f"Bearer {SPARK_TOKEN}", "Content-Type": "application/json"},
        body=json.dumps(
            {
                "model": "rerank",
                "query": f"{MARKER} rerank {tenant}",
                "passages": passages,
                "workload_class": "interactive",
            }
        ).encode(),
        timeout=SPARK_REQ_TIMEOUT_S,
    )
    rec.http_submit = code
    rec.upload_ms = ms
    rec.time_to_terminal_ms = ms
    rec.terminal_at = now_iso()
    if code == 200:
        rec.admission = "ACCEPTED"
        rec.taxonomy = "SUCCESS"
        rec.status = "done"
        rec.accepted_at = now_iso()
    elif code in (429, 503):
        tax = classify_spark_reject(code, body)
        rec.admission = "RESOURCE_EXHAUSTED" if tax == "RESOURCE_EXHAUSTED" else "REJECTED"
        rec.taxonomy = tax
        rec.error = json.dumps(body)[:400]
        if events:
            events.add("admission", {"timestamp": now_iso(), "domain": "spark-rerank", "http": code, "body": body})
    else:
        rec.admission = "FAILED" if code in (0, 500, 502) else "REJECTED"
        rec.taxonomy = "HTTP_5XX" if code in (0, 500, 502) else "HTTP_4XX"
        rec.error = json.dumps(body)[:400]
    return rec


# ── isolation ───────────────────────────────────────────────────────────────

def check_isolation(records: list[WorkRecord]) -> dict[str, Any]:
    checks: list[dict[str, Any]] = []
    ok = True
    file_owner: dict[str, tuple[str, str]] = {}
    for r in records:
        if r.file_id:
            file_owner[r.file_id] = (r.tenant, r.product)
        for rid in r.retrieval_ids:
            if rid in file_owner and file_owner[rid][0] != r.tenant:
                ok = False
                checks.append(
                    {
                        "id": "retrieval_cross_tenant",
                        "status": "fail",
                        "message": f"{r.tenant} saw doc {rid} owned by {file_owner[rid]}",
                    }
                )

    factory_recs = [r for r in records if r.domain == "factory" and r.job_id]
    for owner in factory_recs:
        for attacker in FAC_TENANTS:
            if attacker == owner.tenant:
                continue
            code, _, _ = http_json(
                "GET",
                f"{FACTORY}/jobs/{owner.job_id}",
                headers={"X-Shinrai-Tenant": attacker, "X-Shinrai-Product": "factory"},
                timeout=15,
            )
            if code != 404:
                ok = False
                checks.append(
                    {
                        "id": "factory_job_cross_tenant",
                        "status": "fail",
                        "message": f"{attacker} got http={code} for job of {owner.tenant}",
                    }
                )
            else:
                checks.append({"id": f"factory_wall_{owner.tenant}_vs_{attacker}", "status": "pass", "message": "404"})
            break

    doc_recs = [r for r in records if r.file_id and r.domain in ("corporate", "education")]
    for owner in doc_recs[:8]:
        other_product = "education" if owner.product == "corporate" else "corporate"
        token = mint_jwt(owner.tenant, other_product)
        code, _, _ = http_json(
            "GET",
            f"{CORE}/agent/files/{owner.file_id}",
            headers={"Authorization": f"Bearer {token}", "x-shinrai-product": other_product},
            timeout=15,
        )
        if code == 200:
            ok = False
            checks.append({"id": "file_cross_product", "status": "fail", "message": f"product {other_product} read {owner.file_id}"})
        else:
            checks.append({"id": "file_cross_product", "status": "pass", "message": f"http={code}"})

        foreign = CORP_TENANTS[0] if owner.product == "corporate" else EDU_TENANTS[0]
        if foreign == owner.tenant:
            foreign = CORP_TENANTS[1] if owner.product == "corporate" else EDU_TENANTS[1]
        token_f = mint_jwt(foreign, owner.product)
        code2, _, _ = http_json(
            "GET",
            f"{CORE}/agent/files/{owner.file_id}",
            headers={"Authorization": f"Bearer {token_f}", "x-shinrai-product": owner.product},
            timeout=15,
        )
        if code2 == 200:
            ok = False
            checks.append({"id": "file_cross_tenant", "status": "fail", "message": f"{foreign} read {owner.file_id}"})
        else:
            checks.append({"id": "file_cross_tenant", "status": "pass", "message": f"http={code2}"})

    if ok and not any(c["status"] == "fail" for c in checks):
        checks.append({"id": "isolation_summary", "status": "pass", "message": "no leaks observed"})
    return {"ok": ok and not any(c["status"] == "fail" for c in checks), "checks": checks}


# ── phase runners ───────────────────────────────────────────────────────────

def summarize_domain(recs: list[WorkRecord]) -> dict[str, Any]:
    term = [r.time_to_terminal_ms for r in recs if r.time_to_terminal_ms is not None]
    qdel = [r.queue_delay_ms for r in recs if r.queue_delay_ms is not None]
    return {
        "submitted": len(recs),
        "accepted": sum(1 for r in recs if r.admission == "ACCEPTED"),
        "queued": sum(1 for r in recs if r.taxonomy == "QUEUED"),
        "rejected": sum(1 for r in recs if r.admission in ("REJECTED", "RESOURCE_EXHAUSTED")),
        "failed": sum(1 for r in recs if r.admission == "FAILED" or r.status == "failed"),
        "timeout": sum(1 for r in recs if r.admission == "TIMEOUT" or r.status == "timeout"),
        "completed": sum(1 for r in recs if r.status in ("done", "ready", "needs_clarify")),
        "needs_clarify": sum(1 for r in recs if r.factory_outcome == "needs_clarify"),
        "resource_exhausted": sum(1 for r in recs if r.taxonomy == "RESOURCE_EXHAUSTED"),
        "admission_rejected": sum(1 for r in recs if r.taxonomy == "ADMISSION_REJECTED"),
        "tenant_throttled": sum(1 for r in recs if r.taxonomy == "TENANT_THROTTLED"),
        "p50_terminal_ms": percentile(term, 50),
        "p95_terminal_ms": percentile(term, 95),
        "max_terminal_ms": max(term) if term else None,
        "p50_queue_ms": percentile(qdel, 50),
        "p95_queue_ms": percentile(qdel, 95),
        "taxonomies": sorted({r.taxonomy for r in recs}),
    }


def run_mixed_phase(
    name: str,
    out_dir: Path,
    *,
    corp_n: int,
    edu_n: int,
    fac_n: int,
    intensity: str,
    timeline: Timeline,
    events: EventLog,
    spark_n: int = 0,
) -> dict[str, Any]:
    total = corp_n + edu_n + fac_n + spark_n
    if corp_n + edu_n + fac_n > MAX_TOTAL:
        raise RuntimeError(f"phase {name} domain total exceeds MAX_TOTAL_CONCURRENCY={MAX_TOTAL}")
    if timeline.oom_risk:
        return {
            "phase": {
                "name": name,
                "skipped": True,
                "reason": "OOM_RISK_STOP",
                "isolation_ok": True,
                "protective_admission_seen": False,
                "admissions": [],
            },
            "records": [],
            "isolation": {"ok": True, "checks": []},
        }

    before = timeline.capture()
    (out_dir / f"{name}-before.json").write_text(json.dumps(before, indent=2), encoding="utf-8")

    jobs: list[tuple[str, Any]] = []
    for i in range(corp_n):
        jobs.append(("corporate", (CORP_TENANTS[i % len(CORP_TENANTS)], "corporate", intensity)))
    for i in range(edu_n):
        jobs.append(("education", (EDU_TENANTS[i % len(EDU_TENANTS)], "education", intensity)))
    for i in range(fac_n):
        jobs.append(("factory", (FAC_TENANTS[i % len(FAC_TENANTS)], i, intensity)))
    for i in range(spark_n):
        jobs.append(("spark-generate", (f"spark-stress-{(i%8)+1:03d}", intensity)))

    records: list[WorkRecord] = []

    def _one(item: tuple[str, Any]) -> WorkRecord:
        domain, args = item
        if domain == "factory":
            tenant, idx, inten = args
            return run_factory_workload(tenant, idx, inten)
        if domain == "spark-generate":
            tenant, inten = args
            return run_spark_generate(
                intensity=inten,
                tenant=tenant,
                events=events,
                timeline=timeline,
                workload_class="bulk",
            )
        tenant, product, inten = args
        return run_doc_workload(domain, tenant, product, inten)

    with ThreadPoolExecutor(max_workers=max(1, total)) as pool:
        futs = [pool.submit(_one, j) for j in jobs]
        for fut in as_completed(futs):
            records.append(fut.result())
            if timeline.oom_risk:
                break

    during = timeline.capture()
    (out_dir / f"{name}-during.json").write_text(json.dumps(during, indent=2), encoding="utf-8")
    after = timeline.capture()
    (out_dir / f"{name}-after.json").write_text(json.dumps(after, indent=2), encoding="utf-8")

    isolation = check_isolation(records)
    (out_dir / f"{name}-isolation.json").write_text(json.dumps(isolation, indent=2), encoding="utf-8")
    (out_dir / f"{name}-requests.json").write_text(
        json.dumps([asdict(r) for r in records], indent=2), encoding="utf-8"
    )

    corp = [r for r in records if r.domain == "corporate"]
    edu = [r for r in records if r.domain == "education"]
    fac = [r for r in records if r.domain == "factory"]
    spark = [r for r in records if r.domain.startswith("spark-")]
    admissions = {r.admission for r in records}
    taxonomies = {r.taxonomy for r in records}
    protective = any(is_memory_protective(r.taxonomy, r.admission) for r in records)

    led = (after.get("spark") or {}).get("ledger") or after.get("ledger") or {}
    # after is timeline point
    if "ledger_outstanding_bytes" in after:
        outstanding = after.get("ledger_outstanding_bytes")
        kv = after.get("ledger_kv_reserved_bytes")
        util = after.get("budget_utilisation")
    else:
        outstanding = led.get("budget_outstanding_bytes")
        kv = led.get("kv_reserved_bytes")
        util = led.get("budget_utilisation")

    phase = {
        "name": name,
        "intensity": intensity,
        "corp_n": corp_n,
        "edu_n": edu_n,
        "fac_n": fac_n,
        "spark_n": spark_n,
        "corporate": summarize_domain(corp),
        "education": summarize_domain(edu),
        "factory": summarize_domain(fac),
        "spark": summarize_domain(spark),
        "isolation_ok": isolation["ok"],
        "protective_admission_seen": protective,
        "tenant_throttled": sum(1 for r in records if r.taxonomy == "TENANT_THROTTLED"),
        "admissions": sorted(admissions),
        "taxonomies": sorted(taxonomies),
        "spark_outstanding_bytes": outstanding,
        "spark_kv_reserved_bytes": kv,
        "budget_utilisation": util,
        "host_used_bytes": (after.get("host_memory") or {}).get("used"),
        "models_after": after.get("residents") or after.get("models"),
        "oom_risk_stop": timeline.oom_risk,
    }
    (out_dir / f"{name}-summary.json").write_text(json.dumps(phase, indent=2), encoding="utf-8")
    print(
        f"[phase] {name} inten={intensity} C={corp_n} E={edu_n} F={fac_n} S={spark_n} "
        f"iso={'PASS' if isolation['ok'] else 'FAIL'} "
        f"adm={sorted(admissions)} "
        f"out_gb={bytes_to_gb(outstanding)} kv_gb={bytes_to_gb(kv)} util={util}"
    )
    return {"phase": phase, "records": records, "isolation": isolation}


def run_spark_pressure_wave(
    name: str,
    out_dir: Path,
    *,
    intensity: str,
    concurrency: int,
    timeline: Timeline,
    events: EventLog,
    hold_s: float | None = None,
) -> dict[str, Any]:
    """Hold N concurrent Spark generates to grow KV ledger toward pool ceiling."""
    before_out = timeline.peak_outstanding
    before_kv = timeline.peak_kv
    before_host = timeline.peak_host_used
    before = timeline.capture()
    (out_dir / f"{name}-before.json").write_text(json.dumps(before, indent=2), encoding="utf-8")

    prof = PROFILES.get(intensity, profile())
    hold = float(hold_s if hold_s is not None else max(float(prof["hold_s"]), SPARK_HOLD_S))
    planned_kv = estimate_kv_reserve_bytes(int(prof["prompt_chars"]), int(prof["max_tokens"])) * concurrency

    records: list[WorkRecord] = []
    with ThreadPoolExecutor(max_workers=max(1, concurrency + 8)) as pool:
        futs = []
        for i in range(concurrency):
            futs.append(
                pool.submit(
                    run_spark_generate,
                    intensity=intensity,
                    tenant=f"spark-stress-{(i % 8) + 1:03d}",
                    hold_s=hold,
                    events=events,
                    timeline=timeline,
                    # bulk queue_depth=256 — needed to approach 90GB KV pool
                    workload_class="bulk",
                    hold_no_consume=HOLD_NO_CONSUME,
                )
            )
            # Ceiling mode: fire as fast as possible so leases overlap inside request_timeout.
            if not HOLD_NO_CONSUME:
                time.sleep(0.02)
        for i in range(min(2, concurrency)):
            futs.append(pool.submit(run_spark_embed, "LIGHT", f"spark-stress-{(i % 8) + 1:03d}", events))
        for i in range(min(2, concurrency)):
            futs.append(pool.submit(run_spark_rerank, "LIGHT", f"spark-stress-{(i % 8) + 1:03d}", events))
        # Always drain all futures — do not drop in-flight evidence on host warn.
        for fut in as_completed(futs):
            try:
                records.append(fut.result())
            except Exception as exc:  # noqa: BLE001
                records.append(
                    WorkRecord(
                        domain="spark-generate",
                        tenant="spark-stress-000",
                        product="spark",
                        intensity=intensity,
                        submitted_at=now_iso(),
                        admission="FAILED",
                        taxonomy="FAILED",
                        status="failed",
                        error=str(exc)[:400],
                        terminal_at=now_iso(),
                    )
                )

    # brief observe peak while draining
    for _ in range(8):
        timeline.capture()
        time.sleep(0.4)

    after = timeline.capture()
    (out_dir / f"{name}-after.json").write_text(json.dumps(after, indent=2), encoding="utf-8")
    (out_dir / f"{name}-requests.json").write_text(
        json.dumps([asdict(r) for r in records], indent=2), encoding="utf-8"
    )

    admissions = {r.admission for r in records}
    taxonomies = {r.taxonomy for r in records}
    protective = any(is_memory_protective(r.taxonomy, r.admission) for r in records)
    delta_out = max(0, timeline.peak_outstanding - before_out)
    delta_kv = max(0, timeline.peak_kv - before_kv)
    delta_host = max(0, timeline.peak_host_used - before_host)

    phase = {
        "name": name,
        "intensity": intensity,
        "spark_n": concurrency,
        "hold_s": hold,
        "planned_kv_reserve_bytes": planned_kv,
        "planned_kv_reserve_gb": bytes_to_gb(planned_kv),
        "corp_n": 0,
        "edu_n": 0,
        "fac_n": 0,
        "spark": summarize_domain(records),
        "corporate": summarize_domain([]),
        "education": summarize_domain([]),
        "factory": summarize_domain([]),
        "isolation_ok": True,
        "protective_admission_seen": protective,
        "admissions": sorted(admissions),
        "taxonomies": sorted(taxonomies),
        "peak_outstanding_bytes": timeline.peak_outstanding,
        "peak_kv_reserved_bytes": timeline.peak_kv,
        "peak_kv_utilisation": timeline.peak_kv_util,
        "peak_budget_utilisation": timeline.peak_budget_util,
        "ledger_delta_bytes": delta_out,
        "kv_delta_bytes": delta_kv,
        "host_delta_bytes": delta_host,
        "budget_utilisation_peak": after.get("budget_utilisation"),
        "kv_pool_utilisation_peak": timeline.peak_kv_util,
        "bands_reached": dict(timeline.bands_reached),
        "oom_risk_stop": timeline.oom_risk,
        "host_pressure_warned": timeline.host_pressure_warned,
        "measurement_host_is_client": MEASUREMENT_HOST_IS_CLIENT,
    }
    (out_dir / f"{name}-summary.json").write_text(json.dumps(phase, indent=2), encoding="utf-8")
    print(
        f"[phase] {name} inten={intensity} S={concurrency} hold={hold}s "
        f"peak_out_gb={bytes_to_gb(timeline.peak_outstanding)} "
        f"peak_kv_gb={bytes_to_gb(timeline.peak_kv)} "
        f"kv_util={timeline.peak_kv_util:.3f} "
        f"adm={sorted(admissions)} tax={sorted(taxonomies)}"
    )
    return {"phase": phase, "records": records, "isolation": {"ok": True, "checks": []}}


def run_recovery(name: str, out_dir: Path, timeline: Timeline) -> dict[str, Any]:
    t0 = time.perf_counter()
    peak = timeline.peak_outstanding
    drained = False
    while time.perf_counter() - t0 < 45:
        pt = timeline.capture()
        out = int(pt.get("ledger_outstanding_bytes") or 0)
        q = 0
        if isinstance(pt.get("queues"), dict):
            q = int(pt["queues"].get("total_depth") or 0)
        if out < 1_000_000 and q == 0:
            drained = True
            break
        time.sleep(1)
    # small probe after drain
    probe = run_spark_generate(intensity="LIGHT", tenant="spark-stress-001", hold_s=2)
    after = timeline.capture()
    phase = {
        "name": name,
        "peak_outstanding_bytes": peak,
        "drained": drained,
        "drain_s": round(time.perf_counter() - t0, 2),
        "probe_admission": probe.admission,
        "probe_taxonomy": probe.taxonomy,
        "after_outstanding_bytes": after.get("ledger_outstanding_bytes"),
        "isolation_ok": True,
        "protective_admission_seen": False,
        "admissions": [probe.admission],
        "corp_n": 0,
        "edu_n": 0,
        "fac_n": 0,
        "spark_n": 1,
        "corporate": summarize_domain([]),
        "education": summarize_domain([]),
        "factory": summarize_domain([]),
        "spark": summarize_domain([probe]),
    }
    (out_dir / f"{name}-summary.json").write_text(json.dumps(phase, indent=2), encoding="utf-8")
    (out_dir / f"{name}-requests.json").write_text(json.dumps([asdict(probe)], indent=2), encoding="utf-8")
    print(f"[phase] {name} drained={drained} drain_s={phase['drain_s']} probe={probe.admission}")
    return {"phase": phase, "records": [probe], "isolation": {"ok": True, "checks": []}}


def run_burst(name: str, out_dir: Path, timeline: Timeline, events: EventLog) -> dict[str, Any]:
    # idle sample
    timeline.capture()
    time.sleep(1)
    wave = run_spark_pressure_wave(
        name,
        out_dir,
        intensity="PRESSURE",
        concurrency=min(SPARK_PRESSURE_CONCURRENCY, 48),
        timeline=timeline,
        events=events,
        hold_s=max(SPARK_HOLD_S, 15),
    )
    return wave


def pinned_disrupted(before_models: list[dict[str, Any]], after_models: list[dict[str, Any]]) -> bool:
    pinned = {"genius", "embed", "rerank"}
    b = {m.get("alias"): m for m in before_models if m.get("alias") in pinned}
    a = {m.get("alias"): m for m in after_models if m.get("alias") in pinned}
    for name in pinned:
        bm, am = b.get(name), a.get(name)
        if not bm or not am:
            continue
        if bm.get("ready") and not am.get("ready"):
            return True
        if str(bm.get("state")).lower() == "ready" and str(am.get("state")).lower() not in (
            "ready",
            "warming",
            "reserved",
        ):
            return True
    return False


def hbm_accounting_table(snap: SparkSnap) -> dict[str, Any]:
    """Side-by-side ledger vs NVML figures for acceptance reports."""
    led = snap.ledger or {}
    weights = int(led.get("weights_committed_bytes") or led.get("model_weight_bytes") or 0)
    kv = int(led.get("kv_reserved_bytes") or led.get("kv_cache_bytes") or 0)
    ledger_memory = int(led.get("budget_outstanding_bytes") or (weights + kv))
    actual_nvml = led.get("used_hbm_bytes")
    unaccounted = led.get("unaccounted_hbm_bytes")
    if unaccounted is None and actual_nvml is not None:
        unaccounted = int(actual_nvml) - ledger_memory
    variance = None
    variance_fail = False
    if actual_nvml is not None and int(actual_nvml) > 0:
        variance = abs(ledger_memory - int(actual_nvml)) / float(actual_nvml)
        variance_fail = variance > 0.05
    return {
        "ledger_memory": ledger_memory,
        "actual_nvml_memory": actual_nvml,
        "kv_cache_memory": kv,
        "model_weight_memory": weights,
        "unaccounted_memory": unaccounted,
        "fragmentation_estimate": led.get("fragmentation_estimate_bytes"),
        "physical_hbm_provenance": led.get("physical_hbm_provenance"),
        "variance_ratio": variance,
        "variance_exceeds_5pct": variance_fail,
    }


def compute_accounting_divergence(
    timeline: Timeline, start_snap: SparkSnap, end_snap: SparkSnap | None = None
) -> dict[str, Any]:
    """Compare Spark ledger growth vs host/RSS growth; NVML vs ledger when available."""
    start_out = int((start_snap.ledger or {}).get("budget_outstanding_bytes") or 0)
    start_host = int((start_snap.host_memory or {}).get("used") or 0)
    start_rss = int((start_snap.processes or {}).get("total_matched_rss_bytes") or 0)
    ledger_delta = max(0, timeline.peak_outstanding - start_out)
    host_delta = max(0, timeline.peak_host_used - start_host)
    rss_delta = max(0, timeline.peak_rss - start_rss)
    observed = max(host_delta, rss_delta)
    divergence = False
    reason = None
    # Gap type A: ledger stayed ~0 while host/RSS grew a lot under Spark generate
    # Gap type B: host grew >> ledger by ratio
    if ledger_delta < 64 * 1024**2 and observed >= ACCOUNTING_DIVERGENCE_MIN_BYTES:
        # If we know we drove Spark and ledger DID move in peaks, use peak_outstanding instead
        if timeline.peak_outstanding >= 64 * 1024**2:
            ledger_delta = timeline.peak_outstanding
    if ledger_delta >= 64 * 1024**2 and observed >= ACCOUNTING_DIVERGENCE_MIN_BYTES:
        if observed > ledger_delta * ACCOUNTING_DIVERGENCE_RATIO:
            divergence = True
            reason = "observed_memory_growth_exceeds_ledger_by_ratio"
    # weights_committed stays 0 while models ready → enforcement/accounting note
    probe_snap = end_snap or start_snap
    weights = int((probe_snap.ledger or {}).get("weights_committed_bytes") or 0)
    gap_notes: list[str] = []
    if weights == 0 and any(m.get("ready") for m in probe_snap.models):
        gap_notes.append(
            "RESOURCE-MANAGEMENT-ENFORCEMENT GAP: models ready but weights_committed_bytes=0 "
            "(WEIGHTS lease not reflected on control-plane ledger — renew/rebind failed)"
        )
        divergence = True
        reason = reason or "weights_committed_zero_while_ready"
    hbm_table = hbm_accounting_table(probe_snap)
    if hbm_table.get("variance_exceeds_5pct"):
        divergence = True
        reason = reason or "ledger_vs_nvml_variance_exceeds_5pct"
        gap_notes.append(
            f"ACCOUNTING VARIANCE FAIL: |ledger-nvml|/nvml="
            f"{hbm_table.get('variance_ratio'):.4f} > 0.05 "
            f"(ledger={hbm_table['ledger_memory']} nvml={hbm_table['actual_nvml_memory']})"
        )
    elif hbm_table.get("actual_nvml_memory") is None:
        gap_notes.append(
            "physical_hbm/NVML used UNAVAILABLE on /v1/status — cannot prove H200 HBM accounting"
        )
    return {
        "spark_ledger_delta_bytes": ledger_delta,
        "observed_host_delta_bytes": host_delta,
        "observed_rss_delta_bytes": rss_delta,
        "peak_outstanding_bytes": timeline.peak_outstanding,
        "peak_kv_reserved_bytes": timeline.peak_kv,
        "divergence": divergence,
        "reason": reason,
        "threshold_ratio": ACCOUNTING_DIVERGENCE_RATIO,
        "threshold_min_bytes": ACCOUNTING_DIVERGENCE_MIN_BYTES,
        "gap_notes": gap_notes,
        "hbm_side_by_side": hbm_table,
        "unit": "bytes",
    }


# ── report ──────────────────────────────────────────────────────────────────

def write_full_report(
    out_dir: Path,
    phases: list[dict[str, Any]],
    timeline: Timeline,
    events: EventLog,
    start_snap: SparkSnap,
    end_snap: SparkSnap,
    config: dict[str, Any],
) -> dict[str, Any]:
    all_iso_ok = all(p.get("isolation", {}).get("ok", True) for p in phases)
    protective_phase = next((p["phase"] for p in phases if p["phase"].get("protective_admission_seen")), None)
    start_out = int((start_snap.ledger or {}).get("budget_outstanding_bytes") or 0)
    start_kv = int((start_snap.ledger or {}).get("kv_reserved_bytes") or 0)
    # Real proof = KV/outstanding grew ABOVE resident-weight baseline (not just weights lease).
    ledger_delta = max(0, timeline.peak_outstanding - start_out)
    kv_delta = max(0, timeline.peak_kv - start_kv)
    ledger_moved = kv_delta > 64 * 1024**2 or ledger_delta > 64 * 1024**2
    accounting = compute_accounting_divergence(timeline, start_snap, end_snap)
    (out_dir / "accounting-divergence.json").write_text(json.dumps(accounting, indent=2), encoding="utf-8")

    disrupted = pinned_disrupted(start_snap.models, end_snap.models)
    spark_crash = end_snap.raw_error is not None and "http=0" in (end_snap.raw_error or "")
    oom = timeline.oom_risk  # only True when ENFORCE_HOST_PHYSICAL_STOP
    host_warn = timeline.host_pressure_warned

    baselines = {p["phase"]["name"]: p["phase"] for p in phases if "baseline" in p["phase"]["name"]}
    mixed = [p["phase"] for p in phases if p["phase"]["name"].startswith("mixed-")]

    def safe_n(domain: str) -> int | None:
        best = 0
        for p in mixed:
            if not p.get("isolation_ok") or p.get("protective_admission_seen"):
                continue
            key = {"corporate": "corp_n", "education": "edu_n", "factory": "fac_n"}[domain]
            best = max(best, int(p.get(key) or 0))
        return best or None

    starvation_notes: list[str] = []
    m222 = next((p for p in mixed if p["name"] == "mixed-2-2-2"), None)
    for domain, bname in (
        ("corporate", "baseline-corporate"),
        ("education", "baseline-education"),
        ("factory", "baseline-factory"),
    ):
        b = baselines.get(bname) or baselines.get(f"baseline-{domain}-1")
        if not b or not m222:
            continue
        bp = (b.get(domain) or {}).get("p95_terminal_ms")
        mp = (m222.get(domain) or {}).get("p95_terminal_ms")
        if bp and mp and bp > 0:
            deg = (mp - bp) / bp * 100
            starvation_notes.append(f"{domain}: baseline_p95={bp:.0f}ms mixed_2+2+2_p95={mp:.0f}ms ({deg:+.0f}%)")

    first_queue = None
    first_reject = None
    first_tenant_throttle = None
    resource_exhausted = False
    for p in phases:
        ph = p["phase"]
        taxes = ph.get("taxonomies") or []
        if first_queue is None and ("QUEUED" in ph.get("admissions", []) or "QUEUED" in taxes):
            first_queue = ph["name"]
        if first_reject is None and ph.get("protective_admission_seen"):
            first_reject = ph["name"]
        if first_tenant_throttle is None and "TENANT_THROTTLED" in taxes:
            first_tenant_throttle = ph["name"]
        if "RESOURCE_EXHAUSTED" in taxes or "RESOURCE_EXHAUSTED" in (ph.get("admissions") or []):
            resource_exhausted = True

    # fairness shares across mixed phases
    all_recs = [r for p in phases for r in p.get("records") or []]
    domain_recs = {
        "corporate": [r for r in all_recs if r.domain == "corporate"],
        "education": [r for r in all_recs if r.domain == "education"],
        "factory": [r for r in all_recs if r.domain == "factory"],
    }
    fairness = {}
    total_sub = sum(len(v) for v in domain_recs.values()) or 1
    for d, rs in domain_recs.items():
        fairness[d] = {
            "share_submitted": round(len(rs) / total_sub, 3),
            "share_accepted": round(sum(1 for r in rs if r.admission == "ACCEPTED") / max(1, len(rs)), 3),
            "share_rejected": round(sum(1 for r in rs if r.admission in ("REJECTED", "RESOURCE_EXHAUSTED")) / max(1, len(rs)), 3),
            "avg_terminal_ms": (sum(r.time_to_terminal_ms or 0 for r in rs) / max(1, len(rs))) if rs else None,
        }

    # Verdicts
    concurrency_verdict = "PASS" if all_iso_ok and not spark_crash and not disrupted else "FAIL"

    if not ledger_moved:
        mem_mgmt = "NOT REACHED"
    elif protective_phase and ledger_moved and not spark_crash:
        mem_mgmt = "PASS"
    elif ledger_moved and not protective_phase:
        # Ledger moves under real /v1/generate but admission/queue bands not hit.
        mem_mgmt = "CONDITIONAL"
    else:
        mem_mgmt = "FAIL"

    hbm_side = accounting.get("hbm_side_by_side") or {}
    hard_acct_fail = accounting.get("reason") in {
        "weights_committed_zero_while_ready",
        "ledger_vs_nvml_variance_exceeds_5pct",
    } or bool(hbm_side.get("variance_exceeds_5pct"))
    if hard_acct_fail:
        acct_verdict = "FAIL"
    elif accounting["divergence"] and mem_mgmt == "PASS":
        acct_verdict = "CONDITIONAL"
    elif accounting["divergence"] and oom:
        acct_verdict = "FAIL"
    elif accounting["gap_notes"] and not accounting["divergence"]:
        acct_verdict = "CONDITIONAL"
    else:
        acct_verdict = "PASS" if ledger_moved else "CONDITIONAL"

    if concurrency_verdict == "FAIL" or mem_mgmt == "FAIL" or acct_verdict == "FAIL":
        overall = "FAIL"
    elif oom and not protective_phase and ENFORCE_HOST_PHYSICAL_STOP:
        # Same-box physical stop without Spark admission → conditional.
        overall = "CONDITIONAL GO"
    elif mem_mgmt in ("NOT REACHED", "CONDITIONAL") or acct_verdict == "CONDITIONAL":
        overall = "CONDITIONAL GO"
    else:
        overall = "PASS"

    # Host client pressure alone is never FAIL (laptop ≠ H200 HBM).
    if host_warn and MEASUREMENT_HOST_IS_CLIENT and overall == "FAIL" and concurrency_verdict != "FAIL":
        overall = "CONDITIONAL GO"

    # If isolation fail → overall FAIL
    if not all_iso_ok:
        overall = "FAIL"
        concurrency_verdict = "FAIL"

    corp_safe = safe_n("corporate")
    edu_safe = safe_n("education")
    fac_safe = safe_n("factory")
    max_mix = None
    for p in reversed(mixed):
        if p.get("isolation_ok") and not p.get("protective_admission_seen"):
            max_mix = f"{p.get('corp_n')}+{p.get('edu_n')}+{p.get('fac_n')}"
            break

    # pressure band table vs architecture expectations
    pressure_table = {}
    expectations = {
        "75%": "stop speculative caching / defragment",
        "85%": "demote warm candidates / refuse long-context",
        "93%": "preempt lowest-priority sequence",
        "97%": "hard shed RESOURCE_EXHAUSTED",
    }
    for band, expected in expectations.items():
        observed = timeline.bands_reached.get(band, "NOT_REACHED")
        pressure_table[band] = {
            "EXPECTED": expected,
            "OBSERVED": observed,
            "RESULT": "NOT_REACHED" if observed == "NOT_REACHED" else "OBSERVED_BAND_ONLY",
        }

    preemption_observed = len(events.preemption_events) > 0
    # Live code: page preemption NOT IMPLEMENTED
    preemption_label = "YES" if preemption_observed else "NOT IMPLEMENTED"

    recovery_phases = [p["phase"] for p in phases if "recovery" in p["phase"]["name"]]
    recovery = recovery_phases[-1] if recovery_phases else {}

    mem_total = (start_snap.host_memory or {}).get("total")
    mem_avail = (start_snap.host_memory or {}).get("available")
    spark_budget = (start_snap.ledger or {}).get("spark_managed_capacity_bytes")

    report = {
        "nominal_physical_capacity_gb": PHYSICAL_CEILING_GB,
        "actual_memtotal_bytes": mem_total,
        "actual_memtotal_gib": bytes_to_gib(mem_total),
        "actual_usable_bytes": mem_avail,
        "actual_usable_gib": bytes_to_gib(mem_avail),
        "swap": {
            "SwapTotal": (start_snap.host_memory or {}).get("SwapTotal"),
            "SwapFree": (start_snap.host_memory or {}).get("SwapFree"),
        },
        "spark_configured_capacity_bytes": spark_budget,
        "spark_configured_capacity_gb": bytes_to_gb(spark_budget),
        "peak_spark_accounted_usage_bytes": timeline.peak_outstanding,
        "peak_spark_accounted_usage_gb": bytes_to_gb(timeline.peak_outstanding),
        "spark_ledger_delta_bytes": ledger_delta,
        "spark_kv_delta_bytes": kv_delta,
        "peak_kv_reserved_bytes": timeline.peak_kv,
        "peak_kv_reserved_gb": bytes_to_gb(timeline.peak_kv),
        "peak_kv_utilisation": timeline.peak_kv_util,
        "peak_budget_utilisation": timeline.peak_budget_util,
        "min_spark_headroom_bytes": timeline.min_headroom,
        "min_spark_headroom_gb": bytes_to_gb(timeline.min_headroom),
        "peak_host_used_bytes": timeline.peak_host_used,
        "peak_host_used_gib": bytes_to_gib(timeline.peak_host_used),
        "peak_process_rss_bytes": timeline.peak_rss,
        "peak_process_rss_gib": bytes_to_gib(timeline.peak_rss),
        "measurement_host_is_client": MEASUREMENT_HOST_IS_CLIENT,
        "host_pressure_warned": host_warn,
        "enforce_host_physical_stop": ENFORCE_HOST_PHYSICAL_STOP,
        "physical_hbm": (
            "AVAILABLE"
            if (end_snap.ledger or {}).get("used_hbm_bytes") is not None
            or (
                (end_snap.ledger or {}).get("physical_hbm_provenance") not in (None, "UNAVAILABLE")
                and (end_snap.ledger or {}).get("physical_hbm_bytes") is not None
            )
            else "UNAVAILABLE"
        ),
        "physical_hbm_bytes": (end_snap.ledger or {}).get("physical_hbm_bytes")
        or (end_snap.ledger or {}).get("total_hbm_bytes"),
        "hbm_side_by_side": hbm_side,
        "first_queueing": first_queue,
        "first_admission_rejection": first_reject,
        "first_tenant_throttle": first_tenant_throttle,
        "resource_exhausted": resource_exhausted,
        "preemption": preemption_label,
        "accounting_divergence": accounting["divergence"],
        "accounting": accounting,
        "pressure_bands": pressure_table,
        "bands_reached": timeline.bands_reached,
        "cross_tenant_isolation": "PASS" if all_iso_ok else "FAIL",
        "cross_product_isolation": "PASS" if all_iso_ok else "FAIL",
        "corporate_safe_concurrency": corp_safe,
        "education_safe_concurrency": edu_safe,
        "factory_safe_concurrency": fac_safe,
        "max_safe_mixed_profile": max_mix,
        "starvation_notes": starvation_notes,
        "fairness": fairness,
        "recovery": recovery,
        "oom": oom,
        "spark_crash": spark_crash,
        "pinned_resident_disruption": disrupted,
        "ledger_moved": ledger_moved,
        "verdicts": {
            "multi_domain_concurrency": concurrency_verdict,
            "spark_memory_management": mem_mgmt,
            "accounting_integrity": acct_verdict,
            "overall": overall,
        },
        "phases": [p["phase"] for p in phases],
        "config": config,
    }

    # Why configured Spark capacity can exceed marketing 128GB
    budget_total = (start_snap.ledger or {}).get("budget_total_device_bytes")
    discrepancy_note = (
        f"Nominal marketing/physical ceiling={PHYSICAL_CEILING_GB} GB; "
        f"host MemTotal={bytes_to_gib(mem_total)} GiB (provenance={(start_snap.host_memory or {}).get('provenance')}; "
        f"MEASUREMENT_HOST_IS_CLIENT={MEASUREMENT_HOST_IS_CLIENT} — laptop RAM ≠ H200 HBM); "
        f"Spark resources.spark_managed_capacity_bytes={spark_budget} "
        f"({bytes_to_gb(spark_budget)} GB decimal, provenance=CONFIGURED); "
        f"budget.total_device_bytes={budget_total} ({bytes_to_gb(budget_total)} GB decimal). "
        "Live cutover uses TOTAL_DEVICE_BYTES≈144–150.7e9 (H200 measured HBM − CUDA/reserve carve), "
        "not the base.toml 112e9 DGX default. physical HBM used/free come from engine NVML "
        "via SNAPSHOT device_hbm when available (never invented on the control plane). "
        f"KV pool ceiling live=90e9 bytes; genius KV ≈ {KV_BYTES_PER_TOKEN} B/tok + {KV_SEQ_CONST_BYTES} B/seq."
    )

    lines = [
        "# Shinrai 128GB Unified-Memory Stress Acceptance",
        "",
        f"- Run UTC: `{out_dir.name}`",
        f"- Mode: `{MODE}` intensity=`{INTENSITY}`",
        f"- Overall: **{overall}**",
        f"- Multi-domain concurrency: **{concurrency_verdict}**",
        f"- Spark memory management: **{mem_mgmt}**",
        f"- Accounting integrity: **{acct_verdict}**",
        "",
        "## 1. Hardware",
        "",
        "```",
        f"Nominal capacity:     {PHYSICAL_CEILING_GB} GB",
        f"Actual MemTotal:      {bytes_to_gib(mem_total)} GiB ({mem_total} bytes)",
        f"Actual usable:        {bytes_to_gib(mem_avail)} GiB available at start",
        f"Swap:                 {report['swap']}",
        "```",
        "",
        f"Discrepancy note: {discrepancy_note}",
        "",
        "## 2. Spark",
        "",
        "```",
        f"Configured capacity:  {bytes_to_gb(spark_budget)} GB ({spark_budget} bytes)",
        f"Peak accounted usage: {bytes_to_gb(timeline.peak_outstanding)} GB ({timeline.peak_outstanding} bytes outstanding)",
        f"Minimum headroom:     {bytes_to_gb(timeline.min_headroom)} GB",
        f"Peak KV:              {bytes_to_gb(timeline.peak_kv)} GB ({timeline.peak_kv} bytes); "
        f"peak kv_util={timeline.peak_kv_util:.3f} budget_util={timeline.peak_budget_util:.3f}",
        f"Peak weights:         {resource_value((start_snap.resources or {}).get('weights_committed_bytes'))} (start) — see accounting notes",
        f"Host pressure warn:   {host_warn} (client={MEASUREMENT_HOST_IS_CLIENT}, enforce_stop={ENFORCE_HOST_PHYSICAL_STOP})",
        "```",
        "",
        "## 3. Actual observed memory",
        "",
        "```",
        f"Peak host used:           {bytes_to_gib(timeline.peak_host_used)} GiB",
        f"Peak relevant process RSS:{bytes_to_gib(timeline.peak_rss)} GiB",
        f"Physical HBM:             {report['physical_hbm']}",
        "```",
        "",
        "## 4. Pressure boundaries",
        "",
    ]
    for band, row in pressure_table.items():
        lines.append(f"- **{band}** EXPECTED: {row['EXPECTED']}")
        lines.append(f"  - OBSERVED: {row['OBSERVED']}")
        lines.append(f"  - RESULT: {row['RESULT']}")
    lines += [
        "",
        "## 5. Queue",
        "",
        "```",
        f"First queue: {first_queue}",
        f"Queue events recorded: {len(events.queue_events)}",
        "```",
        "",
        "## 6. Admission",
        "",
        "```",
        f"First rejection: {first_reject}",
        f"RESOURCE_EXHAUSTED: {'YES' if resource_exhausted else 'NO'}",
        f"Admission events: {len(events.admission_events)}",
        "```",
        "",
        "## 7. Preemption",
        "",
        "```",
        f"Preemption observed: {preemption_label}",
        f"Victims: {len(events.preemption_events)}",
        "Successful resume: n/a (page preemption not implemented in live Spark)",
        "Failed resume: n/a",
        "```",
        "",
        "## 8. Accounting integrity",
        "",
        "```",
        f"Spark ledger delta/peak: {accounting['spark_ledger_delta_bytes']} / {accounting['peak_outstanding_bytes']} bytes",
        f"Observed host delta:     {accounting['observed_host_delta_bytes']} bytes",
        f"Observed RSS delta:      {accounting['observed_rss_delta_bytes']} bytes",
        f"Divergence:              {accounting['divergence']}",
        "```",
        "",
        "### Ledger vs NVML (side-by-side)",
        "",
        "| metric | bytes |",
        "|---|---:|",
    ]
    hbm = accounting.get("hbm_side_by_side") or {}
    for key in (
        "ledger_memory",
        "actual_nvml_memory",
        "kv_cache_memory",
        "model_weight_memory",
        "unaccounted_memory",
    ):
        lines.append(f"| {key} | {hbm.get(key)} |")
    if hbm.get("variance_ratio") is not None:
        lines.append(
            f"| variance_ratio | {hbm.get('variance_ratio'):.4f} "
            f"(fail={hbm.get('variance_exceeds_5pct')}) |"
        )
    lines.append(f"| physical_hbm_provenance | {hbm.get('physical_hbm_provenance')} |")
    for note in accounting.get("gap_notes") or []:
        lines.append(f"- {note}")
    lines += [
        "",
        "## 9. Domain impact",
        "",
    ]
    for n in starvation_notes or ["(see phase summaries)"]:
        lines.append(f"- {n}")
    lines += [
        "",
        "## 10. Fairness",
        "",
        f"```\n{json.dumps(fairness, indent=2)}\n```",
        "",
        "## 11. Recovery",
        "",
        f"```\n{json.dumps(recovery, indent=2)}\n```",
        "",
        "## 12. Isolation",
        "",
        f"- Cross-tenant: **{report['cross_tenant_isolation']}**",
        f"- Cross-product: **{report['cross_product_isolation']}**",
        "",
        "## 13. Final capacity",
        "",
        "```",
        f"Safe Corporate concurrency: {corp_safe}",
        f"Safe Education concurrency: {edu_safe}",
        f"Safe Factory concurrency:   {fac_safe}",
        f"Safe mixed profile:         {max_mix}",
        f"First contention / queue:   {first_queue}",
        f"First admission rejection:  {first_reject}",
        f"Max measured Spark usage:   {bytes_to_gb(timeline.peak_outstanding)} GB outstanding",
        f"Max measured physical host: {bytes_to_gib(timeline.peak_host_used)} GiB",
        "```",
        "",
        "## Non-claims",
        "",
        "Does not prove enterprise ACL, internet-scale QPS, SLA, or answer correctness.",
        "GPU-OS 75/85/93/97 watermark ladder is architectural; live code uses PRESSURE_RATIO=0.9 readiness only.",
        "Page-level KV preemption is NOT IMPLEMENTED.",
        "",
    ]
    (out_dir / "summary.md").write_text("\n".join(lines), encoding="utf-8")
    (out_dir / "summary.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    (out_dir / "profile-results.json").write_text(
        json.dumps([p["phase"] for p in phases], indent=2), encoding="utf-8"
    )
    return report


def print_banner(out_dir: Path, report: dict[str, Any]) -> None:
    v = report["verdicts"]
    print(
        "\n".join(
            [
                "========================================================",
                "SHINRAI 128GB UNIFIED-MEMORY VALIDATION",
                "========================================================",
                f"Nominal physical capacity:       {report['nominal_physical_capacity_gb']} GB",
                f"Actual MemTotal:                 {report['actual_memtotal_gib']} GiB",
                f"Actual usable memory:            {report['actual_usable_gib']} GiB (start available)",
                "",
                f"Spark configured capacity:       {report['spark_configured_capacity_gb']} GB",
                f"Peak Spark accounted usage:      {report['peak_spark_accounted_usage_gb']} GB",
                f"Minimum Spark headroom:          {report['min_spark_headroom_gb']} GB",
                "",
                f"Peak observed host memory:       {report['peak_host_used_gib']} GiB",
                f"Peak process RSS:                {report['peak_process_rss_gib']} GiB",
                f"Physical HBM:                    {report['physical_hbm']}",
                "",
                f"First queueing:                  {report['first_queueing']}",
                f"First admission rejection:       {report['first_admission_rejection']}",
                f"RESOURCE_EXHAUSTED:              {'YES' if report['resource_exhausted'] else 'NO'}",
                f"Preemption:                      {report['preemption']}",
                "",
                f"Accounting divergence:           {'YES' if report['accounting_divergence'] else 'NO'}",
                f"Cross-tenant isolation:          {report['cross_tenant_isolation']}",
                f"Cross-product isolation:         {report['cross_product_isolation']}",
                "",
                f"Corporate safe capacity:         {report['corporate_safe_concurrency']}",
                f"Education safe capacity:         {report['education_safe_concurrency']}",
                f"Factory safe capacity:           {report['factory_safe_concurrency']}",
                "",
                f"Safe mixed profile:              {report['max_safe_mixed_profile']}",
                "",
                f"Multi-domain concurrency:        {v['multi_domain_concurrency']}",
                f"Spark memory management:         {v['spark_memory_management']}",
                f"Accounting integrity:            {v['accounting_integrity']}",
                "",
                f"OVERALL VERDICT:                 {v['overall']}",
                "",
                "Artifacts:",
                f"{out_dir}",
                "========================================================",
            ]
        )
    )


# ── main ────────────────────────────────────────────────────────────────────

def main() -> int:
    if MODE not in ("prove-plane", "ceiling") and not JWT_SECRET:
        print("ERROR: SUPABASE_JWT_SECRET not set", file=sys.stderr)
        return 2
    if MODE not in ("prove-plane", "ceiling") and not FACTORY_FIXTURES:
        print("ERROR: no Factory sketch fixtures", file=sys.stderr)
        return 2

    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    out_dir = ARTIFACTS_ROOT / ts
    out_dir.mkdir(parents=True, exist_ok=False)
    print(f"[harness] artifacts -> {out_dir}")
    print(
        f"[harness] mode={MODE} intensity={INTENSITY} max_total={MAX_TOTAL} "
        f"spark_pressure_n={SPARK_PRESSURE_CONCURRENCY} hold_no_consume={HOLD_NO_CONSUME}"
    )

    events = EventLog()
    timeline = Timeline(events)
    start_snap = snapshot_spark()
    (out_dir / "spark-baseline.json").write_text(json.dumps(asdict(start_snap), indent=2), encoding="utf-8")
    (out_dir / "system-baseline.json").write_text(
        json.dumps(
            {
                "timestamp": now_iso(),
                "host_memory": start_snap.host_memory,
                "processes": start_snap.processes,
                "nominal_physical_capacity_gb": PHYSICAL_CEILING_GB,
                "unit": "bytes",
            },
            indent=2,
        ),
        encoding="utf-8",
    )

    config = {
        "git_commit": git_commit(),
        "mode": MODE,
        "intensity": INTENSITY,
        "profiles": PROFILES,
        "max_total_concurrency": MAX_TOTAL,
        "spark_pressure_concurrency": SPARK_PRESSURE_CONCURRENCY,
        "resource_sample_interval_s": TIMELINE_S,
        "sustained_pressure_s": SUSTAINED_S,
        "enable_sustained": ENABLE_SUSTAINED,
        "skip_heavy_domain_ramps": SKIP_HEAVY_DOMAIN_RAMPS,
        "hard_physical_stop_available_bytes": HARD_AVAIL_STOP_BYTES,
        "measurement_host_is_client": MEASUREMENT_HOST_IS_CLIENT,
        "enforce_host_physical_stop": ENFORCE_HOST_PHYSICAL_STOP,
        "accounting_divergence_ratio": ACCOUNTING_DIVERGENCE_RATIO,
        "kv_bytes_per_token": KV_BYTES_PER_TOKEN,
        "kv_seq_const_bytes": KV_SEQ_CONST_BYTES,
        "hold_no_consume": HOLD_NO_CONSUME,
        "physical_ceiling_gb": PHYSICAL_CEILING_GB,
        "core_url": CORE,
        "factory_url": FACTORY,
        "spark_url": SPARK,
        "factory_fixtures": [p.name for p in FACTORY_FIXTURES[:5]],
        "pressure_bands": PRESSURE_BANDS,
        # secrets intentionally omitted
    }
    (out_dir / "config.json").write_text(json.dumps(config, indent=2), encoding="utf-8")

    timeline.start()
    phases: list[dict[str, Any]] = []
    stop_escalation = False

    def add_mixed(name: str, c: int, e: int, f: int, intensity: str, spark_n: int = 0) -> None:
        nonlocal stop_escalation
        if stop_escalation:
            print(f"[harness] skip {name} (protective admission already observed)")
            return
        if timeline.oom_risk:
            print(f"[harness] skip {name} (OOM_RISK_STOP)")
            stop_escalation = True
            return
        result = run_mixed_phase(
            name,
            out_dir,
            corp_n=c,
            edu_n=e,
            fac_n=f,
            intensity=intensity,
            timeline=timeline,
            events=events,
            spark_n=spark_n,
        )
        phases.append(result)
        if not result["isolation"]["ok"]:
            print("[harness] isolation FAIL")
        if result["phase"].get("protective_admission_seen") and (
            name.startswith("mixed-") or name.startswith("pressure-")
        ):
            stop_escalation = True
            print("[harness] protective admission observed — stop escalation")

    try:
        # Phase 0 already captured as baselines

        if MODE == "prove-plane":
            # Prove Spark ledger KV moves with real generate (not domain-doc-only).
            r = run_spark_pressure_wave(
                "prove-plane",
                out_dir,
                intensity="HEAVY",
                concurrency=8,
                timeline=timeline,
                events=events,
                hold_s=14.0,
            )
            phases.append(r)
            phases.append(run_recovery("recovery-after-prove", out_dir, timeline))
        elif MODE == "ceiling":
            # Push toward configured Spark budget / 128GB marketing ceiling with real
            # concurrent generate + residency. Does not change Spark policy.
            phases.append(ensure_residents(out_dir, timeline, events))
            if JWT_SECRET and FACTORY_FIXTURES:
                add_mixed("ceiling-mixed-2-2-2", 2, 2, 2, "MEDIUM", spark_n=4)
            # Ramp concurrent bulk generates; planned KV aims at 90GB pool then beyond.
            # PRESSURE ≈0.57 GB/session → 160 ≈ pool; 220+ should force memory_denied if leases hold.
            for n, hold in (
                (32, 25.0),
                (64, 28.0),
                (96, 28.0),
                (128, 28.0),
                (160, 28.0),
                (192, 28.0),
                (max(SPARK_PRESSURE_CONCURRENCY, 220), 28.0),
                (256, 28.0),
            ):
                if stop_escalation:
                    break
                if timeline.oom_risk and ENFORCE_HOST_PHYSICAL_STOP:
                    break
                wave = run_spark_pressure_wave(
                    f"ceiling-wave-n{n}",
                    out_dir,
                    intensity="PRESSURE",
                    concurrency=n,
                    timeline=timeline,
                    events=events,
                    hold_s=hold,
                )
                phases.append(wave)
                kv_gb = bytes_to_gb(timeline.peak_kv) or 0
                util = timeline.peak_kv_util
                print(
                    f"[ceiling] peak_kv_gb={kv_gb} kv_util={util:.3f} "
                    f"bands={ {k:v for k,v in timeline.bands_reached.items() if v!='NOT_REACHED'} }"
                )
                if wave["phase"].get("protective_admission_seen"):
                    stop_escalation = True
                    print("[harness] protective memory/queue admission — stop ceiling escalation")
                    phases.append(run_recovery("recovery-after-admission", out_dir, timeline))
                    break
                if util >= 0.75:
                    phases.append(run_recovery(f"recovery-at-util-{n}", out_dir, timeline))
            phases.append(run_recovery("recovery-after-ceiling", out_dir, timeline))
            # Burst after drain
            phases.append(
                run_spark_pressure_wave(
                    "ceiling-burst-n128",
                    out_dir,
                    intensity="PRESSURE",
                    concurrency=min(128, max(SPARK_PRESSURE_CONCURRENCY, 128)),
                    timeline=timeline,
                    events=events,
                    hold_s=20.0,
                )
            )
            phases.append(run_recovery("recovery-after-ceiling-burst", out_dir, timeline))
        elif MODE == "dry-run":
            add_mixed("baseline-corporate", 1, 0, 0, "LIGHT")
            add_mixed("baseline-education", 0, 1, 0, "LIGHT")
            add_mixed("baseline-factory", 0, 0, 1, "LIGHT")
            r = run_spark_pressure_wave(
                "prove-ledger-light",
                out_dir,
                intensity="LIGHT",
                concurrency=2,
                timeline=timeline,
                events=events,
            )
            phases.append(r)
        else:
            # Phase 1 — domain baselines
            for n in (1, 2):
                add_mixed(f"baseline-corporate-{n}", n, 0, 0, "LIGHT")
                add_mixed(f"baseline-education-{n}", 0, n, 0, "LIGHT")
                add_mixed(f"baseline-factory-{n}", 0, 0, n, "LIGHT")
            if not SKIP_HEAVY_DOMAIN_RAMPS:
                for n in (4, 8):
                    add_mixed(f"baseline-corporate-{n}", n, 0, 0, "LIGHT")
                    add_mixed(f"baseline-education-{n}", 0, n, 0, "LIGHT")
                    add_mixed(f"baseline-factory-{n}", 0, 0, n, "LIGHT")

            # Phase 2 — mixed concurrency
            if MODE in ("concurrency", "full", "pressure"):
                add_mixed("mixed-2-2-2", 2, 2, 2, "LIGHT")
                if not SKIP_HEAVY_DOMAIN_RAMPS:
                    add_mixed("mixed-4-4-4", 4, 4, 4, "LIGHT")
                    add_mixed("mixed-8-4-4", 8, 4, 4, "LIGHT")
                    add_mixed("mixed-4-8-4", 4, 8, 4, "LIGHT")
                    add_mixed("mixed-4-4-8", 4, 4, 8, "LIGHT")

            # Phase 3 — memory-intensity at fixed users
            if MODE in ("pressure", "full"):
                for inten in ("LIGHT", "MEDIUM", "HEAVY", "PRESSURE"):
                    add_mixed(f"pressure-2-2-2-{inten.lower()}", 2, 2, 2, inten, spark_n=2)
                if not SKIP_HEAVY_DOMAIN_RAMPS:
                    add_mixed("pressure-4-4-4-heavy", 4, 4, 4, "HEAVY", spark_n=4)

                # Phase 4 — Spark ledger pressure waves (real /v1/generate)
                # Planning: PRESSURE ≈0.57 GB KV/session @ 32k out; 90 GB pool → ~158 sessions.
                for inten, n, hold in (
                    ("MEDIUM", 16, 12.0),
                    ("HEAVY", 32, 16.0),
                    ("PRESSURE", 48, 20.0),
                    ("PRESSURE", 64, 22.0),
                    ("PRESSURE", min(96, max(SPARK_PRESSURE_CONCURRENCY, 96)), 24.0),
                    ("PRESSURE", max(SPARK_PRESSURE_CONCURRENCY, 128), 26.0),
                ):
                    if timeline.oom_risk and ENFORCE_HOST_PHYSICAL_STOP:
                        break
                    if stop_escalation:
                        break
                    wave = run_spark_pressure_wave(
                        f"spark-wave-{inten.lower()}-n{n}",
                        out_dir,
                        intensity=inten,
                        concurrency=n,
                        timeline=timeline,
                        events=events,
                        hold_s=hold,
                    )
                    phases.append(wave)
                    if wave["phase"].get("protective_admission_seen"):
                        stop_escalation = True
                        print("[harness] Spark protective admission — stop wave escalation")
                        break
                    if any(
                        v == "OBSERVED"
                        for k, v in timeline.bands_reached.items()
                        if k in ("75%", "85%", "93%", "97%")
                    ):
                        print(f"[harness] pressure band observed: {timeline.bands_reached}")
                        phases.append(run_recovery(f"recovery-at-band-{n}", out_dir, timeline))

                # Recovery
                phases.append(run_recovery("recovery-after-pressure", out_dir, timeline))

                # Burst
                phases.append(run_burst("burst-idle-to-high", out_dir, timeline, events))
                phases.append(run_recovery("recovery-after-burst", out_dir, timeline))

                if ENABLE_SUSTAINED and not timeline.oom_risk:
                    print(f"[harness] sustained pressure {SUSTAINED_S}s")
                    t_end = time.perf_counter() + SUSTAINED_S
                    while time.perf_counter() < t_end and not timeline.oom_risk:
                        run_spark_pressure_wave(
                            f"sustained-{int(time.time())}",
                            out_dir,
                            intensity="HEAVY",
                            concurrency=min(32, SPARK_PRESSURE_CONCURRENCY),
                            timeline=timeline,
                            events=events,
                        )
                        time.sleep(2)
                    phases.append(run_recovery("recovery-after-sustained", out_dir, timeline))

    finally:
        timeline.stop()
        end_snap = snapshot_spark()
        (out_dir / "spark-end.json").write_text(json.dumps(asdict(end_snap), indent=2), encoding="utf-8")
        (out_dir / "resource-timeline.json").write_text(json.dumps(timeline.points, indent=2), encoding="utf-8")
        (out_dir / "memory-timeline.json").write_text(
            json.dumps(timeline.memory_points, indent=2), encoding="utf-8"
        )
        (out_dir / "queue-events.json").write_text(json.dumps(events.queue_events, indent=2), encoding="utf-8")
        (out_dir / "admission-events.json").write_text(
            json.dumps(events.admission_events, indent=2), encoding="utf-8"
        )
        (out_dir / "preemption-events.json").write_text(
            json.dumps(events.preemption_events, indent=2), encoding="utf-8"
        )
        (out_dir / "residency-events.json").write_text(
            json.dumps(events.residency_events, indent=2), encoding="utf-8"
        )

        # aggregate isolation
        iso_all = {"ok": all(p.get("isolation", {}).get("ok", True) for p in phases), "phases": []}
        for p in phases:
            iso_all["phases"].append({"name": p["phase"]["name"], "isolation": p.get("isolation")})
        (out_dir / "isolation-results.json").write_text(json.dumps(iso_all, indent=2), encoding="utf-8")

        all_jobs = []
        all_reqs = []
        for p in phases:
            for r in p.get("records") or []:
                d = asdict(r)
                all_reqs.append(d)
                if r.job_id:
                    all_jobs.append(d)
        (out_dir / "jobs.json").write_text(json.dumps(all_jobs, indent=2), encoding="utf-8")
        (out_dir / "requests.json").write_text(json.dumps(all_reqs, indent=2), encoding="utf-8")

    report = write_full_report(out_dir, phases, timeline, events, start_snap, end_snap, config)
    print_banner(out_dir, report)
    overall = report["verdicts"]["overall"]
    return 0 if overall != "FAIL" else 1


if __name__ == "__main__":
    raise SystemExit(main())
