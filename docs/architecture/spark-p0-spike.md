---
title: P0 — Spark platform spike
description: >-
  The de-risking spike that must complete before any GPU OS work begins: prove
  arm64 + Blackwell sm_121 serving, measure the five numbers every downstream
  estimate depends on, and resolve the falsifiers that would change the architecture.
date: 2026-07-25
last_updated: 2026-07-25
---

# P0 — Spark platform spike

!!! abstract "Purpose"
    Every estimate in [the GPU OS design](spark-gpu-os.md) rests on assumptions that have **not been
    measured on DGX Spark**. This spike measures them. It is deliberately the first phase because
    two plausible outcomes would change the architecture rather than merely tune it, and
    discovering either after the control plane exists would be expensive.

    **Duration:** 5–8 working days. **Output:** a filled results table and a go/no-go on four
    architectural decisions.

---

## 1. What this spike must resolve

Five questions. Each has a decision attached, and for each I state in advance what outcome would
overturn a design choice — so the spike can falsify the design rather than rubber-stamp it.

| # | Question | If YES | If NO — architecture changes |
|---|---|---|---|
| **Q1** | Does **vLLM** run and serve on arm64 + `sm_121`? | PagedAttention, continuous batching, chunked prefill as designed | **Fall back to llama.cpp**; lose real paged KV; rebuild elastic-pool plans on the slot model. Biggest single blow to the design |
| **Q2** | Is effective **prefill throughput ≥ 50 TFLOPS**? | 200k context is an interactive feature | **Cap supported context at 64k**; lean much harder on retrieval + distillation |
| **Q3** | Does the solved two-term KV model (`n × 21,760 B + 116 MB/seq`) hold? | 55 GB pool ≈ 2.44 M tokens; worst case fits at 17 % | Rescale the memory budget, the concurrency envelope, **and** the bandwidth admission price |
| **Q4** | Does **QAT int4** hold Japanese quality on your corpus? | Quantized residency plan stands | Rebuild the budget around the **12B** as primary — BF16 26B does not fit under any arrangement |
| **Q5** | Does **speculative decoding** engage on this stack? | 2.3–3.4× decode; plan it into the scheduler | Drop it; the 4B stays a degradation target only |

!!! danger "Q1 and Q4 are the two that can force a redesign"
    Q2, Q3 and Q5 tune the design. Q1 changes the serving engine and Q4 changes the primary model.
    Sequence the work so both are answered by day 4, before anyone builds on the outcome.

---

## 2. Scope

**In scope:** platform bring-up, one LLM runner on each candidate engine, one embedding and one
reranking runner, a measurement harness, a Japanese quality comparison against your recorded
baseline, and port triage for the containers already flagged as hard.

**Out of scope, deliberately:** the GPU OS control plane, admission control, the plugin ABI, the
gateway, MCP, and any desktop work. This spike answers *can the platform do the thing*, not *is the
thing well engineered*. Resist scope creep — a spike that turns into an implementation loses its
value as a fast falsifier.

**Prerequisites**

- DGX Spark provisioned, on the network, with NVMe capacity for the model set
- Ubuntu arm64 with a driver supporting GB10 / `sm_121`; container runtime with GPU passthrough
- Models staged to local NVMe: Gemma 4 26B-A4B QAT, 12B, 4B, bge-m3, bge-reranker-v2-m3
- A frozen slice of your evaluation corpus, including the Japanese probes used in the recorded
  head-to-head, so Q4 compares against a real baseline rather than an impression

---

## 3. Workstreams

### 3.1 Day 1 — Platform bring-up

Establish that the box computes correctly before drawing conclusions about how fast it computes.

- Verify driver, CUDA version, and that `sm_121` is the reported compute capability.
- Confirm unified-memory behaviour: allocate a large buffer, confirm coherent CPU/GPU access, and
  record what the driver reports as available versus the 128 GB nominal. **The delta between
  nominal and allocatable is the first real input to the memory budget** and is frequently
  surprising.
- Run a bandwidth microbenchmark and record achieved GB/s against the 273 GB/s specification. Every
  decode estimate scales linearly with this number.
