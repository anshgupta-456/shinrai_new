---
title: Phase 2 — DGX Spark server runbook
description: The exact commands for transferring, building and verifying Phase 2 on the DGX Spark. One-time setup, the per-transfer cycle, per-milestone GPU verification, and the failures you should expect on the first run.
date: 2026-07-27
last_updated: 2026-07-27
---

# Phase 2 — DGX Spark server runbook

Copy-paste commands for the box. Development happens on Windows; this is everything that happens on
the DGX Spark.

**Convention:** `[dev]` runs on the Windows machine, `[box]` runs on the DGX Spark.

---

## 0. One-time server setup

Run once, when the box is first provisioned.

```bash
# --- platform facts. Record ALL of these — they are P0 spike inputs ---
uname -m                                    # expect: aarch64
nvidia-smi                                  # driver + memory. Record the exact version
nvidia-smi --query-gpu=compute_cap,memory.total --format=csv
nvcc --version 2>/dev/null || echo "no nvcc — fine if the engine ships its own CUDA"
free -h                                     # unified memory as the host sees it
swapon --show                               # MUST be empty. See below if not
```

```bash
# --- swap MUST be off. tmpfs spilling to swap is a privacy violation (B9) ---
sudo swapoff -a
sudo sed -i.bak '/\sswap\s/s/^/#/' /etc/fstab      # survive reboot
swapon --show                                       # confirm: no output
```

```bash
# --- coredumps off. A dump of the engine process is the KV pool on disk (B9) ---
ulimit -c 0
echo "* hard core 0" | sudo tee -a /etc/security/limits.conf
```

```bash
# --- toolchain ---
curl -LsSf https://astral.sh/uv/install.sh | sh
source "$HOME/.local/bin/env"
uv --version
```

```bash
# --- clone ---
mkdir -p ~/projects && cd ~/projects
git clone https://github.com/anshgupta-456/shinrai_new.git shinrai
cd shinrai/projects/spark
```

!!! warning "If `swapon --show` prints anything, stop"
    The production profile refuses to boot with swap enabled, by design. Turning it off is not
    optional and is much easier to do now than to diagnose later as a mysterious startup refusal.

---

## 1. The per-transfer cycle

Every time you move work from the dev machine to the box.

```bash
# [dev] — from the repository root
git add -A
git commit -m "phase2: <milestone> — <what>"
git push backup main            # or: git push origin main
```

```bash
# [box]
cd ~/projects/shinrai
git pull --ff-only backup main
cd projects/spark

# rebuild the environment. --locked FAILS if uv.lock drifted from pyproject.toml,
# which is what you want: a silent re-resolve on arm64 hides a portability problem.
uv sync --locked
```

```bash
# [box] — sanity: the non-GPU gates must give the SAME answer as on Windows.
# A difference here is a portability bug, not a GPU problem, and it is worth
# finding before you touch the GPU tier.
uv run pytest -q
uv run mypy src
uv run lint-imports
```

**Expected, matching the dev machine exactly:**

| Command | Expected |
|---|---|
| `uv run pytest -q` | `634 passed` (plus whatever the milestone added) |
| `uv run mypy src` | `Success: no issues found` |
| `uv run lint-imports` | `Contracts: 7 kept, 0 broken` — becomes **8 kept** after M2 |

If any of these differ from the dev machine, **stop and fix the portability problem** before
running GPU tests. A test that passes on Windows and fails on arm64 is telling you something, and it
is not about the GPU.

---

## 2. GPU verification

The GPU tier is marker-gated so it never runs on the dev machine.

```bash
# [box] — the GPU tier only
uv run pytest -m gpu -v

# everything, including GPU
uv run pytest -v

# one milestone's tests
uv run pytest tests/gpu/test_device_probe.py -v
```

!!! danger "`gpu` must be a registered marker before any of this works"
    `pyproject.toml` sets `--strict-markers` and currently registers only `conformance`. Until `gpu`
    is added to `[tool.pytest.ini_options] markers`, `@pytest.mark.gpu` fails immediately with
    `'gpu' not found in markers configuration option`. **That is an M1 deliverable** — confirm it
    landed before your first transfer.

