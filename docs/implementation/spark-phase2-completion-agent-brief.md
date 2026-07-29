---
title: Phase 2 completion — coding-agent brief
description: The executable brief for the milestones Phase 2 has left. Updated workflow for the H200, the gates as they stand today, the thin-GPU-surface discipline, and the reporting rules that keep a placeholder from being reported as a runtime.
date: 2026-07-29
last_updated: 2026-07-29
---

# Phase 2 completion — coding-agent brief

**Workflow: build on the Windows dev machine, verify on the H200, close out on the DGX Spark.**

This supersedes [the Phase 2 brief](spark-phase2-agent-brief.md) for all remaining work. That
document's structure holds; its facts have moved.

---

## What changed since the last brief

| Then | Now |
|---|---|
| No GPU reachable at all | **An H200 is reachable** at `hcd-dept-h200`, x86_64 `sm_90`, via `gpurun` |
| The target was the only GPU in the picture | Two boxes with **different answers**: the H200 answers software and model questions; only the DGX Spark answers platform questions |
| M0 blocking, unstarted | Still unstarted. **M1–M9 were built anyway, against a placeholder runner** |
| 634 tests | 720 tests, 3 gpu-marked |
| `gpu` marker needed adding | Registered, and the tier is green on hardware |

**The failure this brief exists to prevent has already happened once.** A full Phase 2 was
implemented and reported complete while the runner emitted four hardcoded words. Read §5 before
reporting anything.

---

## The constraint that shapes everything, restated

The dev machine has no GPU, and **the box you can reach is not the box the design targets.**

> **Code that can only be verified on the box will be written faster than it can be verified — and
> a placeholder that satisfies every test is indistinguishable from an implementation until someone
> reads the source.**

The architectural discipline is unchanged and it works: every GPU-touching component sits behind a
Protocol that also has a fake, so the logic is testable anywhere and only the leaf that calls the
device is not. **The new surface in M4 should be one file of roughly 200–300 lines.** If it is more,
the boundary was drawn in the wrong place — that is a design review finding, not a testing
inconvenience. Report the number.

---

## Verification matrix

| Milestone | Build | Verify here (Windows, x86, no GPU) | Verify on H200 (x86, `sm_90`) | Verify on DGX Spark (arm64, `sm_121`) |
|---|---|---|---|---|
| **M0-a** engine selection | — | — | **Human, on the box.** Not an agent task | re-confirm |
| **M0-b** platform | — | — | ❌ cannot answer | **Human, required** |
| **M4** real runner + manifest | here | argv · flags gate · lifecycle vs fake source | real load · 19 conformance checks | re-run conformance |
| **M5b** KV coefficients | here | `adopt_kv_capacity` arithmetic | `g` and `C` · ledger vs `nvidia-smi` ±5 % | re-confirm |
| **M6-real** cancellation | here | stream shape · cancel propagation | **KV freed within one decode step** | re-confirm |
| **M7** engine image | here | compose assertions | x86 dev image only | **arm64 image builds and boots only there** |
| **M9-real** exit gate | here | rehearsal, unmarked | rehearsal | **the gate** |

**Read the middle columns.** Everything except the arm64 image now has a meaningful
verification short of the target hardware. That is the point of having the H200.

---

## Order of work

**M0-a comes first and it is not an agent task.** A person runs it on the H200 following
[the M0 spike](spark-m0-engine-selection.md). Until §8 of that document names an engine in writing,
do not write engine-specific code — M4 built against the wrong engine is discarded work, and that
is the entire reason M0 is sequenced first.

While M0-a runs, work that needs no engine:

- Finish the **forbidden-flags gate** (`forbidden_flags` is a manifest field nothing reads).
- Introduce the **`TokenSource` Protocol** and move the existing `FILLER` behind it as
  `FillerTokenSource`, with no behaviour change and no new tests failing.
- Write the **manifest for a second, non-Gemma model** as a fixture, so M4's "zero diff outside
  `/models`" criterion is testable the moment the first real manifest lands.

Then, gated on M0-a: **M4 → M5b → M6-real**. Then, gated on M0-b and target hardware:
**M7 → M9-real**.

---

## Environment facts

| Fact | Value |
|---|---|
| Repository root | `D:\Ansh Gupta\downloads\SHINRAI` |
| Project root | `projects/spark/` |
| Remotes | `origin` (`jaishy0x/SHINRAI`), `backup` (`anshgupta-456/shinrai_new`) |
| H200 checkout | `~/ansh/shinrai/shinrai_new/projects/spark` |
| Python | 3.12, asyncio, FastAPI, pydantic v2 |
| GPU extra | Lives on the **engine** package: `uv sync --package spark-engine --extra gpu`. A plain `uv sync` uninstalls it again |
| GPU tests | `gpurun uv run pytest -m gpu -v`. **Outside a `gpurun` allocation NVML returns `NoPermission` and they fail, not skip** |
| Docker on the H200 | Unavailable / broker-restricted. Container tests skip there by design |