- **Disable swap entirely** and confirm. tmpfs spilling to swap is a privacy violation
  ([risk 12](spark-gpu-os.md#15-risks-bottlenecks-and-failure-modes)), and it is easier to prevent
  now than to detect later.

Record: achieved bandwidth, allocatable memory, driver and CUDA versions, swap state.

### 3.2 Days 2–3 — Q1: vLLM on sm_121 (critical path)

The highest-risk item, so it goes first and gets the most time.

- Resolve a current vLLM container for arm64 + Blackwell from NGC rather than building from source
  on the first attempt; NVIDIA ships DGX Spark images and starting there isolates "does it work"
  from "can I build it".
- Load the 26B-A4B QAT and serve one completion. If the quantization kernels do not support
  `sm_121`, that is a **Q1 partial failure** — record precisely which kernel path fails, because
  the fallback (BF16 12B on vLLM versus int4 26B on llama.cpp) is a genuine fork in the design.
- Exercise, in order of importance: streaming, **tool calling**, chunked prefill, prefix caching.

!!! warning "Test tool calling explicitly and early"
    Your codebase already carries a defect where an OpenAI-compatible gateway hangs on
    `tool_calls`, which caused product code to bypass it. A serving engine that cannot do
    tool-calling turns cannot run SHINRAI's agent loop regardless of how fast it generates. Make
    this a named test, not an assumption.

If vLLM fails, timebox debugging to one day and move to the llama.cpp baseline; a clean "no" on
day 3 is far more valuable than an ambiguous "maybe" on day 8.

### 3.3 Day 3 — llama.cpp baseline (fallback and control)

Build regardless of the Q1 outcome. It is your current production engine, so it provides the
control measurement, and it becomes the fallback plan if Q1 fails.

- Rebuild the CUDA image for arm64 + `sm_121`.
- Serve the same model with your existing flags, **including `-ctk q8_0 -ctv q4_0` and without
  `--swa-full`**.
- **Measure throughput on the second and later calls.** The first request after a rebuild may pay
  one-time PTX JIT compilation; benchmarking the first call produces a number that is wrong and
  pessimistic. Discard call one explicitly in the harness.

### 3.4 Day 4 — Q2 and Q3: the measurement harness

This is where the numbers that drive the whole design get replaced with measurements.

**Q2 — effective prefill throughput.** Run prefill-only at 8k, 32k, 100k and 200k. For each,
compute FLOPs with the formula below, divide by measured wall time, and record effective TFLOPS.

```text
prefill_flops(n) =
      0.5 · 4 · n²      · n_heads · head_dim · n_global_layers     # global attention, causal
    + 0.5 · 4 · n · w   · n_heads · head_dim · n_local_layers      # sliding-window attention
    + 2   · active_params · n                                       # FFN / MoE
```

!!! important "Read the real head configuration first"
    The projections use `n_layers=62`, `n_heads=32`, `head_dim=128`, `n_kv_heads=8`,
    `n_global_layers=10`, `window=1024`. The KV-head count is **not** a proxy guess — it was solved
    against the live 2026-06-07 measurement in `docs/DESIGN-V2-SYNTHESIS.md` §2.1 and reproduces it
    to 0.6 %. The others are still Gemma-3-27B-family proxies. **Read the actual values from the
    model's `config.json` before computing anything.** If the global/local layer ratio differs, both
    the prefill cost and the KV figures move materially, and every downstream estimate moves too.

**Q3 — the KV cost model.** The cache is **not** linear in context. Under iSWA it is
`kv_bytes(n) = n × g + C`, where `g` covers the global layers and `C` is a fixed per-sequence cost
for the sliding-window layers. A single measurement cannot separate the two terms, so **measure at
two context lengths and solve**:

```text
Allocate 8k  with 1 sequence  -> KV_8k   = 8_192  × g + C
Allocate 128k with 1 sequence -> KV_128k = 131_072 × g + C

g = (KV_128k - KV_8k) / (131_072 - 8_192)
C =  KV_8k - 8_192 × g
```

vLLM logs KV block count and block size at startup; llama.cpp reports the KV ledger in its boot
log. Solve, then compare against the projected `g = 21,760 B/token` and `C = 116 MB/sequence`.
Repeat for `-ctv q4_0`, where `g` should fall to ~16,640 B.

!!! warning "Why `C` matters more than it looks"
    `C` is charged **per sequence, not per token**. A hundred idle 500-token sessions are not
    cheap — they cost ~11.6 GB in window allocations alone. If the measured `C` is larger than
    projected, the concurrency limit is set by sequence *count*, not by token budget, and the
    eviction policy has to change accordingly.

Then confirm the iSWA economics directly, because this is the single most valuable flag in the
stack: measure decode step time and KV footprint at 200k **with** iSWA and **with `--swa-full`**.
The projection is stark — `--swa-full` promotes all 62 layers to global, so per-token cost rises
from 21,760 B to ~134,912 B:

| 200k sequence | iSWA | `--swa-full` |
|---|---:|---:|
| KV footprint | 4.47 GB | **27.0 GB** |
| KV read per decode step | 16.4 ms | **98.8 ms** |

Confirming a gap of this size converts a doctrine note into a measured invariant the Model Manager
can enforce by refusing to load a manifest that sets the flag.

**Concurrency sanity.** Run 8 simultaneous sessions mixing context lengths and record p50/p95 TTFT
and inter-token latency. This is a first look at whether the
[worst-case table](spark-gpu-os.md#81-eight-users-one-gpu-the-worst-case-traced) is achievable.

### 3.5 Day 5 — Q4: Japanese quality gate

The one workstream that is not about performance, and the one most likely to be skipped under time
pressure. Do not skip it: it decides which model is primary.

- Run the Japanese probes from your recorded head-to-head — keigo business drafting, grounded
  contract Q&A, JA summarization — against the QAT int4 26B on Spark.
- Compare against the recorded results, not against intuition.
- Run the corporate RAG slice and compare to the recorded **Recall@5 90.3 %**, **citation accuracy
  91.5 %**, **answer accuracy 31.3 %** baseline.

The gate is a **regression check, not an improvement check**. If QAT on Spark matches your existing
recorded quality, Q4 passes and the memory budget stands. If it degrades materially, the budget must
be rebuilt around the 12B, because BF16 26B does not fit
([§1](spark-gpu-os.md#1-verdict-the-math-that-constrains-everything)).

### 3.6 Day 6 — Q5 and port triage

**Q5 — speculative decoding.** Configure the 4B as drafter for the 26B and measure accepted-token
rate and end-to-end speedup. Measure separately for structured output and free-form Japanese prose;
acceptance differs substantially between them, and quoting a single averaged multiplier would be
misleading. Your notes record that llama.cpp refused to engage spec decode for these GGUFs, so a
negative result here is expected on that engine and only meaningful on vLLM.

**Port triage.** Attempt an arm64 build of each flagged container and record outcome, not effort:

| Container | Expected | Decision if it fails |
|---|---|---|
| Unlimited-OCR (PyTorch) | Medium | Keep OCR on the desktop initially |
| ASR (CTranslate2) | Medium | Stays CPU-side as today |
| Ingest (LiteParse, pypdfium2) | Easy | — |
| ODL tables (JVM) | Easy | — |
| **PaddleOCR / paddlepaddle** | **Hard** | **Retire from Spark** — desktop CPU or replace with Unlimited-OCR |
| CadQuery / OCCT | Medium | Keep local; it is CPU-bound anyway |
| **TRELLIS.2 mesh** | **Hard** | **Defer** — eval-only feature, not worth blocking on |

Two of these are expected to fail and both already have planned answers, so a failure is a
confirmation rather than a problem. The purpose is to convert an assumption into a fact before the
migration plan depends on it.

### 3.7 Days 7–8 — Write-up and decisions

Fill the results table, answer Q1–Q5, and record which architectural decisions changed. Buffer days
exist because the platform work will overrun; if it does not, finish early rather than expanding
scope.

---

## 4. Results template

Fill this in and attach it to the spike report. Blank cells at the end of the spike mean the spike
is not done.

| Measurement | Projected | Measured | Verdict |
|---|---:|---:|---|
| Achieved memory bandwidth | 273 GB/s | | |
| Allocatable memory (of 128 GB) | ~106 GB usable | | |
| vLLM serves on `sm_121` | assumed yes | | **Q1** |
| vLLM tool calling works | assumed yes | | **Q1** |
| Effective prefill throughput | 50–100 TFLOPS | | **Q2** |
| 200k cold prefill wall time | 50–100 s | | **Q2** |
| KV linear term `g` (26B, q8/q8) | 21,760 B/token | | **Q3** |
| KV constant term `C` | 116 MB/sequence | | **Q3** |
| KV linear term `g` with `-ctv q4_0` | 16,640 B/token | | **Q3** |
| KV read per decode step @200k, iSWA | 16.4 ms (4.47 GB) | | **Q3** |
| KV read per decode step @200k, `--swa-full` | 98.8 ms (27.0 GB) | | confirms the invariant |
| 26B decode, batch 1 | 80–124 steps/s | | depends on real active-expert read |
| 26B decode, batch 32 | ~18–28 steps/s | | MoE expert scatter |
| 8-session p95 TTFT | see worst-case table | | |
| **Latency decomposition** — see [§22](spark-gpu-os.md#22-latency-engineering) | | | |
| Round-trip time, desktop → Spark | 0.5–2 ms LAN | | |
| Embed, single query, batch-1 lane | ~5 ms | | §22.5 |
| Rerank, 60 passages | ~180 ms | | §22.3/22.4 |
| Scheduler admission latency, interactive | < 2 ms event-driven | | §22.5 |
| Fixed overhead before prefill begins | 29 ms optimized / 253 ms naive | | §22.5 |
| Prefix cache hit ratio, multi-turn session | > 90 % target | | §21.3 |
| JA keigo quality vs recorded | parity | | **Q4** |
| Corporate RAG Recall@5 | 90.3 % | | **Q4** |
| Spec decode acceptance (structured) | 60–80 % | | **Q5** |
| Spec decode acceptance (JA prose) | unknown | | **Q5** |
| Weight load time, cold from NVMe | 4–15 s | | residency tiers |
| Sustained-load throttling | unknown | | thermal headroom |

---

## 5. Decision matrix

| Outcome | Action |
|---|---|
| Q1 ✅ Q2 ✅ Q3 ✅ Q4 ✅ | Proceed to P1 as designed |
| **Q1 ❌** | Redesign the data plane on llama.cpp; re-scope elastic KV; expect a weaker batching story. Escalate — this is an architecture-level change |
| **Q2 ❌** (< 50 TFLOPS) | Cap context at 64k; promote retrieval and context distillation from enhancement to requirement |
| **Q3 ❌** (`g` materially larger) | Rescale the memory budget, the concurrency envelope and the bandwidth price; possibly reduce max context |
| **Q3 ❌** (`C` materially larger) | Cap concurrency on **sequence count**, not tokens; evict idle sessions aggressively regardless of size |
| **Q4 ❌** | Rebuild the budget with the 12B as primary. Do **not** attempt BF16 26B |
| **Q5 ❌** | Drop spec decode; the 4B remains a degradation target only. No architectural impact |
| Thermal throttling observed | Reduce the sustained-concurrency promise; validate cooling before committing capacity to a customer |

---

## 6. Exit gate

The spike is complete when: every row of the results table is filled; Q1–Q5 each have a
yes/no answer with evidence; the port triage table has an outcome per container; the
[GPU OS design](spark-gpu-os.md) has been updated wherever a measurement contradicts a projection;
and any decision-matrix action has been either applied or explicitly deferred with a named owner.

!!! success "The spike succeeds even when the answers are no"
    A spike that returns "vLLM does not work on this platform" in four days has done its job — it
    has saved weeks of building a control plane on a foundation that would not hold. Optimise this
    phase for **speed of falsification**, not for making the design look correct.

---

## Related

- [SHINRAI GPU OS — Spark serving architecture](spark-gpu-os.md) — the design this spike de-risks
- [Architecture review — 2026-07-25](spark-architecture-review-2026-07-25.md) — this spike is
  workstream W2 of its remediation plan
- [Spark stateless compute](spark-stateless-compute.md) — component classification and the arm64
  port list this triage extends
- [Corporate RAG results](../evaluation/corporate-rag-results-2026-07-25.md) — the quality baseline
  Q4 measures against