### 2.1 Per-milestone verification

Run these in order. Each assumes the previous passed.

**M3 — GPU initialisation and the memory authority**

```bash
# [box]
uv run pytest -m gpu tests/gpu/test_device_probe.py tests/gpu/test_cuda_budget.py -v

# read the device report the runtime measured, and compare it to nvidia-smi yourself
uv run python -m spark_engine.device --report        # if the agent exposed a CLI
nvidia-smi --query-gpu=memory.total,memory.used --format=csv
```

What to confirm by eye, not just by exit code:

| Check | Expected |
|---|---|
| Compute capability | `sm_121` (or whatever `nvidia-smi` reported in §0 — they must agree) |
| **Measured allocatable** | Within tolerance of `total_device_bytes` = 112 GB. **This is the number every later figure depends on** |
| Bandwidth | Recorded. Compare against the 273 GB/s specification |
| Unified memory coherent | `true` |

**M4 — the first Gemma 4 plugin**

```bash
# [box] — stage the model artifact first. It is NEVER in git.
ls -la /models/gemma4-26b-a4b-qat@sha256:*/
cat /models/gemma4-26b-a4b-qat@sha256:*/model.yaml

uv run pytest -m gpu tests/gpu/test_gemma_load.py -v
```

| Check | Expected |
|---|---|
| All 19 conformance checks pass | The runner is a valid plugin, not a special case |
| `actual_bytes` vs declared | Within 5 % |
| `--swa-full` in argv | **Refused before any byte is reserved** |
| A second, non-Gemma manifest | Enables and serves with zero diff outside `/models` |

**M5b / M6 — KV and streaming**

```bash
# [box]
uv run pytest -m gpu tests/gpu/test_kv_reconciliation.py tests/gpu/test_streaming.py \
                     tests/gpu/test_cancellation.py -v
```

**M8 — failure recovery**

```bash
# [box]
uv run pytest -m gpu tests/gpu/test_engine_kill.py -v

# then do it by hand, because the automated version can be too gentle
uv run python -m spark &                         # start the runtime
SPARK_PID=$!
sleep 30
pkill -9 -f spark_engine                         # kill the ENGINE, not the API
curl -s localhost:8900/health/live               # expect: 200. The API survives
curl -s localhost:8900/health/ready              # expect: 503
curl -s -X POST localhost:8900/v1/generate \
     -H 'content-type: application/json' \
     -d '{"model":"shinrai-genius","prompt":"hi","max_tokens":8,"stream":false,"workload_class":"interactive"}'
# expect: 503 with "no_route". NOT a 500, and NOT a success.
sleep 20
curl -s localhost:8900/health/ready              # expect: 200 after restart
kill $SPARK_PID
```

**M9 — the exit gate**

```bash
# [box]
uv run pytest -m gpu tests/gpu/test_exit_gate.py -v

# the leak check, by hand, because it is the one most worth seeing yourself
for i in $(seq 1 50); do
  curl -s -X POST localhost:8900/v1/generate \
    -H 'content-type: application/json' \
    -d '{"model":"shinrai-genius","prompt":"hello","max_tokens":16,"stream":false,"workload_class":"interactive"}' \
    > /dev/null
done
curl -s localhost:8901/admin/gpu/memory | python -m json.tool
# outstanding leases MUST be 0, and it must be 0 BEFORE the 60 s lease TTL elapses.
# If it only reaches 0 after ~60 s, the sweeper is doing the work and the leak is not fixed.
```

---

## 3. Docker

The engine image is arm64 + CUDA and **can only be built on the box.**

```bash
# [box]
cd ~/projects/shinrai/projects/spark

docker build -t spark-api:latest -f Dockerfile .
docker build -t spark-engine:latest -f engine/Dockerfile engine/

docker compose up -d
docker compose ps
docker compose logs -f spark-api
```

```bash
# health
curl -s localhost:8900/health/live      # 200
curl -s localhost:8900/health/ready     # 503 with an empty registry, 200 with a model
curl -s localhost:8902/metrics | head -40
```

