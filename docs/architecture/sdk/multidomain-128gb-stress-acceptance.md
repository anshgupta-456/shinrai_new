# Multi-Domain 128GB Unified-Memory Validation — Acceptance Note

> Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社  
> Updated: 2026-08-12  
> Harness: `ops/h200-multidomain-128gb-stress.sh` + `.py`  
> Ceiling-push artifacts: `artifacts/multidomain-128gb/20260812T170211Z/`  
> Prior pressure: `20260811T190350Z/` · concurrency-only: `20260811T180527Z/`

## Verdicts

| Plane | Result |
|-------|--------|
| Multi-domain concurrency | **PASS** |
| Spark memory management | **CONDITIONAL** |
| Accounting integrity | **CONDITIONAL** |
| **OVERALL** | **CONDITIONAL GO** |

## What you asked for vs what was measured

Goal: push concurrent Corporate + Education + Factory + Spark inference toward **128GB**, observe queue/admission when overloaded, as a preview of Spark-server behavior.

### Ceiling-push run (`--ceiling`, hold-no-consume, up to **256** concurrent generates)

| Metric | Measured |
|--------|----------|
| Spark configured budget | **144.0 GB** (ledger) / `budget.total` **150.8 GB** |
| KV pool ceiling | **90.0 GB** |
| Peak Spark accounted usage | **25.092 GB** |
| Peak KV utilisation | **0.279 (27.9%)** |
| Peak concurrent wave | **256** (all ACCEPTED) |
| RESOURCE_EXHAUSTED / memory_denied | **NO** |
| 75/85/93/97% GPU-OS bands | **NOT_REACHED** |
| Preemption | **NOT IMPLEMENTED** |
| Recovery after waves | **drained=true**, probe ACCEPTED |
| Isolation | **PASS** |
| factory-vlm resident | **False** (not promoted on this cutover) |
| Control-plane weights_committed | **0** while genius/embed/rerank READY → **RESOURCE-MANAGEMENT-ENFORCEMENT GAP** |

Wave ladder (peak KV is run-global max):

| Wave | Concurrent | Peak KV seen in run |
|------|------------|---------------------|
| n32 | 32 | 14.8 GB |
| n64–n96 | 64–96 | 14.8 GB |
| n128–n256 | 128–256 | **25.1 GB** |

### Why this did **not** fill 128GB

Honest limits of the **live** stack (not invented):

1. **Genius `max_concurrent_sequences: 4`** — only a few sequences dispatch at once; others wait.
2. **Spark `request_timeout_ms = 30000`** — queued work cannot hold leases forever; long waits cancel.
3. **KV ledger plateau ~25GB** even at 256 concurrent admits — well below the 90GB KV pool and 128GB marketing ceiling.
4. **Weights not reflected on control-plane ledger** (`weights_committed_bytes=0`) while PINNED models are READY — physical HBM on H200 is not visible as NVML from the laptop (`physical_hbm=UNAVAILABLE`).
5. **Laptop MemTotal ≈ 15 GiB** is the measurement host, not H200 HBM — do not equate client RAM with appliance memory.

So: concurrency and recovery work; **128GB fill + protective memory admission were NOT reached** on this cutover. On a future Spark server box, re-run with `--ceiling` **on the same host as Spark** (`MEASUREMENT_HOST_IS_CLIENT=0`) and ensure factory-vlm + weight ledger sync before claiming physical 128GB management.

## How Spark managed load (what we did see)

- High concurrency was **accepted** (no cascade FAIL).
- Some **queue events** recorded (9); no first “queue phase” name in banner because taxonomy stayed SUCCESS.
- After each wave, **headroom recovered** and a light probe was ACCEPTED again.
- No OOM, no Spark crash, no pinned eviction in this run.

That is useful for Spark-server planning: the system prefers **accept + queue/dispatch throttle** over hard shed at the intensities this harness can sustain today.

## How to re-run (including on Spark server later)

```bash
# Ceiling push toward configured budget / concurrent overload behavior
bash ops/h200-multidomain-128gb-stress.sh --ceiling

# On the Spark machine itself (so host Mem* ≈ device host):
MEASUREMENT_HOST_IS_CLIENT=0 ENFORCE_HOST_PHYSICAL_STOP=1 \
  SPARK_PRESSURE_CONCURRENCY=256 \
  bash ops/h200-multidomain-128gb-stress.sh --ceiling
```

## Non-claims

Does not prove enterprise ACL, SLA, answer correctness, page preemption, or that the full 128GB HBM is safely allocatable. Do not treat CONDITIONAL GO as “128GB memory manager validated.”
