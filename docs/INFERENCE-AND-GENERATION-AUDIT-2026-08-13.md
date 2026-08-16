---
title: Inference + generation audit — what is actually serving answers (2026-08-13)
description: Serving config, sampling, prompt assembly and the Corp/Edu generation path. Finds that the measured generation failures were produced by a degraded CPU fallback stack, not by the genius.
date: 2026-08-13
status: audit
---

# Inference + generation audit — 2026-08-13

Third in the series. [`evaluation/RAG-GAP-AUDIT-2026-08-13.md`](evaluation/RAG-GAP-AUDIT-2026-08-13.md)
covered retrieval; [`DOCUMENT-RAG-UPGRADE-PLAN-2026-08-13.md`](DOCUMENT-RAG-UPGRADE-PLAN-2026-08-13.md)
covered ingest. This covers **what actually generates the answer**.

> ⚠️ **Verify before acting.** Everything in §1 is read from `deploy/llm-stack/docker-compose.yml`
> **in this repo**. I could not reach the WS this session. The WS may be running a different
> file or an overriding `.env`. **One command settles it** — see §1.6. If the WS is already on
> the GPU config with the right model, §1 collapses and §2–§3 stand on their own.

---

## 0. Headline

The audit chain so far said: the benchmark is broken (Part A), retrieval has four real defects
(Part B). This adds a third, and if it confirms on the WS it is **larger than both**:

**The `GENERATION_WRONG 64.6 %` figure was almost certainly not measured against the genius.**
The committed serving config runs a ~4B model, 4-bit quantized, **with chain-of-thought
disabled**, entirely on CPU. Then the prompt buries the retrieved sources mid-context and ends
with an instruction that names "tables", "column labels" and "chart titles" — and the observed
failure is the model emitting tables and charts instead of a number.

Neither of those is a model-capability problem. Both are configuration.

---

# 1. The serving layer

## 1.1 The GPU stack is commented out; a CPU fallback is active

`deploy/llm-stack/docker-compose.yml` lines 1–132 are **entirely commented out** — that is the
documented `shristyverse-llm` GPU stack (`-ngl 999`, `-c 131702`, `-np 2`,
`--reasoning-budget -1`, GPU reservations).

The live block starts at line 133:

```yaml
name: shristyverse-llm-cpu
services:
  llm-genius:
    command: >
      -m /models/gemma4-e4b/gemma-4-E4B-it-Q4_K_M.gguf
      -ngl 0                 # ← ZERO GPU layers
      -c 65536               # ← was 131702
      -np 1                  # ← was 2
      -ctk q8_0 -ctv q4_0
      --reasoning-budget 0   # ← was -1 ("unlimited thinking")
```

`embed` and `rerank` are also `-ngl 0`. **The entire model plane is on CPU.**

This is internally consistent with the measured latency: 658 ms mean retrieval on only
**800 chunks** is otherwise inexplicable — it is CPU bge-m3 embed plus a CPU cross-encoder
rerank of 40–50 candidates. And `-np 1` means every eval question queued serially, which is
where `p99 total = 248,874 ms` comes from.

## 1.2 🔴 Chain-of-thought is switched off

```
--reasoning-budget 0
```

The file's own comment block, 100 lines above, says:

> `--reasoning-budget -1` → UNLIMITED thinking (founder: "max thinking").

The running value is `0`. **CoT is disabled.**

The task we are asking it to do is: read 8 excerpts, notice that several are from different
organizations or periods, decide which one matches the question, extract one number, and cite
it. That is multi-step reasoning over conflicting evidence. With no scratchpad, the model must
emit the answer token-by-token with no intermediate deliberation — so when excerpts conflict,
the path of least resistance is to *enumerate them all in a table*.

**That is precisely the failure in the report.** This single flag is the best explanation for
the `GENERATION_WRONG` bucket that I have found anywhere in the codebase.

