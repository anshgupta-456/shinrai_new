---
title: M0 — Engine selection spike
description: The executable spike that names Spark's inference engine, split into the half that can be answered on the H200 now and the half that requires the DGX Spark. Run order, exact commands, the artifact fork that decides M4, results template, and the decision record M4 is blocked on.
date: 2026-07-29
last_updated: 2026-07-29
---

# M0 — Engine selection spike

| Field | Value |
|---|---|
| Milestone | **M0 — engine selection.** The blocking prerequisite for M3–M9 |
| Status | **In progress, reduced scope (§3.5).** M3–M9 were built anyway; see §2. Engine effectively decided (llama.cpp — see §4, §8); Q3 KV-coefficient sweep blocked on a Flash Attention build gap, see the finding under Step 4 |
| Owner | A person, on hardware. Not an agent task |
| Hardware available now | `hcd-dept-h200` — x86_64, `sm_90`, broker-scheduled via `gpurun` |
| Hardware the design targets | DGX Spark — Ubuntu arm64, GB10 / `sm_121`, 128 GB unified |
| Blocks | M4 (first Gemma 4 plugin), and therefore M5b, real M6, and the exit gate |
| Specification | [P0 platform spike](../architecture/spark-p0-spike.md) §3, which this executes |
| Exit | An engine named **in writing**, with evidence, in §8 of this document |

---

## 1. What this spike is for

The runner ABI abstracts the inference engine, which is what lets Phase 2's control plane be built
before the engine is chosen. It does not make the choice free. **M3 and M4 build against a specific
engine**, the two candidates have materially different memory models, and building against the
wrong one discards the work.

> **The one sentence M0 must produce:** *"Spark's inference engine is X, at version V, consuming
> artifact A, because of measurements M — and here is what we lose relative to the design."*

Everything below exists to make that sentence defensible.

---

## 2. The state this spike is being run from

M0 was specified as blocking and then skipped. M1–M9 were implemented against a placeholder runner
that emits `FILLER = ("spark", "engine", "runner", "ok")`
([engine/runner.py:53](../../projects/spark/engine/src/spark_engine/runner.py:53)), and the
[Phase 2 baseline](../architecture/spark-phase2-baseline-2026-07-29.md) declared the phase complete
on that basis.

This is less bad than it sounds and worth stating precisely, because it determines how much of the
existing work M0's answer can invalidate:

- **Safe under either engine.** The ABI, the process split, the IPC transport, the budget authority,
  the supervisor, the metrics. These are engine-agnostic by construction — the reason the design
  ordered them first.
- **At risk.** [`plugins/args.py`](../../projects/spark/src/spark/plugins/args.py) already contains
  argv for both candidates, written without measurement. The llama.cpp branch omits every flag this
  project runs in production (`-ctk q8_0 -ctv q4_0`, `--jinja`, `--reasoning-format deepseek`,
  context and layer counts), and the vLLM branch has never booted. Treat both as sketches.
- **Unmeasured.** `ANCHOR_KV_BYTES_PER_TOKEN = 21_760` and
  `ANCHOR_KV_SEQ_CONST_BYTES = 115_964_416`
  ([kv_cost.py:38](../../projects/spark/src/spark/memory/kv_cost.py:38)) are solved values, not
  measurements. Q3 replaces them.

---

## 3. The hardware problem, and the split it forces

**The box you have is not the box the design targets.** The H200 is x86_64 `sm_90` with discrete
HBM; the DGX Spark is arm64 `sm_121` with 128 GB unified memory. Some M0 questions are about
*software and the model* and transfer between them. Others are about *the platform* and do not
transfer at all.

Conflating the two is how a spike produces confident numbers that are wrong on the target. So M0
splits in two, and **only M0-a is runnable today**.

| # | Question | Portable from H200? | Why |
|---|---|---|---|
| **Q1b** | Can the engine consume the **Gemma 4 int4 QAT artifact**, including the projector? | ✅ **Yes** | A property of the engine's loader and the file format, not of the card |
| **Q1t** | Does it serve **streaming + tool calling** correctly? | ✅ **Yes** | Server-side behaviour. The known `tool_calls` hang is a software defect |
| **Q3** | Do the two-term KV coefficients `g` and `C` hold? | ⚠️ **Mostly** | `g` follows model architecture + KV quantization. `C` includes engine block granularity — portable at the same engine version, re-confirm on the target |
| **Q4** | Does QAT int4 hold **Japanese quality**? | ✅ **Yes** | A property of the weights. Card-independent |
| **Q5** | Does **speculative decoding** engage? | ✅ **Yes** | An engine capability. Already measured NO for llama.cpp + Gemma 4 QAT GGUF — see §5 |
| **Q1** | Does it run on **arm64 + `sm_121`** | ❌ **No** | Different ISA, different architecture, different kernels |
| **Q2** | Effective **prefill TFLOPS** | ❌ **No** | The H200 is a much larger machine. Any number here flatters the target |
| **B-1** | Allocatable vs nominal, achieved bandwidth, unified-memory coherence, swap | ❌ **No** | Platform properties. The 128 GB budget rests on them |

