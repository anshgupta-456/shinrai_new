---
title: Phase 3 — coding-agent brief
description: The executable prompt for the Phase 3 design. One milestone at a time, S3-M1 first, with three milestones gated on Open Architectural Decisions that must be ruled on before they may be touched.
date: 2026-07-31
last_updated: 2026-07-31
---

# Phase 3 — coding-agent brief

| Field | Value |
|---|---|
| Design of record | [`spark-runtime-phase3-design.md`](spark-runtime-phase3-design.md) — **read it completely before writing a line** |
| Milestones | S3-M1 … S3-M12. **One at a time.** No milestone begins until the previous one is completely finished |
| Status of the design | **PROPOSED.** If it has not been ratified, ask before starting |
| Inherits | Phase 2 complete — 820 CPU · 7 GPU (H200) · 19/19 conformance · `mypy` 173 files · `ruff` 0 · 10/10 import-linter |
| Blocked milestones | **S3-M2 (cross-check only), S3-M7 (kind choice)** — see [§2](#2-the-gate-before-any-work) |

---

## 1. Read first, in this order

1. [`spark-runtime-phase3-design.md`](spark-runtime-phase3-design.md) — the whole thing, including all five appendices
2. [`spark-runtime-phase2-completion.md`](spark-runtime-phase2-completion.md) — the frozen baseline you build on
3. [`spark-phase3-sequence-conflict-2026-07-31.md`](spark-phase3-sequence-conflict-2026-07-31.md) — why the numbering is `S3-M*`
4. [`spark-documentation-change-proposal-2026-07-31.md`](spark-documentation-change-proposal-2026-07-31.md) — the four documentation conflicts
5. The milestone you are about to build, in §7 of the design — it has all ten fields you need

**Authority order** (never let a lower document override a higher one):
Architecture Revision > Feasibility Review > GPU OS > Runtime Phase Designs > Phase 2 Completion >
Desktop Runtime > Stateless Compute > remaining Spark documents > source code.

---

## 2. The gate before any work

Appendix D of the design records **eight Open Architectural Decisions**. Three of them gate work:

| OAD | Gates | You may not proceed until |
|---|---|---|
| **OAD-3** | S3-M2's **geometry cross-check** (the four manifest fields are unblocked) | A human rules. **Implemented as §8.3 specifies, the check would refuse the shipped, hardware-verified manifest.** This is the one action in Phase 3 that causes a regression |
| **OAD-6** | S3-M7's **kind choice** | A human picks which `ExecuteKind` member goes first. Architecturally identical either way; the design recommends embedding |
| **OAD-2** | Anything touching **paged KV, block tables or preemption** | A human rules. The design contains no such work — if you find yourself writing it, stop |

**If an OAD is unresolved, build the unblocked part and stop at the boundary.** Do not guess. Do not
implement "the obvious reading". Report and wait.

---

## 3. Order of work

Strictly sequential. **S3-M1, S3-M2 (fields only), S3-M5 and S3-M11 have no dependencies and may be
done in any order among themselves** — but still one at a time, finished and gated before the next.

```text
S3-M1  Residency policy              ← start here
S3-M2  Manifest completion            (fields now; cross-check gated on OAD-3)
S3-M5  mTLS identity                  (unblocks a production profile dead since Phase 1)
S3-M11 Zero-Persistence Auditor
S3-M3  Prefill cost + fairness
S3-M4  Bandwidth ledger + concurrency  (needs S3-M2)
S3-M6  Cost models beyond KV           (needs S3-M1, S3-M2)
S3-M7  First non-LLM kind              (needs S3-M6; gated on OAD-6)
S3-M8  Second non-LLM kind             (needs S3-M7 — MUST NOT be merged into it)
S3-M9  Hot-swap under live traffic     (needs S3-M1, S3-M7)
S3-M10 OCI PluginSource                (needs S3-M2)
S3-M12 Metrics + Phase 3 exit gate     (needs everything)
```

**Start with S3-M1.** It is the only milestone three others depend on.

---

## 4. For every milestone, in this order

1. **Restate the design** from §7 in your own words — objective, motivation, design, affected modules. If your restatement differs from the document, the document wins; say so and stop.
2. **Name every module you will change and why.** A module not on that list is not touched.
3. **Implement completely.** No TODO, no placeholder, no partial milestone, no "wire it up later".
4. **Write the tests the milestone's `Tests required` row names.** All of them.
5. **Mutation-prove every fail-closed gate** — remove the control, watch the test fail, restore it. Phase 2 practice, not optional.
6. **Run the gates** in §6.
7. **Explain why the implementation satisfies the design**, clause by clause against `Acceptance criteria`.
8. **Report** per §7.

Then stop. Do not start the next milestone.

---

## 5. Environment facts

| Fact | Value |
|---|---|
| Repository root | `D:\Ansh Gupta\downloads\SHINRAI` |
| Project root | `projects/spark/` |
| H200 checkout | `~/ansh/shinrai/shinrai_new/projects/spark` |
| Python | 3.12, asyncio, FastAPI, pydantic v2, `uv` |
| GPU extra | Lives on the **engine** package: `uv sync --package spark-engine --extra gpu`. A plain `uv sync` uninstalls it |
| GPU tests | `gpurun uv run pytest -m gpu -v`. **Outside a `gpurun` allocation NVML returns `NoPermission` and they fail, not skip** |
| Model | `$HOME/ansh/models/gemma-4-26B-A4B-it/gemma-4-26B-A4B-it-Q4_0.gguf`, sha256 `d208665a…d504a03` |
| `llama-server` | `$HOME/ansh/llama.cpp/build/bin/llama-server` — **not on PATH**; the gates substitute argv[0] |
| KV measurement | `bash scripts/measure_kv_coefficients.sh <gguf>` under `gpurun` |

### 5.1 Traps this project has already paid for

| Trap | Reality |
|---|---|
| **Containers on the H200** | `podman` 4.9.3 hardcodes CDI to `/etc/cdi` and `/var/run/cdi`, both root-owned, and the account is **not in sudoers**. A valid spec at `~/.cdi/nvidia.yaml` still fails. **The container path is blocked on an admin.** Full diagnosis in `engine/Dockerfile` |
| **Compose GPU** | `deploy.resources.reservations.devices` is docker/swarm syntax `podman-compose` does not honour |
| **Script exec bits** | Tracked `644`; a `git pull` resets `chmod +x`. Always invoke `bash script.sh` |
| **Anything CUDA-linked needs `gpurun`** | Even `llama-server -ngl 0` initialises the CUDA backend and stalls outside an allocation |
| **Model metadata** | This llama.cpp build prints **no** metadata block. Every `grep` for `n_head_kv` returns nothing. Use `uvx --from gguf gguf-dump --no-tensors --json --json-array <gguf>` |
| **`nvidia-smi` totals** | Shared cluster — always query **per-process** (`--query-compute-apps`), never the device total |

---

## 6. Definition of done — gates

**Every milestone. No exceptions, no "pre-existing" allowance.**

```bash
uv run --frozen pytest tests/unit tests/architecture tests/contract tests/integration -q
```

```bash
uv run --frozen mypy src engine && uv run --frozen ruff check src engine tests && uv run --frozen ruff format --check src engine tests && uv run --frozen lint-imports
```

| Gate | Required |
|---|---|
| Tests | 820 + yours, **all passing** |
| Types | **Clean on all files**, `src` and `engine` |
| Lint | **0** |
| Format | clean |
| Import-linter | **10 kept, 0 broken** |
| Phase 2 hardware gates | **All 7 still pass**, unchanged |

For any milestone with a hardware clause:

```bash
SPARKGATE_MODEL_GGUF=$HOME/ansh/models/gemma-4-26B-A4B-it/gemma-4-26B-A4B-it-Q4_0.gguf gpurun -g 1 uv run pytest -m gpu -v
```

---

## 7. Reporting rules

For every completed milestone report **exactly** this, and nothing padded:

1. **Summary** — what was built
2. **Architectural impact** — what changed shape, and what did not
3. **New APIs** — every new protocol, field or route
4. **Migration impact** — what an operator must do differently
5. **Tests added** — by name
6. **Tests executed** — **raw output** of the gates, not a claim about them
7. **Acceptance criteria** — each clause, quoted, with how it is satisfied
8. **Remaining Phase 3 work** — what is left, and what it is blocked on

**Raw output, not a summary of it.** A gate reported as passing without its output is a gate not run.
If something failed, say so with the output. If you skipped a step, say that.

---

## 8. Invariants — violating any of these makes the work wrong

**Frozen. Consume, never redesign:**
Runtime ABI · process split · manifest architecture · Model Manager · budget authority · admission ·
generic runners · OpenAI-compatible runner · cancellation · KV accounting · exit gate · GPU
validation · **measured KV coefficients** (`g = 13440`, `C_seq = 125829120`, floor `626052064`) ·
manifest-driven architecture · import boundaries.

**Never:**

| Rule | Source |
|---|---|
| Introduce model-specific logic, or branch on a manifest value that identifies a model | Arch Rev §8.2; `test_no_model_specific_logic.py` |
| **Declare a field, flag or metric with no consumer.** *"If nothing reads it, do not add it yet"* | Phase 2 brief; Arch Rev §15 |
| Bypass admission, the manifest, the budget authority, or the runtime contracts | AP-3, AP-6 |
| **Build a non-LLM runner as an HTTP sidecar** beside the runtime — bge-m3 on `:8220` and the reranker on `:8221` already exist and pointing at them is quicker and wrong | Design §S3-M7 |
| Duplicate an existing abstraction instead of extending it | — |
| Solve a per-model coefficient on paper. **Weigh it** | AP-5, the M5b lesson |
| Bump `ABI_VERSION` — **no Phase 3 milestone requires it** | Design §9.1 |
| Merge S3-M8 into S3-M7 | Design §S3-M8 |
| Modify a document under `docs/architecture/` | Appendix E is a proposal, not a licence |

---

## 9. What to do when the design is wrong

It will be, somewhere. When it is:

- **The design contradicts a higher-authority document** → the higher document wins. Report it, do not implement either.
- **The design contradicts the code** → documentation wins. Report the conflict; do not "fix" the code to match without a ruling.
- **A measurement contradicts the design** → **the measurement wins for implementation facts.** Record it, propose the documentation change, do not silently rewrite either side.
- **The design is silent** → stop and ask. Do not invent architecture.

---

## Related

- [Phase 3 design](spark-runtime-phase3-design.md) — the design of record
- [Phase 2 completion design](spark-runtime-phase2-completion.md) · [Phase 2 baseline](../architecture/spark-phase2-baseline-2026-07-29.md)
- [Sequence conflict report](spark-phase3-sequence-conflict-2026-07-31.md) · [Documentation change proposal](spark-documentation-change-proposal-2026-07-31.md)
- [Phase 2 completion agent brief](spark-phase2-completion-agent-brief.md) — the convention this follows