## 1.3 🔴 E4B is the edge model. It is not the genius, and "4B" is a name collision

```
-m /models/gemma4-e4b/gemma-4-E4B-it-Q4_K_M.gguf
--alias shinrai-genius
```

Verified against the published Gemma 4 lineup (released 2026-04-02; sizes **E2B, E4B, 12B,
26B-A4B, 31B**):

| | **E4B** (loaded) | **26B-A4B** (documented) |
|---|---|---|
| Parameters | **4.5 B effective**, 8 B incl. embeddings | **25.2 B total**, ~3.8 B active (MoE) |
| Target | **Edge devices** | Desktops / workstations |
| Trained context | **128 K** | **256 K** |

**These are not variants of one model — they are opposite ends of the family.**

The trap is the naming. `E4B` = *effective* 4B. `A4B` = *active* 4B. Both read as "4B", and the
compose comment reinforces it: *"The 26B-A4B QAT is a MoE (≈4B active → fast)"*. But **~4B active
is not a 4B model** — the MoE stores 25.2 B parameters of knowledge and routes ~3.8 B of them per
token. It runs at roughly small-model speed with roughly large-model knowledge. That is the entire
point of the architecture, and it is exactly what a swap to E4B throws away while appearing, from
the flag, to be equivalent.

Anyone reading `≈4B active` and reaching for `E4B` makes a completely understandable mistake. It
is also a ~5× reduction in stored knowledge.

**Two corroborating details:**

- `-c 131702` in the commented GPU block **exceeds E4B's 128 K (131,072) trained context** — that
  figure was sized for the 256 K 26B-A4B and is invalid for E4B. (It also looks like a digit
  transposition of `131072`.)
- `.env.example:12` records *"THE LIVE WS CONFIG since 2026-07-02 (**26B genius** @ 256K×2,
  ~145 tok/s)"* with the turboquant image. **So the WS was demonstrably running 26B-A4B.**

Combined with `-ngl 0`, `D:/models` (a Windows path, not `/mnt/d`) and the service name
`shristyverse-llm-cpu`, the most likely story is benign: **this is a Windows dev-box CPU config
that got committed over the WS GPU stack.** That makes it a deploy-hygiene bug, not a doctrine
change — but it also means whatever ran the eval was not the genius.

**Model provenance is unresolved three ways.** `docs/evaluation/corporate-rag-results-2026-07-25.md`
records the eval LLM as `gemma3:12b @ 127.0.0.1:8003`; this compose binds `:8003` to Gemma-4-E4B;
every design document says 26B-A4B. Three sources, three models, one port. Whichever it was, it
was **not** 26B-A4B — so the generation numbers describe an unknown, smaller model.

## 1.3b Where E4B *does* belong

The fix is not to delete E4B. It is a capable small model and your architecture already has the
right slot for it — the **fast lane** (`shinrai-fast` / `llm-qwopus` :8004), which `llm.ts`
defines and which is currently unset under the Spark cutover.

| Lane | Right model | Why |
|---|---|---|
| **Genius** — grounded answers, Edu grading, conflict resolution | **26B-A4B** | Needs stored knowledge + long context + CoT |
| **Fast lane** — conductor plan, email triage, rolling summaries, follow-ups, query rewrite | **E4B** ✅ | Bounded classification/summarisation; latency matters, depth does not |
| **Ingest enrichment** — contextual prefix, identity-card extraction | **E4B** ✅ | Per-chunk, schema-constrained, offline; see upgrade plan §3.4 / §4 |
| **Doc vision** — PixelRAG | Qwen9B :8009 | Unchanged |

E4B on the fast lane is a genuinely good fit and would let you turn on the two ingest-enrichment
lanes in the upgrade plan cheaply. E4B *as the genius* is the problem.

Also worth noting: on the 48 GB RTX 6000 Ada, the 26B-A4B at 256K×2 was measured at ~41.8 GB.
E4B occupies roughly 5–6 GB — so a GPU deployment serving E4B is leaving ~35 GB of vRAM idle.

