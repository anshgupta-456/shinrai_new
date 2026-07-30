---
title: Phase 2 completion — coding-agent brief
description: The executable brief for the milestones Phase 2 has left. Updated workflow for the H200, the gates as they stand today, the thin-GPU-surface discipline, and the reporting rules that keep a placeholder from being reported as a runtime.
date: 2026-07-29
last_updated: 2026-07-30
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
| M0 blocking, unstarted | **M0-a answered: the engine is llama.cpp.** M1–M9 had been built anyway, against a placeholder runner |
| 634 tests | 815 tests, 3 gpu-marked |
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
| **M0-a** engine selection | — | — | ✅ **DONE — llama.cpp.** Q3 still derived | re-confirm |
| **M0-b** platform | — | — | ❌ cannot answer | **Human, required** |
| **M4** real runner + manifest | ✅ **done** | ✅ 19/19 conformance · argv · flags gate · transport parsing | ✅ **COMPLETE — 26B loads and generates** | re-run conformance |
| **M5b** KV coefficients | here | `adopt_kv_capacity` arithmetic | `g` and `C` · ledger vs `nvidia-smi` ±5 % | re-confirm |
| **M6-real** cancellation | here | stream shape · cancel propagation | ✅ **PASSED — KV freed within one decode step** | re-confirm |
| **M7** engine image | ✅ written | compose assertions | ✅ x86 **builds and boots** (2026-07-30); no model loaded in it | **arm64 builds and boots only there** |
| **M9-real** exit gate | here | rehearsal, unmarked | rehearsal | **the gate** |

**Read the middle columns.** Everything except the arm64 image now has a meaningful
verification short of the target hardware. That is the point of having the H200.

---

## Order of work

> **On hardware, follow [the runbook](spark-runtime-phase2-completion.md#10-the-hardware-runbook)**
> — ordered commands, what each proves, and what to do when one fails. The rest of this section
> is what to build; the runbook is what to run.

**M0-a is done: the engine is llama.cpp**
([decision record](spark-m0-engine-selection.md#8-the-decision-record--m4-is-blocked-on-this-section-being-filled-in)).
Engine-specific work is unblocked, and `plugins/args.py` already carries the production argv.

Already done — do not redo these:

- The **forbidden-flags gate** (it read the wrong list; now checks manifest ∪ global, with a
  regression test asserting refusal *before* any byte is reserved).
- The **engine image**, which now builds: multi-arch, `llama-server` compiled with
  `GGML_CUDA_FA_ALL_QUANTS=ON`, CUDA driver stub wired for the link. See completion design §6.

**M4 is done.** Built as a *peer* of the simulator rather than a refactor of it — the ABI is the
seam — and it passes the **same 19 conformance checks**. Do not rebuild any of:

- `OpenAICompatRunner` + `SubprocessTransport`, with the parsing pulled out as pure functions so
  only ~99 lines need a box.
- The two shipped manifests in `models/`, both reaching `READY` through the real `ModelManager`.
- The `LoadProfile` manifest projection (`runner_kind`, `modalities`, KV coefficients) and the
  engine's runner factory that consumes it.

**Everything left is an execution step on hardware, not something to write:**

1. **Load a real model.** Stage the 26B GGUF, point a manifest at it, enable it. This is the first
   time the transport's spawn/readiness/stream path runs for real — expect the readiness check to
   be the interesting one, since llama.cpp answers `/health` with 200 *while still mapping
   weights*.
2. **M5b — the Q3 sweep**, against the model actually being served. The recorded coefficients are
   E4B's and derived; per-model terms do not transfer. Carry the result into the manifest, not the
   code — the coefficients are manifest fields.
3. **M6-real** — the one property a fake cannot show: a cancelled request frees KV within one
   decode step, measured against the engine's own reported usage.
4. **M9-real** — mark the exit gate `gpu` and give it an assertion filler cannot satisfy (§7 of the
   completion design: the output must differ across two different prompts).
5. **M0-b / M7 arm64** — DGX Spark only.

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
| Docker on the H200 | `docker` broker-restricted; **`podman` works for build + rootless run** (that is how the engine image was verified). No GPU inside a container — use `SPARK_ENGINE_DEVICE` to boot the engine without one |

---

## Definition of done — gates

### Gates that run on the dev machine

**As of 2026-07-30 every gate is clean on both Windows and the Linux H200, so there is no baseline
to carve out — any failure you see is yours.** That is a deliberate change of footing: the previous
brief told you to record a baseline and work around it, which is how 80 mypy errors and 134 lint
errors accumulated in `tests/` while every report said "pre-existing". The audit in
[§1.1 of the completion design](spark-runtime-phase2-completion.md) cleared them.

```bash
uv run pytest -q
uv run mypy src
uv run mypy
uv run ruff check .
uv run ruff format --check .
uv run lint-imports
```

| Gate | Current | Required after |
|---|---|---|
| Tests | 815 pass, **7 gpu-marked** | 815 + yours, all passing |
| Types (`src`) | clean, 92 files | **Clean. Non-negotiable** |
| Types (all) | **clean, 174 files** | **Clean.** No "pre-existing" allowance remains |
| Lint | **0** | **0** |
| Format | clean, 187 files | clean |
| Architecture | 10 kept, 0 broken | **10 kept, 0 broken** |

!!! warning "`mypy` clean is platform-dependent, and stays clean only by design"
    `bootstrap/channel.py` calls `asyncio.open_unix_connection` / `start_unix_server`, which do not
    exist on Windows. The `# type: ignore[attr-defined, unused-ignore]` there lists **both** codes
    because the suppression is *required* on Windows and *redundant* on Linux — with only
    `attr-defined`, `warn_unused_ignores` fails the gate on Linux. Do not "tidy up" the seemingly
    pointless `unused-ignore`; it is what makes the gate pass on both.

### Gates that run on hardware

Every GPU test lives in `tests/gpu/` or carries `@pytest.mark.gpu`, and is excluded from the default
run. A GPU test that runs by accident on the dev machine fails for the wrong reason.

```bash
uv sync --package spark-engine --extra gpu        # REQUIRED: `uv sync --locked` removes it
gpurun uv run pytest -m gpu -v                    # device probe + container
SPARKGATE_MODEL_GGUF=<a path that exists> gpurun uv run pytest -m gpu -v   # + real-model gates
```

**The extra is not optional and is easy to lose.** It lives on the engine package, so any plain
`uv sync` uninstalls `nvidia-ml-py`, and the probe then fails with
`ModuleNotFoundError: No module named 'pynvml'` — indistinguishable at a glance from a broken
GPU.

Four of the seven `gpu` tests need weights and **skip without them**. Read the skip reason: it
distinguishes "no variable set" from "that file does not exist", because a gate that skips
silently reads as a gate that passed — and the variable is `SPARKGATE_`-prefixed, not `SPARK_`,
precisely so the suite's hermeticity fixture cannot eat it.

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
