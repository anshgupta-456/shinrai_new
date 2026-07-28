---
title: Phase 2 — coding-agent brief (build on Windows, verify on DGX Spark)
description: The executable brief for Phase 2 under a split workflow. Verification matrix, the thin-GPU-surface discipline, transfer mechanics, gate baselines, tripwires, and the failure modes that waste a session or a trip to the box.
date: 2026-07-27
last_updated: 2026-07-27
---

# Phase 2 — coding-agent brief

**Workflow: build on the Windows dev machine, verify on the DGX Spark.**

---

## The constraint that shapes everything

The development machine has **no GPU**. The DGX Spark has one, and code reaches it by transfer.
That is a normal and workable arrangement, but it has one failure mode that dominates all others:

> **Code that can only be verified on the box will be written faster than it can be verified.**

An agent will happily produce a thousand lines of `CudaBudgetManager` that type-check, read well,
and are wrong in three places nobody discovers until the next transfer. Each round trip is slow, and
debugging accumulated errors on a remote box is far more expensive than preventing them.

**The discipline that fixes this is architectural, and Phase 1 already built it.** Every GPU-touching
component sits behind a Protocol that also has a fake. So the *logic* — every decision rule, every
state transition, every error path — is testable on Windows, and only the leaf that actually calls
the device is not. The Protocols were drawn for process-boundary reasons; they solve this problem
too.

**Concretely: the untestable-here surface should be a few hundred lines, not a few thousand.** If an
agent produces a large body of code that can only run on the box, the abstraction was drawn in the
wrong place — that is a design review finding, not a testing inconvenience.

---

## Verification matrix

| Milestone | Build | Verify here (Windows, x86) | Verify there (Spark, arm64 GPU) |
|---|---|---|---|
| **M0 — engine selection** | — | — | **Human, on the box.** Not an agent task |
| **M1 — ABI completion** | here | ✅ fully | — |
| **M2 — process split** | here | ✅ fully, against a fake engine | — |
| **M5a — the leak fix** | here | ✅ fully | — |
| **M3 — GPU init + authority** | here | logic + contract suite vs fake device | device probe · allocatable · ledger-vs-`nvidia-smi` |
| **M4 — first Gemma 4 plugin** | here | argv resolution · flags gate · reconciliation logic | real load · 19 conformance checks · 5 % rule |
| **M5b — KV reconciliation** | here | `adopt_kv_capacity` arithmetic | `g` and `C` solved on hardware |
| **M6 — streaming + cancellation** | here | stream shape · cancel propagation vs fake | real tokens · KV freed within one decode step |
| **M7 — Docker GPU image** | here | compose assertions | **image builds and boots only there** (arm64 + CUDA) |
| **M8 — failure recovery** | here | every failure mode vs fake engine | SIGKILL a real engine mid-stream |
| **M9 — observability + exit gate** | here | metric shape · cardinality | the exit gate |

**Read the middle column.** Everything except the image build has a meaningful here-verification. That
is the target, and it is achievable because of the fake engine M2 delivers.

---

## M0 still comes first, and it is not an agent task

You have the box, so M0 is now executable — **by a person, on the hardware.** It stays blocking for
one reason:

> **M3 and M4 build against a specific inference engine.** If they are built against vLLM and Q1
> answers "llama.cpp", that work is discarded. If Q1b forces a re-quantization, the KV coefficients
> and the Japanese quality gate both have to re-run.

**Run M0 and Phase A in parallel.** M0 needs the box and a person; Phase A needs neither. Do not
start M3 until M0 names the engine in writing.