## 1.4 🟠 KV cache V at 4 bits, on a long-context extraction task

```
-ctk q8_0 -ctv q4_0
```

V-cache at 4-bit is the aggressive end. The workload is "recall an exact number from ~10 K
tokens of near-identical financial text" — the case most sensitive to KV precision loss. On a
4-bit ~4B model this compounds: the K/V degradation and the weight quantization hit the same
capability (precise long-range token recall).

For a system whose product promise is *citation-accurate numbers*, `-ctv q4_0` is the wrong
place to buy memory back. `q8_0` for V, or f16, and take the KV hit elsewhere.

## 1.5 🟠 Your own eval output shows quantization damage

From the report's failure table, an answer to an **English-locale** question:

```
The Phone Companyに関する複数の報告書が確認されました。… 신라이-viz {"kind":"table",…
```

Two artifacts in one line: an unrequested switch to Japanese on an EN-locale turn, and
**`신라이-viz`** — the string `shinrai-viz` rendered in *Korean hangul*. Cross-script token
leakage on a JA/EN task is a well-known signature of a small, heavily-quantized multilingual
model losing token-boundary precision.

This is empirical corroboration from your own data that the serving tier — not the retriever
and not the prompt — is degrading output.

## 1.6 The one command that settles §1

On the WS:

```bash
curl -s 127.0.0.1:8003/v1/models | jq .
docker inspect llm-genius --format '{{json .Config.Cmd}}' | jq -r .
docker exec llm-genius nvidia-smi 2>/dev/null || echo "NO GPU IN CONTAINER"
```

Check three things: the model file actually loaded, whether `--reasoning-budget` is `0` or `-1`,
and whether `-ngl` is `0` or `999`. If all three come back healthy, delete §1 and go to §2.

---

# 2. Sampling — nothing is pinned

## 2.1 `llm.ts` defaults to `temperature: 0.3` for every BE utility call

```ts
temperature: opts.temperature ?? 0.3,
```

`llm.ts` is the lane the docstring describes as *"GENIUS — correctness-critical … grading
self-consistency, anything where a wrong answer has real cost."*

For extraction and grading, the correct temperature is **0**. At 0.3 the sampler can flip a
digit in a figure it read correctly — the answer is wrong for reasons that have nothing to do
with retrieval or reasoning.

## 2.2 No `seed`, no `top_p`, no `top_k` anywhere

No call site pins a seed. So **no eval run is reproducible**, and every measured delta between
two runs contains sampling variance of unknown magnitude. Every A/B in the plan documents —
identity-header on/off, rerank text, answer contract — is currently unmeasurable to better than
that noise floor.

**Fix, before any further eval:**

| Lane | temperature | seed | Why |
|---|--:|---|---|
| Grounded RAG answer | **0** | pinned | Deterministic extraction |
| Edu grading | **0** | pinned | Correctness-critical; also legally defensible |
| Conductor / classification | **0** | pinned | It is a classifier |
| Summaries, drafting | 0.3–0.7 | free | Fluency actually wants sampling |

## 2.3 The agentic turn's sampling is unowned

`agentRuntime.ts` passes `input` + `instructions` to hermes `POST /v1/runs` and sets **no
sampling parameters at all**. So the chat turn — the surface that actually answers the user —
inherits whatever hermes's local-provider default is, which is not pinned in your fork's config
either. The BE has an explicit temperature policy for its utility calls and *no* policy for its
primary generation path. That is backwards.

---

# 3. Prompt assembly — the sources are buried, and the last word is "chart titles"

## 3.1 Where the retrieved sources sit

`agentRuntime.ts:521`:

```ts
instructions: [
    persona.system_message,
    grounding?.contextBlock,     // ← the retrieved sources
    extraInstructions,
].filter(Boolean)
```

`chats.ts:514`:

```ts
extraInstructions: [
    semantic?.block, episodic?.block, handovers?.block,
    workspace?.block, connectorCtx?.block,
    webGate(webEnabled), localeGate(turnLocale),
].filter(Boolean).join("\n\n")
```

with the comment:

> `// webGate + localeGate LAST so they're the most recent instructions the model reads`
> `// (recency strengthens hard policy over earlier context).`

The recency reasoning is sound. But the consequence is that **the evidence the model is supposed
to answer from sits in the middle of the prompt**, sandwiched between the persona and five
further context blocks — squarely in the lost-in-the-middle zone, on a 4B model, with 64 K
context and 4-bit V-cache.

## 3.2 🔴 The final instruction primes exactly the failure mode

`localeGate()` is the last thing the model reads before the user's message. In full:

> "…write your ENTIRE chat reply in THIS UI locale from the very first word through the last —
> headings, **tables**, **column labels**, prose, and **chart titles**… cite facts with inline
> [n] markers matching the numbered sources (same in prose and in **shinrai-viz sources
> arrays**)."

It is a *language* policy, but it names **tables, column labels, chart titles and viz arrays**
four times, in the highest-salience position in the prompt.

And the measured failure is the model emitting `{"kind":"table",…}` and `{"kind":"kpi",…}`
instead of a number.

The prompt is asking for a formatted visual answer and then the eval penalises it for producing
one. There is no instruction anywhere in the chain that says *"if the question asks for one
number, give one number."*

**Fix:** split the concern. Keep a short, hard language directive last. Move every formatting /
viz affordance into the persona (early), and gate it — a grounded factual turn should not be
primed for charts at all.

## 3.3 The banner leaks into answers

The eval harness has a `clean_prediction` step specifically to strip the leaked
`----- UI LOCALE: EN (English) -----` banner. The fix record calls the harness strip "a
measurement guard, not the cure."

A model echoing its own instruction header into the answer is a symptom of instruction/context
confusion — which is the expected behavior of a small quantized model at long context with no
CoT. It is another §1 symptom surfacing at the prompt layer.

## 3.4 No answer contract (carried from the retrieval audit)

The fence has four rules, all citation hygiene. Nothing on answer shape, conflict resolution,
excerpt ranking, or when to decline. Full proposed text in
[`DOCUMENT-RAG-UPGRADE-PLAN`](DOCUMENT-RAG-UPGRADE-PLAN-2026-08-13.md) §7.2.

---

# 4. Corporate vs Education

Per `RAG-SYSTEM-AS-BUILT.md` §12, Corp and Edu are **the same code path** — same ingest, same
GBrain, same `groundInBrain`, same runtime. They differ only by ns, `X-Shinrai-Product`, and UI.

So everything above applies identically to both. But the **consequences differ**, and Edu is
the more exposed of the two:

| | Corporate | Education |
|---|---|---|
| Primary task | Fact lookup + citation | **Grading** + exam authoring |
| Cost of a wrong number | Bad decision, recoverable | A student's mark — **contestable, possibly appealable** |
| Cost of non-determinism | Confusing | **Unacceptable** — same script must grade the same twice |
| Cost of no-CoT | Hedged answers | **Unjustifiable grades** — no reasoning to show |

Three Edu-specific requirements that fall directly out of §1–§3:

1. **`temperature: 0` + pinned seed is not a tuning preference for Edu, it is a requirement.**
   `llm.ts` currently sends `0.3` on the lane its own docstring names *"grading
   self-consistency."* Two identical submissions can receive different marks today.
2. **Grading with `--reasoning-budget 0` produces a mark with no derivation.** If a grade is
   challenged, there is no reasoning trace to show. Whatever happens to Corporate, Edu grading
   needs CoT on and the reasoning persisted (you already stream `reasoning.available` →
   `thinking_delta`, so the plumbing exists).