```bash
# the zero-persistence check that must hold under load
curl -s localhost:8902/metrics | grep disk_writes_outside_tmpfs
# MUST be 0. Not "small". Zero.
```

```bash
# teardown
docker compose down
```

!!! note "The production compose fails closed at identity, by design"
    `docker-compose.yml` runs the production profile, which requires mTLS and exits 78 until
    Phase 1b ships. For local work on the box use the overlay:

    ```bash
    docker compose -f docker-compose.yml -f docker-compose.dev.yml up
    ```

---

## 4. Diagnostics

Loopback only, read-only, no side effects.

```bash
curl -s localhost:8901/admin/gpu/device    | python -m json.tool   # the probe report
curl -s localhost:8901/admin/gpu/memory    | python -m json.tool   # ledger vs device
curl -s localhost:8901/admin/gpu/residency | python -m json.tool   # per-model state
curl -s localhost:8901/admin/engine        | python -m json.tool   # engine state, restarts
```

**The one number to watch:** `gpu_ledger_divergence_ratio`. The ledger and `nvidia-smi` must agree
within 5 %. A divergence is not a metrics bug — it means the ledger is advisory, which is the exact
defect the architecture exists to prevent.

```bash
watch -n2 'nvidia-smi --query-gpu=memory.used --format=csv,noheader; \
           curl -s localhost:8902/metrics | grep -E "gpu_ledger_outstanding|gpu_ledger_divergence"'
```

---

## 5. Failures to expect on the first run

Ordered by how likely they are.

| Symptom | Cause | Fix |
|---|---|---|
| `'gpu' not found in markers configuration option` | `--strict-markers` and `gpu` unregistered | Add `gpu` to `markers` in `pyproject.toml`. M1 deliverable |
| `$'\r': command not found` · `exec format error` on an entrypoint | **CRLF line endings from Windows** | Add `.gitattributes` with `* text=auto eol=lf`, then `git rm --cached -r . && git reset --hard`. M1 deliverable |
| `uv sync --locked` fails: lock drift | `uv.lock` resolved on Windows lacks arm64 wheels | Re-resolve covering `linux-aarch64`, commit the lock, re-transfer. Do **not** work around it with a bare `uv sync` |
| `Configuration file not found: /etc/spark/base.toml` | `config/` not mounted or not copied into the image | Confirm the `:ro` bind and the `COPY config /etc/spark` line |
| Boot exits 78, `production profile invariants violated` | Expected without mTLS | Use the dev overlay |
| Boot refuses: allocatable below `total_device_bytes` | **The handshake gate doing its job** | Do not lower the tolerance. Re-budget from the measured figure — §4.5 of the architecture revision |
| `sm_121` mismatch on load | Manifest `runtime.compute` disagrees with the device | Fix the manifest. Do not relax the gate |
| Leases reach zero only after ~60 s | The sweeper is doing the work — **the leak is not fixed** | M5a is incomplete. Send it back |
| First inference is very slow, later ones fast | One-time PTX JIT after an arm64 build | **Discard the first call in every benchmark.** Never quote call one |

---

## 6. Quick reference

```bash
# transfer                    [dev]
git add -A && git commit -m "..." && git push backup main

# receive + build             [box]
cd ~/projects/shinrai && git pull --ff-only backup main
cd projects/spark && uv sync --locked

# non-GPU gates               [box] — must match the dev machine
uv run pytest -q && uv run mypy src && uv run lint-imports

# GPU tier                    [box]
uv run pytest -m gpu -v

# run it                      [box]
docker compose -f docker-compose.yml -f docker-compose.dev.yml up -d
curl -s localhost:8900/health/ready

# watch the number that matters
curl -s localhost:8902/metrics | grep gpu_ledger_divergence
```

---

## Related

- [Phase 2 design and implementation plan](spark-runtime-phase2.md) — what each milestone delivers
- [Phase 2 agent brief](spark-phase2-agent-brief.md) — the prompt that builds it
- [Phase 0 Completion Report](../architecture/spark-phase0-completion-2026-07-27.md) — the measurement plan these commands execute