The four blocking questions, from the
[Phase 0 report](../architecture/spark-phase0-completion-2026-07-27.md#10-blockers):
**B-1** provision and probe the platform · **B-2** Q1, does the engine serve on arm64 + `sm_121` ·
**B-3** Q1b, can it consume the Gemma 4 int4 artifact including the projector · **B-4** Q4, does
QAT int4 hold Japanese quality. Roughly four days for the blockers, six to eight for all of it.

---

## The prompt

Everything below the line is the brief. Paste it verbatim into an agent with repository access.

---

# BRIEF — SHINRAI Spark Runtime, Phase 2

## 1. Your role and environment

You are implementing Phase 2 of the SHINRAI Spark Runtime: a Python 3.12 control plane and GPU
runtime for an on-prem inference server.

| Fact | Value |
|---|---|
| Repository root | `D:\Ansh Gupta\downloads\SHINRAI` |
| Project root | `projects/spark/` |
| Python | 3.12, `asyncio`, FastAPI, pydantic v2 |
| Virtualenv | `.venv/Scripts/python.exe` (Windows) |
| OS / shell | Windows 11; PowerShell primary, Git Bash available |
| **This machine has no GPU** | The target does. You build here and it is verified there |
| Target | DGX Spark, Ubuntu arm64, GB10 / `sm_121`, 128 GB unified memory |

**You cannot run any GPU code you write.** Design accordingly — see §4.

## 2. Read these first, in this order

Do not write code until you have read 1–3 in full.

| # | Document | Why |
|---|---|---|
| 1 | `docs/implementation/spark-runtime-phase2.md` | **The specification.** Design §1–28 and the Part II milestones |
| 2 | `docs/implementation/spark-runtime-phase1.md` | The foundation. §5 interfaces, §6 dependency graph, §15.2 architecture tests |
| 3 | `docs/architecture/spark-architecture-revision-2026-07-27.md` | The Gemma 4 baseline, the 128 GB budget, the six required fixes |
| 4 | `docs/architecture/implementation-feasibility-review-2026-07-26.md` | B1, B7, B8 — why the process split exists |
| 5 | `docs/architecture/spark-gpu-os.md` §3, §4.4 | Memory layout and the plugin ABI you must not widen |
| 6 | `docs/architecture/spark-phase0-completion-2026-07-27.md` | The measurement plan M3–M9 execute |

**Authority when documents disagree:** architecture revision > feasibility review > GPU OS > rest.

## 3. Order of work

Two phases. **Do not start Phase B until a human tells you M0 has named the engine.**

**Phase A — no GPU needed, start immediately**

- **M1** ABI completion · **M2** process split · **M5a** the leak fix

**Phase B — build here, verify on the box. Blocked on M0**

- **M3** GPU init + `CudaBudgetManager` · **M4** first Gemma 4 plugin · **M5b** KV reconciliation ·
  **M6** streaming + cancellation · **M7** Docker GPU image · **M8** failure recovery ·
  **M9** observability + exit gate

Per-milestone objectives, deliverables, file lists, tests and completion criteria are in Part II of
the Phase 2 design. Follow them. This brief adds the workflow rules that document does not carry.

## 4. The rule that matters most: keep the untestable surface thin

You cannot run GPU code. Therefore:

> **Every GPU-touching component must sit behind a Protocol that also has a fake, so that all of its
> logic is testable on this machine and only the device call is not.**

| Do | Do not |
|---|---|
| Put the device call in a leaf — `DeviceProbe.probe()`, one allocation wrapper — and test everything above it against a fake | Write a `CudaBudgetManager` whose decision rules are tangled with `cudaMalloc` calls |
| Reuse Phase 1's decision rules verbatim. Pool ceilings, reserve, tenant share, lease limits, over-run tolerance, expiry, fences are **already written and already tested** | Re-implement them beside the allocator |
| Run the existing `MemoryBudgetManager` contract suite against `CudaBudgetManager` with a fake device | Write bespoke tests for the CUDA implementation |
| Make the fake engine from M2 good enough that M6 and M8 are fully exercised here | Defer streaming and failure testing to the box |

**Self-check before each transfer:** *how many lines can only be verified on the box?* If the answer
is more than a few hundred, stop and re-draw the boundary. Report the number.

## 5. Definition of done — gates

### 5.1 Gates that run here, on every milestone

Run from `projects/spark/`. **Several have pre-existing failures that are not yours.**

| Gate | Command | Baseline now | Required after |
|---|---|---|---|
| Tests | `.venv/Scripts/python.exe -m pytest -q` | **634 passed** | 634 + yours, all passing |
| Types (source) | `.venv/Scripts/python.exe -m mypy src` | **clean, 86 files** | **Clean. Non-negotiable** |
| Types (all) | `.venv/Scripts/python.exe -m mypy` | **50 errors, 13 files — ALL pre-existing, ALL in `tests/`** | ≤ 50. **Do not fix the pre-existing ones** |
| Lint | `.venv/Scripts/python.exe -m ruff check .` | **75 errors — ALL pre-existing, ALL in `tests/`, none in `src/`** | ≤ 75, and **zero in files you create or touch** |
| Format | `.venv/Scripts/python.exe -m ruff format --check .` | **28 files — all pre-existing** | ≤ 28, zero among your files |
| Architecture | `.venv/Scripts/lint-imports.exe` | **7 kept, 0 broken** | **8 kept, 0 broken** (you add one in M2) |

Check only what you touched:

```bash
.venv/Scripts/python.exe -m ruff check <your files>
.venv/Scripts/python.exe -m ruff format --check <your files>
```

### 5.2 Gates that run there

Marker-gated, so they never run here. **`--strict-markers` is enabled and only `conformance` is
registered — you must add `gpu` to `[tool.pytest.ini_options] markers` in `pyproject.toml` or
`@pytest.mark.gpu` fails immediately.** Add it in M1 with the rest of the scaffolding.

Every GPU test lives in `tests/gpu/`, carries `@pytest.mark.gpu`, and is excluded from the default
run via `addopts`. A GPU test that runs by accident here fails for the wrong reason.

## 6. Transfer workflow

**Git is the transfer mechanism.** Remotes already exist: `origin` (`jaishy0x/SHINRAI`) and `backup`
(`anshgupta-456/shinrai_new`). Do not copy files by hand — a manual copy has no diff, no history,
and no way to confirm both sides match.

Five mechanical facts, each of which has cost someone a trip to a box:

| # | Fact | What to do |
|---|---|---|
| 1 | **There is no `.gitattributes`, and Git is converting LF → CRLF on checkout here** | **Add one in M1.** `* text=auto eol=lf`, and explicitly `*.sh text eol=lf`. A CRLF shell script or entrypoint fails on Linux with an unreadable error |
| 2 | `.venv/` is correctly gitignored | The box builds its own with `uv sync --frozen`. Never transfer a venv |
| 3 | `uv.lock` is committed and carries only two platform markers | Fine for the pure-Python control plane. **The engine distribution is not pure Python** — resolve its lock so it covers `linux-aarch64`, and verify on the box before trusting it |
| 4 | The engine Docker image is **arm64 + CUDA** | It cannot be built here. Write the Dockerfile here; build it there. Do not attempt a local build and do not report one as done |
| 5 | Windows path separators leak into tests | Use `pathlib`, never string concatenation. Existing tests already do this — match them |

**Per-transfer discipline:** commit here → push → pull there → `uv sync --frozen` →
`pytest -m gpu` → record the raw output → bring it back. **Report the box's output verbatim in your
completion notes.** Do not paraphrase it, and do not describe a GPU test as passing on the strength
of the code looking right.

## 7. Tripwires — do not modify these

Each exists to catch a specific mistake, and each will fire during this work. **Firing is the system
working. Editing it to make CI green is the failure.**

| # | Tripwire | Rule |
|---|---|---|
| 1 | `test_package_layout.py` — `APPROVED_LAYERS`, exactly 12 `spark.*` packages | **Unchanged.** This is *why* the engine is a second distribution under `engine/`. If you are editing this constant, your engine code is in the wrong place |
| 2 | The `"Phase 1 has no GPU, model, or inference dependency"` import contract | **Unchanged.** `torch` / `vllm` / `numpy` in any `spark.*` module must keep failing CI, permanently. The engine distribution is outside `spark.*`, which is the point |
| 3 | `test_no_model_specific_logic.py` | **Extended to the engine source root, never relaxed.** No model family name in any `src/` |
| 4 | `MemoryBudgetManager` has no `free_bytes()` | Do not add one, in any implementation. Callers may only ask for memory and be told yes or no. This is the B1 defence and it matters more with a real allocator behind it |
| 5 | The runner ABI is **exactly five methods** | Do not add a sixth. New behaviour goes in the conformance suite |
| 6 | `Component.stop(deadline)` | Unbounded shutdown must remain inexpressible |
| 7 | `ExecuteRequest.prompt` | Never logged, at any level, in either process. It crosses IPC once and is discarded |

## 8. House style — match it, do not improvise

Read `src/spark/memory/budget.py` and `src/spark/models/manifest.py` before writing anything.

- **Docstrings explain *why*, never *what*.** `"""Reserve bytes."""` is worthless on `try_reserve`.
  Explain the decision, the alternative rejected, and the failure it prevents.
- **Name the consequence concretely.** The codebase says *"guessing low is a kill"* and *"a
  half-resident model holding memory it cannot use"*. Be that specific.
- **Fail closed everywhere.** Ambiguity refuses. A default that guesses is a defect.
- **Machine-readable reasons, never free text**, for anything reaching a metric label, an API or a
  log field.
- **`Outcome[T, E]` for expected failure**; exceptions only for caller bugs.
- **Every Protocol needs two real implementations**, at least one non-test.
- **Deterministic tests.** Fake clock wherever time matters. No sleeping, no network.
- **Mutation-prove correctness and security tests.** Break the code, confirm the test fails *for the
  stated reason*, restore. Report that you did it.

## 9. Failure modes that waste a session — or a trip to the box

| # | Do not | Instead |
|---|---|---|
| 1 | Run `git checkout <file>` to undo an experiment | The file holds uncommitted work. **You will destroy it.** Undo with the edit tool, or commit before experimenting |
| 2 | Run `ruff format .` or `ruff check --fix .` repo-wide | 28 files and 75 errors are pre-existing. You will bury your change in a 100-file diff |
| 3 | Try to fix the 50 `mypy` errors in `tests/` | Pre-existing, out of scope. `mypy src` is the gate |
| 4 | Write GPU code with untested logic inside it | §4. Thin leaf, fake above it |
| 5 | Report a GPU test as passing because the code looks right | It passes when the box says so, and you quote the output |
| 6 | Add a defaulted field before a required one in a `@dataclass` | `TypeError` at class definition. Defaults last; note in the docstring that callers use keywords |
| 7 | Assume `unwrap()` works on an `Err` | It raises. Use `outcome.error` after `is_err()` |
| 8 | Add a Protocol method to solve a wiring problem | Inject from `bootstrap`. Only `bootstrap` knows concrete types |
| 9 | Write a leak test that waits for the TTL sweeper | It makes a leak look like a pass. Assert **without** the sweeper firing |
| 10 | Declare a field, flag or metric with no consumer | This exact pattern is what the architecture revision exists to name. If nothing reads it, do not add it yet |
| 11 | Build against an engine M0 has not named | Phase B is blocked. Ask |

## 10. Working method

1. **Read** documents 1–3 and the code you will change.
2. **Confirm the baseline.** Run all six here-gates and record the numbers. If they differ from
   §5.1, stop and report — something changed under you.
3. **One milestone at a time**, in the §3 order. Each ends green on every here-gate before the next
   begins. Do not interleave.
4. **Reproduce before you fix.** For M5a: write the failing property test first, watch it fail, then
   fix. A leak test that never failed proves nothing.
5. **Mutation-prove**, and say so.
6. **Before each transfer**, state how many lines can only be verified on the box (§4).
7. **Report honestly.** If a gate fails, show the output. If you skipped something, say so. Never
   describe unverified work as complete.

## 11. What to produce

### Code

The files listed per milestone in Part II §23 of the Phase 2 design.

### Documents

| Document | Content |
|---|---|
| `docs/implementation/spark-phase2-progress.md` | Per milestone: what was built, **raw** here-gate output, **raw** box output for GPU tests, mutation-proofs and their outcomes, the untestable-here line count, anything deferred and why |
| Update `docs/implementation/spark-runtime-phase2.md` | Mark milestones complete in the Part II roadmap and summary table. Record M5's split into M5a / M5b. **Do not restructure the document** |
| `docs/architecture/spark-phase2-baseline-<date>.md` | **M9 only.** The measured figures that supersede the declared budget |
| Update `mkdocs.yml` | Add new documents to the Implementation nav |

### A completion statement

Per milestone: done or not done, with evidence. Then what remains blocked, and on what.

## 12. The one thing that matters most

Two of the defects you are fixing in M5a are **live in the current codebase**: admission reserves KV
that nothing releases, and the runner's session is released only when the client supplied a session
id. Both are invisible today because `NullRunner` holds no memory. Both become pool-exhausting bugs
the moment a GPU is behind them.

Fix those before anything glamorous.

---

## Notes for the human running this

**Sequencing.** Start M0 on the box and Phase A here on the same day. They do not contend.

**The gate for Phase B** is a written statement that M0 named the engine, plus the results table.
Not a verbal "vLLM seems to work".

**Review these first, because they are where a plausible-looking wrong answer hides:**

| Check | Why |
|---|---|
| Does `RemoteBudgetClient` run the **same** `MemoryBudgetManager` contract suite as `InMemoryBudgetManager`? | If yes, the process boundary is a deployment detail. If it has bespoke tests, it is not |
| Does the leak property test assert **without** the sweeper? | Otherwise it passes against the bug |
| Was `APPROVED_LAYERS` touched? | It must not be. Engine code belongs under `engine/` |
| Is the 8th import contract real? | Can `spark_engine` import `spark.scheduler`? It must not |
| How many lines can only be verified on the box? | More than a few hundred means the abstraction is in the wrong place |
| Does `.gitattributes` exist with `eol=lf`? | Without it, a CRLF entrypoint fails on arm64 with an unreadable error |

**Expected size.** Phase A is roughly 15–25 source files plus tests, M2 being the largest by some
margin. If M2 arrives as a handful of small files, the IPC was stubbed rather than built.

**On the round trip.** Batch GPU verification — do M3 and M4 here, then one transfer, rather than a
trip per milestone. The exception is M3: the device probe and the allocatable measurement are worth
confirming alone, early, because every later number depends on them.