---

## Definition of done — gates

### Gates that run on the dev machine

**Record the baseline before you start.** The previous brief's numbers (634 tests, 75 lint errors,
50 mypy errors) are stale, and a stale baseline is how a new failure gets filed as pre-existing.

```bash
uv run pytest -q
uv run mypy src
uv run mypy
uv run ruff check .
uv run ruff format --check .
uv run lint-imports
```

| Gate | Required after |
|---|---|
| Tests | Baseline + yours, all passing |
| Types (`src`) | **Clean. Non-negotiable** |
| Types (all) | ≤ baseline. Do not fix pre-existing failures in `tests/` |
| Lint | ≤ baseline, and **zero in files you create or touch** |
| Format | ≤ baseline, zero among your files |
| Architecture | **8 kept, 0 broken** |

### Gates that run on hardware

Every GPU test lives in `tests/gpu/` or carries `@pytest.mark.gpu`, and is excluded from the default
run. A GPU test that runs by accident on the dev machine fails for the wrong reason.

```bash
gpurun uv run pytest -m gpu -v
```

---

## Transfer workflow

Git is the transfer mechanism; there are no manual copies. Push here, pull there,
`uv sync --locked`, run the tier, bring the raw output back.

Four mechanical facts that have each already cost a round trip:

1. **`.gitattributes` exists at the repository root** and normalises to LF. Do not add a competing
   one under `projects/spark/`.
2. **`.venv/` is gitignored.** The box builds its own. Never transfer a venv.
3. **`engine/` has no `uv.lock`.** The engine distribution is not pure Python; its lock must resolve
   for `linux-aarch64` and be verified on the target before it is trusted. M7 owns this.
4. **The arm64 engine image cannot be built here or on the H200.** Write the Dockerfile; build it on
   the target. Do not report a local build as done.

---

## §5 — Reporting rules

These are not style preferences. Each one corresponds to a specific claim in the
[Phase 2 baseline](../architecture/spark-phase2-baseline-2026-07-29.md) that did not survive being
checked against the source.

1. **Report the raw output, not a characterisation of it.** Paste the command and what it printed.
   "100 % of tests pass" is not a result; the pytest summary line is.
2. **Never report a milestone complete against a placeholder.** If the runner emits filler, say so
   in the same sentence as the milestone name. The baseline reported streaming, cancellation and an
   exit gate as complete while `FILLER` was the only token source, and every claim was technically
   true of the machinery and false of the runtime.
3. **Do not rename a skipped milestone into a later phase.** M4 belongs to Phase 2. If it is not
   done, Phase 2 is not done.
4. **Do not describe behaviour the code does not have.** The baseline credited the engine with a
   "seamless CPU fallback to 8 GiB". No such fallback exists — `bootstrap.py` requires an explicit
   `SPARK_ENGINE_DEVICE` override, deliberately and at length, because a probe that invents a device
   defeats the boot gate on exactly the machines it protects. Read the file before describing it.
5. **Keep test counts current.** A count that is 67 tests stale suggests the summary was written
   from memory rather than from a run.
6. **State what you could not verify.** "The arm64 image is written but has never been built" is a
   complete and useful report. "M7 complete" is neither.

---

## The invariants that survive this phase unchanged

- **The device probe never invents a device.** No convenience fallback, no "for local testing"
  default. `StaticDeviceProbe` stays awkward and explicit.
- **The control plane cannot import `spark_engine`**, and the engine cannot import the control
  plane beyond `interfaces`, `common`, `memory`, `observability`, `health`.
- **No model family name in either source root.** Gemma 4 is a manifest. If enabling a second model
  requires a source change, the boundary is wrong.
- **No user content in logs.** The prompt crosses the process boundary in one frame and is logged on
  neither side. A real engine server will log requests by default — suppressing that is a
  correctness control, not tidiness.
- **Every stream ends with a terminal chunk carrying a finish reason**, including on cancellation,
  deadline and error.

---

## Related

- [M0 — engine selection spike](spark-m0-engine-selection.md) — run this first
- [Phase 2 completion design](spark-runtime-phase2-completion.md) — the specification this brief executes
- [Phase 2 design](spark-runtime-phase2.md) — Part II, the original milestone definitions
- [Phase 2 brief](spark-phase2-agent-brief.md) — superseded by this document