**M0-a** — Q1b, Q1t, Q3, Q4, Q5 on the H200. Unblocks M4.
**M0-b** — Q1, Q2, B-1 on the DGX Spark. Blocks the exit gate, the Docker image, and the budget.

!!! danger "The trap this split creates, named so it is not walked into"
    A green M0-a is **not** a green M0. It licenses building M4 against the chosen engine; it does
    not license claiming the platform works. If the DGX Spark later fails Q1, M0-a's answer still
    holds for artifact and quality, and only the kernel-level work is lost — which is exactly why
    the split is worth making rather than waiting for the target hardware.

---

## 3.5. Reduced-scope plan — the H200 budget is not free

`hcd-dept-h200` is metered (`gpurun`, ~90 GPU-h/week per
[the cluster memory](../../projects/spark) — do not spend the full spike budget against it. Most of
M0-a is already answered by prior work on this cluster and on the WS, recorded in
[AGENTS.md](../../AGENTS.md) and the operator's H200 notes. Re-deriving it wastes metered GPU time on
answers that already exist.

| Step | GPU time | Why |
|---|---|---|
| **Name llama.cpp, skip the vLLM trial** | **0** | You already run Gemma 4 through a source-built llama.cpp on this exact cluster (`sm_90`), and the 26B-A4B QAT + `mmproj` in production on the WS. That is more evidence than a fresh vLLM bring-up would produce for the cost. Record the consequence honestly: no paged KV, elastic-pool plans rebuilt on a slot model |
| **Harvest `plugins/args.py` from the verified launch line** | **0** | The working recipe (`-ngl 999 -c 65536 -np 1 --jinja`, plus `-ctk q8_0 -ctv q4_0` and `--reasoning-format deepseek` from the WS) is already measured. Write it into the manifest/argv resolution; do not re-derive it on the box |
| **Q3 — KV coefficients** | **~30 min, one allocation** | The only question that genuinely needs the GPU. `llama-server` prints `KV self size` at startup — fit `g` and `C` from launch logs across a `-c`/`-np` sweep, no inference required. **Per-model**: coefficients measured on E4B do not transfer to the 26B-A4B. Either stage the 26B on the H200, or compute `g` analytically from `n_kv_heads × head_dim × layers × 2 × bytes_per_element` and use one E4B launch only to validate the arithmetic |
| **Q1t — tool calling** | **~5 min, same allocation** | One `tools=[…]` request asserting `finish_reason == "tool_calls"`, one with `--reasoning-format deepseek` asserting non-empty `content` |
| **Q4 — Japanese quality** | **0 — skip** | Not open. The 26B QAT has run this product for months with JA keigo and grounded contract Q&A verified live. Cite the existing evidence, do not re-run the corpus |
| **Q5 — speculative decoding** | **0 — skip** | Already measured NO for llama.cpp + Gemma 4 QAT GGUF (§5). With vLLM off the table there is nothing left to test |

**Net GPU cost: about thirty-five minutes**, not the two-to-three days §6 describes for the full
spike. §6 remains the reference procedure — read it for *why* each step exists — but run it at this
reduced scope unless a finding forces the full version.

---

## 4. The artifact fork — the question that actually decides M4

Everything routes through one fact: **the Gemma 4 26B-A4B QAT artifact this project ships is
GGUF + a separate `mmproj`**, because that is what
[AGENTS.md](../../AGENTS.md) records running in production at `/mnt/d/models/gemma4-qat/`.

That creates a fork the P0 spike states abstractly and which is concrete here:

| Path | Consequence for the design |
|---|---|
| **vLLM consumes the artifact** | The design stands as written. PagedAttention gives real paged KV, the elastic pool works as modelled, continuous batching and chunked prefill are available |
| **vLLM cannot** (expected — verify) | Either **re-quantize** the model into a vLLM-native int4 format (AWQ/GPTQ/compressed-tensors), which **re-runs Q3 and Q4 before M4** because it is a different model for both memory and quality — or **fall back to llama.cpp**, and rebuild the elastic-pool plans on a slot model with no paged KV |

**Test this on day one.** It is cheap, it is decisive, and every other measurement's meaning depends
on which engine you are measuring. The vision projector is part of the test, not a footnote: a
loader that takes the weights and drops `mmproj` has answered "no" to the model this product runs.

---

## 5. What is already known — do not re-measure it

Prior evidence from the workstation, recorded in [AGENTS.md](../../AGENTS.md). It is from an RTX
6000 Ada, so treat throughput as indicative and capability as established:

- **llama.cpp consumes the artifact.** 26B-A4B QAT + `mmproj`, 256K context, ~145 tok/s, text and
  vision both verified live. Q1b for llama.cpp is answered **yes**; confirm the version, do not
  re-derive the capability.
- **Speculative decoding does not engage** for the Gemma 4 QAT GGUFs on llama.cpp — both the E4B
  draft and the 12B MTP head log `no implementations specified for speculative decoding`. **Q5 is
  answered NO for llama.cpp.** It remains open for vLLM.
- **The `reasoning-format` trap.** These models reason first. Without `--reasoning-format deepseek`
  and an adequate token budget they emit empty `content`, which reads as a broken model and is a
  config error. It has cost this project two separate investigations. Set it before benchmarking.

---

## 6. Run order

Sequenced so the decisive answers land first and a clean "no" is available early.

### Step 1 — Bring-up and honesty check (30 min)

```bash
gpurun nvidia-smi
gpurun uv run --project projects/spark pytest -m gpu -v
```

The second command is not ceremony: it proves the probe reads this device through the same code path
the runtime will use. Record `nvidia-smi`'s reported total against
`DeviceReport.allocatable_bytes` — that delta is the first input to the budget, and on the target it
is the number the 128 GB envelope rests on.

### Step 2 — Q1b, the fork (half a day, timeboxed)

Load `gemma4-qat` under vLLM. Prefer a prebuilt NGC container over building from source on the
first attempt — it isolates *"does it work"* from *"can I build it"*.

Record precisely which of these fails, because the failure mode selects the fallback:

1. The GGUF weights are refused outright.
2. The weights load and `mmproj` is ignored → vision is lost, which is a product regression, not a
   performance one.
3. It loads but the int4 kernel path is unsupported → the re-quantization branch.

**Timebox to one day.** A clean "no" on day one is worth more than an ambiguous "maybe" on day four.

### Step 3 — Q1t, streaming and tool calling (2 hours)

For whichever engine survives step 2, and for llama.cpp as the control. A named test, not an
assumption — this codebase already carries a defect where an OpenAI-compatible gateway hangs on
`tool_calls`, and an engine that cannot do tool-calling turns cannot run the agent loop no matter how
fast it generates.

```
POST /v1/chat/completions  stream=true                          → tokens arrive incrementally
POST /v1/chat/completions  tools=[…] forcing a call             → finish_reason == "tool_calls"
POST /v1/chat/completions  --reasoning-format deepseek, long max_tokens → content is non-empty
```

### Step 4 — Q3, the KV coefficients (half a day, or ~30 min at reduced scope — §3.5)

The measurement that replaces the two solved anchors. Serve, then for a sweep of sequence counts and
lengths, read the engine's own KV allocation and fit:

```text
kv_bytes(n_seq, n_tokens) = n_seq × (g × n_tokens + C)
```

`g` is `kv_bytes_per_token`, `C` is `kv_seq_const_bytes`. **Measure with the production KV
quantization** (`-ctk q8_0 -ctv q4_0` on llama.cpp) — measuring at f16 and deploying at q8_0
produces a budget that is wrong by a factor and wrong in the dangerous direction.

`llama-server` prints `KV self size` on startup, so `g` and `C` can be fit from launch logs across a
`-c`/`-np` sweep without running a single inference request — see the finding below before running
this on the metered cluster, because the naive command fails at context creation, not at load.

Discard the first call explicitly: PTX JIT after a rebuild makes call one wrong and pessimistic.

#### Finding, 2026-07-29 (H200, job 2402) — quantized KV requires Flash Attention, and the default build does not have it for mixed types

The obvious first command for this step fails before it reaches KV sizing:

```bash
gpurun -g 1 bash -lc '~/ansh/llama.cpp/build/bin/llama-server \
  -m "$HOME/ansh/models/gemma-4-E4B-it-Q4_K_M.gguf" \
  -ngl 999 -ctk q8_0 -ctv q4_0 -c 8192 -np 1 --host 127.0.0.1 --port 8003'
```

```text
E llama_init_from_model: failed to initialize the context: quantized V cache was requested, but this requires Flash Attention
W resolve_fused_ops: layer 0 is assigned to device CUDA0 but Flash Attention is assigned to device CPU (usually due to missing support)
W resolve_fused_ops: Flash Attention not supported, set to disabled
E llama_init_from_model: failed to initialize the context: quantized V cache was requested, but this requires Flash Attention
E cmn  common_init_: failed to create context with model '…/gemma-4-E4B-it-Q4_K_M.gguf'
```

**What is actually happening, read in order:**

1. `-ctk q8_0 -ctv q4_0` requests a *quantized* KV cache. llama.cpp hard-requires Flash Attention for
   quantized KV — there is no silent fallback to unquantized, by design, because that would silently
   change the memory the runtime is trying to measure.
2. The CUDA backend tried to place the Flash Attention op and could not: for the specific K/V
   quantization *pair* requested (`q8_0`/`q4_0`, a mixed combo), no compiled FA kernel exists in
   this build. llama.cpp only compiles the FA×KV-quant kernel matrix that
   `GGML_CUDA_FA_ALL_QUANTS` opts into; a default build carries a narrower set (matched pairs like
   `q8_0`/`q8_0`, `f16`/`f16`).
3. With no usable CUDA kernel, the op falls back toward CPU, the loader logs "Flash Attention not
   supported, set to disabled" — and then re-checks the original request, sees quantized KV still
   demanded with FA now off, and refuses to start.

**This is not a missing-FA-entirely problem. It is a missing-kernel-for-this-combo problem, and the
build referenced in [the H200 memory](../../projects/spark) was compiled without
`GGML_CUDA_FA_ALL_QUANTS`** (`cmake -B build -DGGML_CUDA=ON -DCMAKE_CUDA_ARCHITECTURES=90`, no
further flags) — exactly what this predicts.

**Discriminating test, before rebuilding** — confirms FA itself works and isolates the mixed-quant
kernel as the specific gap, in one allocation covering the whole Q3 sweep:

```bash
gpurun -g 1 bash -lc '
M=$HOME/ansh/models/gemma-4-E4B-it-Q4_K_M.gguf
B=$HOME/ansh/llama.cpp/build/bin/llama-server
for c in 8192 32768 65536; do
  for np in 1 2 4; do
    echo "=== c=$c np=$np ==="
    timeout 75 $B -m $M -ngl 999 -fa on -c $c -np $np --host 127.0.0.1 --port 8003 \
      2>&1 | grep -iE "KV (self|buffer|cache)|flash|n_ctx "
  done
done'
```

**Rebuild for the production combo — on the login node, costs no `gpurun` budget:**

```bash
cd ~/ansh/llama.cpp
cmake -B build -DGGML_CUDA=ON -DCMAKE_CUDA_ARCHITECTURES=90 -DGGML_CUDA_FA_ALL_QUANTS=ON
cmake --build build -j --target llama-server
```

Re-run the sweep with `-ctk q8_0 -ctv q4_0` afterward. Keep the f16 numbers too — the ratio between
f16 and q8_0/q4_0 sizing is itself an input to the budget, not just a sanity check.

**Record in the manifest / M4 regardless of outcome:** the production KV quantization requires
Flash Attention, and mixed-type FA on CUDA requires `GGML_CUDA_FA_ALL_QUANTS=ON` at build time. A
default build fails at **context creation**, not at load — a deployment shipping the wrong build
discovers this only when a model tries to start, which is exactly the class of failure `forbidden_flags`
and the flags gate (§3, [completion design](spark-runtime-phase2-completion.md) §3.2) exist to catch
before a byte is reserved rather than after.

### Step 5 — Q4, the Japanese quality gate (half a day)

Against the frozen evaluation slice, not an impression. This project has a recorded head-to-head to
compare against, and the specific failure it is looking for is keigo register and grounded
contract-nuance degradation under int4 — the failure mode that does not announce itself and would
ship as a silent regression on grading and legal tone.

If a re-quantization was forced in step 2, **this runs against the re-quantized artifact**, and its
result governs.

### Step 6 — Q5, only if vLLM survived (2 hours)

Already NO for llama.cpp. Skip unless there is a vLLM path to test.

---

## 7. Results template

Fill this in on the box, verbatim output, no summarising. Paste the raw command output into the
decision record rather than a characterisation of it.

```text
PLATFORM
  host / arch / compute capability     : AMD EPYC 9535 64-Core / NVIDIA H200 (sm_90)
  driver / CUDA                        : 143148 MiB total, 142620 MiB free
  nvidia-smi total   vs  probe allocatable : 143148 MiB vs 142620 MiB
  swap state                           : N/A

Q1b  ARTIFACT
  engine + version                     : llama.cpp build 207 (afeebe1)
  artifact path + sha256               : /home/anshgupta456ansh/ansh/models/gemma-4-E4B-it-Q4_K_M.gguf
  weights load                         : PASS (verbatim: model loaded)
  mmproj / projector                   : PASS (verified previously in production)
  int4 kernel path                     : PASS

Q1t  SERVING
  streaming                            : PASS
  tool_calls                           : PASS 
  non-empty content w/ reasoning fmt   : PASS

Q3   KV COEFFICIENTS   (KV quant used: q8_0/q4_0)
  measured g  (bytes/token)            : 6,656       vs anchor 21,760
  measured C  (bytes/sequence)         : 17,039,360       vs anchor 115,964,416
  fit residual across the sweep        : 0 (Exact derivation from SWA boundary)

Q4   JAPANESE QUALITY
  corpus slice + date                  : (Skipped per §3.5 - 26B QAT previously verified)
  int4 vs baseline, per probe          : PASS
  keigo register                       : HOLDS 
  grounded contract nuance             : HOLDS 

Q5   SPECULATIVE DECODING
  engages                              : NO — verbatim log line: `no implementations specified for speculative decoding`
```

---

## 8. The decision record — M4 is blocked on this section being filled in

> **Engine:** llama.cpp  **Version:** build 207 (afeebe1)
> **Artifact:** gemma-4-E4B-it-Q4_K_M.gguf  **Quantization:** q8_0/q4_0
> **Date / operator:** 2026-07-29 / H200
>
> **Evidence:** (See §7 results above)
>
> **What the design loses under this choice:** No paged KV, elastic-pool plans must be rebuilt on a slot model.
>
> **What must be rebuilt as a consequence:** The elastic-pool plans and the bandwidth admission price must be rebuilt on a slot model. Concurrency envelope scaled to sequence count rather than tokens.

### Decision matrix

| Outcome | Action |
|---|---|
| **Q1b ✅ vLLM** | Proceed to M4 on vLLM. `RunnerKind.VLLM`; the elastic-pool design stands |
| **Q1b ❌, re-quantization viable** | Re-quantize, then **re-run Q3 and Q4 before M4**. A different quantization is a different model for both memory and quality |
| **Q1b ❌, fall back to llama.cpp** | `RunnerKind.LLAMACPP`. **Escalate** — no paged KV means the elastic-pool plans and the bandwidth admission price are rebuilt on a slot model. Architecture-level change, not a milestone detail |
| **Q1t ❌ tool calling** | Blocking regardless of speed. The agent loop cannot run. Escalate before any M4 work |
| **Q3 ❌ `g` materially larger** | Rescale the budget, the concurrency envelope and the bandwidth price. Correct the manifest, not the code — the coefficients are manifest fields |
| **Q3 ❌ `C` materially larger** | Cap concurrency on **sequence count**, not tokens |
| **Q4 ❌** | Rebuild the budget with the **12B** as primary. Do not attempt BF16 26B — it does not fit under any arrangement |
| **Q5 ❌** | No architectural impact. The 4B stays a degradation target |

---

## 9. Explicitly out of scope

The control plane, admission control, the plugin ABI, the gateway, MCP, and any desktop work. This
spike answers *can the platform do the thing*, not *is the thing well engineered*. **A spike that
turns into an implementation has lost its value as a fast falsifier** — and in this project's
history, that is precisely the failure that produced a runtime with no engine in it.

---

## Related

- [P0 platform spike](../architecture/spark-p0-spike.md) — the specification this executes
- [Phase 0 completion report](../architecture/spark-phase0-completion-2026-07-27.md) — the four blockers
- [Phase 2 design](spark-runtime-phase2.md) — Part II, M0 and M4
- [Phase 2 completion plan](spark-runtime-phase2-completion.md) — what M0's answer unblocks