3. **Rubric grounding is the same RAG path**, so every retrieval defect in the Part B audit —
   filename-as-identity, no sections on PDFs, overlap-padded citations — applies to rubric and
   answer-key retrieval too. A grade cited to the wrong rectangle is the same TRUST bug with a
   much sharper edge.

Nothing here needs an Edu-specific code path. It needs the **existing knobs set differently per
product**, which the product-scoped config already supports.

---

# 5. What actually moves answer correctness — in order

Ordered by expected effect per unit of work. Items 1–3 are configuration, not code.

| # | Change | Effort | Expected effect |
|---|---|--:|---|
| **1** | **Restore the GPU stack; confirm the model; `--reasoning-budget -1`** | XS (config) | **Largest single lever.** Re-measure before touching anything else — several "defects" may evaporate |
| **2** | **`temperature: 0` + pinned seed** on RAG-answer, grading, conductor lanes | XS | Removes digit-flip noise; makes every later A/B measurable at all |
| **3** | **`-ctv q8_0`** (stop 4-bit V-cache on a numeric-recall task) | XS | Long-context figure accuracy |
| **4** | **Restore `26B-A4B` as genius; move `E4B` to the fast lane** (§1.3b) | XS (config) | ~5× stored knowledge back on the answering lane; E4B then usefully powers conductor + ingest enrichment |
| **5** | **Move grounding to the end of instructions**, or add a short task directive after it | S | Sources stop sitting in the lost-in-the-middle zone |
| **6** | **De-prime the locale gate** — strip tables/charts/viz language from the last instruction | XS | Directly targets the observed table-instead-of-number failure |
| **7** | **Answer contract in the fence** (upgrade plan §7.2) | S | `token_f1` 0.027 |
| **8** | **Numeric faithfulness check** — assert the emitted figure exists in the cited chunk | S | Catches "said 1.8x, cited 1.4x" deterministically, no model needed |
| **9** | **Self-consistency for Edu grading** — n=3 at temp 0.3, take the mode | M | Standard technique; only affordable once #1 restores GPU |

**Items 1–3 and 6 are four config edits.** They should be done and re-measured *before* any of
the ingest work in the upgrade plan, because they are cheap and they change what every
subsequent measurement means.

---

# 6. Revised view of the whole chain

Three audits in, the causal picture:

```
Eval says: retrieval 90 % ✅ · generation 31 % ❌ → "the model can't answer"

Actually:
  ├─ ~half the questions have 5 valid answers      → benchmark  (Audit 1, Part A)
  ├─ reranker blind to identity, no sections,
  │  overlap-padded citations, no dedup            → retrieval  (Audit 1, Part B)
  ├─ 4B model, 4-bit, CoT OFF, CPU                 → inference  (§1, this doc)
  ├─ sources mid-prompt, last instruction
  │  primes tables and charts                      → prompt     (§3, this doc)
  └─ no answer contract, no faithfulness check     → contract   (§3.4, §5.8)
```

Every layer contributes. **The cheapest layer to fix is the one nobody looked at**, because the
eval report attributed everything to "generation/formatting" and that phrase was read as *the
model is bad at formatting* rather than *the serving config and the prompt are fighting the
task*.

## Honest uncertainty

- **§1 is repo state, not observed runtime.** If the WS runs the GPU config, most of §1 is void.
  §1.6 is one command.
- **I cannot rank §1 against §3 without measuring.** My prior is that thinking-off (§1.2) is
  the single biggest generation lever, but I have not measured it and neither has anyone else —
  there is no A/B in the repo.
- **§1.5 (hangul leakage) is a strong tell, not a proof.** It could also be a tokenizer or
  template bug independent of quantization.
- **Effect sizes in §5 are ordered by reasoning, not evidence.** After #1 and #2 land you will
  have, for the first time, a reproducible harness — at which point stop trusting this ordering
  and measure it.

---

_Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社. Audited 2026-08-13 against the
working tree; runtime state unverified (see §1.6)._
