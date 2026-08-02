---
title: Spark / SIL Phase 2–4 testing commands
description: Copy-paste test ladders for Phase 2 (GPU runtime), Phase 3 (multi-kind + exit), and Phase 4 (SIL). H200-oriented; hermetic vs live called out.
date: 2026-08-02
last_updated: 2026-08-02
---

# Spark / SIL Phase 2–4 testing commands

One operator sheet for **Phase 2**, **Phase 3**, and **Phase 4** gates.

| Phase | Package / tree | Required (CI / source) | Optional (H200 live) |
|---|---|---|---|
| **2** | `projects/spark` | CPU pytest + mypy + ruff + lint-imports | `pytest -m gpu` under `gpurun` |
| **3** | `projects/spark` | CPU suite + static | GPU suite + `ci_phase3_exit_gate.sh` |
| **4** | `projects/shinrai/intelligence` | `ci_phase4_exit_gate.sh` + `sil-eval cpu` | Live SIL→Spark smoke + `sil-eval gpu_spark` |

**H200 paths used in this doc** (adjust if your checkout differs):

```bash
SPARK=~/ansh/shinrai/shinrai_new/projects/spark
SIL=~/ansh/shinrai/shinrai_new/projects/shinrai/intelligence
GGUF_GENIUS=$HOME/ansh/models/gemma-4-26B-A4B-it/gemma-4-26B-A4B-it-Q4_0.gguf
GGUF_EMBED=$HOME/ansh/models/retrieval/bge-m3-FP16.gguf
GGUF_RERANK=$HOME/ansh/models/retrieval/bge-reranker-v2-m3-FP16.gguf
LLAMA_SERVER=$HOME/ansh/llama.cpp/build/bin/llama-server
```

On H200, GPU tests need **`gpurun`**. Outside an allocation, NVML often fails hard (not skip).

---

## Phase 2 — GPU runtime foundation

Authority: [spark-phase2-server-runbook.md](spark-phase2-server-runbook.md), [spark-phase2-completion-agent-brief.md](spark-phase2-completion-agent-brief.md).

### P2 · CPU + static (required)

```bash
cd "$SPARK"
source .venv/bin/activate   # or: uv sync

uv run pytest tests/unit tests/architecture tests/contract tests/integration -q --tb=line
uv run mypy src
uv run ruff check .
uv run ruff format --check .
uv run lint-imports
```

**Pass bar:** all green; import-linter contracts kept (count grows by phase).

### P2 · GPU (optional / hardware)

```bash
cd "$SPARK"
export SPARKGATE_MODEL_GGUF="$GGUF_GENIUS"
export SPARKGATE_LLAMA_SERVER="$LLAMA_SERVER"

# Full GPU marker suite (generation-focused Phase 2 gates live here)
gpurun -g 1 env \
  SPARKGATE_MODEL_GGUF="$SPARKGATE_MODEL_GGUF" \
  SPARKGATE_LLAMA_SERVER="$SPARKGATE_LLAMA_SERVER" \
  uv run pytest -m gpu -v --tb=short
```

Focused historical Phase 2 slices (if still present / renamed under `tests/gpu/`):

```bash
gpurun -g 1 env SPARKGATE_MODEL_GGUF="$GGUF_GENIUS" SPARKGATE_LLAMA_SERVER="$LLAMA_SERVER" \
  uv run pytest -m gpu tests/gpu/test_real_model.py -v --tb=short
```

KV coefficient measurement (manual calibration, not pytest):

```bash
gpurun -g 1 bash scripts/measure_kv_coefficients.sh "$GGUF_GENIUS"
```

---

## Phase 3 — Multi-kind + residency + exit

Authority: [spark-phase3-progress.md](spark-phase3-progress.md), [spark-phase3-agent-brief.md](spark-phase3-agent-brief.md).

### P3 · CPU + static (required)

```bash
cd "$SPARK"
source .venv/bin/activate

uv run pytest tests/unit tests/architecture tests/contract tests/integration -q --tb=line
uv run mypy src engine
uv run ruff check src engine tests
uv run ruff format --check src engine tests
uv run lint-imports
```

**Pass bar (H200 2026-08-02 class):** ~990+ passed, 1 deselected; mypy/ruff clean; import-linter contracts kept.

**Hygiene:** do **not** leave `models/**/*.minisig` in the tree (live-smoke dummies break `test_no_signature_is_committed`). Delete before CPU gates:

```bash
rm -f models/*/model.yaml.minisig
```

### P3 · Full GPU suite (hardware)

```bash
cd "$SPARK"
export SPARKGATE_MODEL_GGUF="$GGUF_GENIUS"
export SPARKGATE_EMBEDDING_GGUF="$GGUF_EMBED"
export SPARKGATE_RERANK_GGUF="$GGUF_RERANK"
export SPARKGATE_LLAMA_SERVER="$LLAMA_SERVER"

gpurun -g 1 env \
  SPARKGATE_MODEL_GGUF="$SPARKGATE_MODEL_GGUF" \
  SPARKGATE_EMBEDDING_GGUF="$SPARKGATE_EMBEDDING_GGUF" \
  SPARKGATE_RERANK_GGUF="$SPARKGATE_RERANK_GGUF" \
  SPARKGATE_LLAMA_SERVER="$SPARKGATE_LLAMA_SERVER" \
  uv run pytest -m gpu -v --tb=short
```

**Pass bar (H200):** ~19 passed, 1 skipped (`test_container_boot` under `gpurun` is expected skip).

### P3 · S3-M12 exit gate (hardware, required for Phase 3 close)

```bash
cd "$SPARK"
export SPARKGATE_MODEL_GGUF="$GGUF_GENIUS"
export SPARKGATE_OCR_GGUF="$GGUF_EMBED"   # measurable encoder; OCR is architectural
export SPARKGATE_LLAMA_SERVER="$LLAMA_SERVER"

gpurun -g 1 env \
  SPARKGATE_MODEL_GGUF="$SPARKGATE_MODEL_GGUF" \
  SPARKGATE_OCR_GGUF="$SPARKGATE_OCR_GGUF" \
  SPARKGATE_LLAMA_SERVER="$SPARKGATE_LLAMA_SERVER" \
  bash scripts/ci_phase3_exit_gate.sh
```

**Pass bar:** 4/4 (`test_real_ocr_*` + `test_phase3_exit_gate_third_kind_beside_pinned_llm`).

---

## Phase 4 — SIL (Shinrai Intelligence Layer)

Authority: [spark-phase4-implementation-spec.md](spark-phase4-implementation-spec.md), [spark-phase4-progress.md](spark-phase4-progress.md).  
Package: `projects/shinrai/intelligence` (`shinrai-sil`).

### P4 · Inventory — every hermetic test module

Run all of these via the one-shot exit script (below). Individual modules:

| Area | Paths under `tests/` |
|---|---|
| Analyze | `analyze/test_analyzer.py` |
| Intent | `intent/test_classifier.py`, `test_or_bias.py`, `test_api_security.py` |
| Capabilities | `capabilities/test_registry.py`, `test_planner.py`, `test_product_filter.py` |
| Plan | `plan/test_compiler_snapshots.py`, `test_no_digests.py`, `test_ocr_product_vs_spark.py` |
| Context | `context/test_*.py` (budget, fences, language, citations, handler wire) |
| Exec | `exec/test_topo.py`, `test_retry.py`, `test_cancel.py`, `test_parallel.py` |
| Tools / moat | `tools/test_mint_not_send.py`, `test_product_walls.py`, `test_allowlist_escalation.py` |
| Memory | `memory/test_namespace_isolation.py`, `test_summary_trigger.py`, `test_no_spark_persistence.py` |
| SparkClient | `spark_client/test_client_mock.py` |
| API | `api/test_runs.py` |
| Eval (P4-M9) | `eval/test_cpu_suite.py`, `test_citation_ladder.py` |
| Exit gate (P4-M10) | `exit_gate/test_response_builder.py`, `test_degrade_drills.py` |

### P4 · Hermetic exit (required — CI / source DoD)

```bash
cd "$SIL"
source .venv/bin/activate
pip install -e .
pip install pytest==9.0.3 mypy==1.18.2 ruff==0.14.0 import-linter==2.3 types-PyYAML==6.0.12.20250915

export PYTHONUTF8=1
export PYTHONIOENCODING=utf-8
export SIL_METRICS_ENABLED=1
export SIL_INTENT_USE_SPARK=0

# One shot: pytest + mypy + ruff + import-linter + P4-M10 hermetic cases
bash scripts/ci_phase4_exit_gate.sh

# Eval harness (P4-M9)
sil-eval run --profile cpu
```

Piecewise equivalent:

```bash
python -m pytest -q --tb=line
python -m mypy sil
python -m ruff check sil tests
python -c "import sys; sys.stdout.reconfigure(encoding='utf-8'); from importlinter.cli import lint_imports; raise SystemExit(lint_imports())"
python scripts/ci_phase4_exit_gate.py --json
sil-eval run --profile cpu
```

**Pass bar:**

| Gate | Expect |
|---|---|
| pytest | **130 passed** (count may rise; do not drop) |
| mypy / ruff | clean |
| import-linter | **15/15 kept** |
| exit gate JSON | `"ok": true`, all cases below |
| `sil-eval cpu` | **PASS**, metrics at baseline |

**Exit-gate cases (hermetic FakeSpark):**

| Case | Expect |
|---|---|
| `chat` | `completed` · `chat.simple` |
| `rag` | `completed` · citation events |
| `ocr_product` | `completed` · `product_ocr_stub` · not Spark OCR |
| `search` | `completed` · `search.federated_v1` |
| `tool_mint` | `draft_id` + `land_blocked` |
| `edu_corp_wall` | education cannot mint corp email |
| `degrade_embed` / `degrade_rerank` | soft-complete + degraded flags |
| `free_form_blocked` | `sil.plan.free_form_forbidden` |

### P4 · Focused slices (optional reruns)

```bash
cd "$SIL" && source .venv/bin/activate
python -m pytest -q --tb=line \
  tests/tools tests/memory tests/exec tests/plan tests/eval tests/exit_gate
```

### P4 · Optional eval against live Spark URL

Not merge-blocking (GPU contention / flakiness by design):

```bash
cd "$SIL" && source .venv/bin/activate
export SIL_EVAL_SPARK_BASE_URL=http://127.0.0.1:8900
sil-eval run --profile gpu_spark
# or: sil-eval run --profile gpu_spark --json
```

### P4 · Live SIL → Spark orchestration smoke (optional H200 evidence)

Null-probe proves the control path (filler text). Real Gemma needs remote engine + gemma digest (separate).

**1) Start Spark (development, local NullRunner):**

```bash
cd "$SPARK" && source .venv/bin/activate
# Required patches for LOCAL develop smoke (if not already in tree):
#   - NullProfile resolve in src/spark/bootstrap/container.py
#   - QUEUE streams SSE in src/spark/gateway/routes/generate.py

printf 'dummy\n' > models/null-probe/model.yaml.minisig   # AcceptUnsigned needs a file present
pkill -f 'python -m spark' || true
export SPARK_ENV=development
export SPARK_CONFIG_DIR="$PWD/config"
export SPARK_MODELS__REGISTRY_ROOT="$PWD/models"
export SPARK_MODELS__REQUIRE_SIGNATURES=false
nohup python -m spark > /tmp/spark.log 2>&1 &
sleep 2
curl -sS http://127.0.0.1:8900/health/live; echo

DIGEST=$(python -c "from pathlib import Path; import hashlib; print('sha256:'+hashlib.sha256(Path('models/null-probe/model.yaml').read_bytes()).hexdigest())")
DIGEST_ENC=$(python -c "import urllib.parse,sys; print(urllib.parse.quote(sys.argv[1], safe=''))" "$DIGEST")
curl -sS -X POST "http://127.0.0.1:8900/admin/models/${DIGEST_ENC}/enable"; echo
curl -sS -X POST "http://127.0.0.1:8900/admin/aliases/genius/flip" \
  -H "Content-Type: application/json" -d "{\"new_digest\":\"$DIGEST\"}"; echo

curl -sS -N http://127.0.0.1:8900/v1/generate \
  -H "Content-Type: application/json" \
  -d '{"model":"genius","prompt":"hi","max_tokens":8,"stream":true,"workload_class":"interactive","session_id":"t","stop":[]}'
echo
# Expect SSE data lines, not 202 queue JSON
```

**2) Start SIL:**

```bash
cd "$SIL" && source .venv/bin/activate
# SIL is stdlib HTTP — not uvicorn
pkill -f 'python -m sil.main' || true
export SIL_SPARK_BASE_URL=http://127.0.0.1:8900
export SIL_BIND_HOST=127.0.0.1
export SIL_BIND_PORT=8700
test -f /tmp/sil_intel_token.txt || openssl rand -hex 32 > /tmp/sil_intel_token.txt
export SIL_INTEL_TOKEN="$(cat /tmp/sil_intel_token.txt)"
nohup python -m sil.main > /tmp/sil.log 2>&1 &
sleep 1
curl -sS http://127.0.0.1:8700/health; echo
```

### Phase 5 — enterprise desktop store (P5-M2 / sidecar)

OAD-P5-1 **Ruled B** (local sidecar). OAD-P5-2 **Ruled B** (expire appliance; no dual-write).

```bash
cd "$SIL" && source .venv/bin/activate
mkdir -p "$HOME/.shinrai/sil"
export SIL_STATE_MODE=desktop
export SIL_DESKTOP_STORE="$HOME/.shinrai/sil/runs.db"
export SIL_DURABLE_PAYLOAD_MODE=metadata          # OAD-P5-4 Ruled A
export SIL_RUN_RETENTION_DAYS=30
# Optional: expire old appliance DB without dual-write
# export SIL_RUNSTORE_PATH=/path/to/legacy/appliance.db
export SIL_SPARK_BASE_URL=http://127.0.0.1:8900
export SIL_BIND_HOST=127.0.0.1
export SIL_BIND_PORT=8700
export SIL_INTEL_TOKEN="$(cat /tmp/sil_intel_token.txt)"
# Fail-closed: missing SIL_DESKTOP_STORE with SIL_STATE_MODE=desktop → exit 2
python -m sil.main
# Health must include state_mode=desktop and store.backend=desktop_sqlite
curl -sS http://127.0.0.1:8700/health | python -m json.tool
curl -sS http://127.0.0.1:8700/health/ready | python -m json.tool
```

**Deploy contract:** `SIL_STATE_MODE=desktop` · `SIL_DESKTOP_STORE` absolute path · metadata payloads · retention days · sidecar bind `127.0.0.1` on product hosts (not public). Appliance-only = `SIL_STATE_MODE=appliance_transitional` + `SIL_RUNSTORE_PATH` (transitional; not GA default).

**GA env fragment (operator):** `bash ops/ws-sil-ga-env.sh` prints defaults; `--apply` appends to `~/.shinrai/sil.env`. Core still needs `SIL_ORCHESTRATOR=1` + `SIL_BASE_URL` + token when cutting chat/RAG/OCR/search to SIL.

Schema **v2+** co-locates MemoryPort tables in the same desktop SQLite file (conversation / workspace / semantic). `/health` must report `memory.backend=desktop_sqlite` and `memory.hermes_sessiondb=false`. See [sil-sessiondb-retirement-path](sil-sessiondb-retirement-path.md).

**Disk auditor (P5-M9):** after deploy / in CI:

```bash
python scripts/ci_sil_disk_auditor.py --path "$SIL_DESKTOP_STORE" --json
# Exit 0 = clean; exit 1 = body-key leak under metadata/redacted (fail-closed)
```

### Phase 5 — live genius / OCR (P5-M7 / P5-M8) + exit gate (P5-M10)

Hermetic exit **never** claims C1–C3. Live evidence is separate.

**OAD-P5-5 Ruled (A):** C1 requires resident **gemma** on a **REMOTE** engine. Null-probe LOCAL filler is not C1.

#### Proper close (H200) — preferred

```bash
cd "$SIL"
export SPARK="$SPARK"
export SPARKGATE_MODEL_GGUF="$GGUF_GENIUS"
export SPARKGATE_EMBEDDING_GGUF="$GGUF_EMBED"
export SPARKGATE_RERANK_GGUF="$GGUF_RERANK"
export SPARKGATE_LLAMA_SERVER="$LLAMA_SERVER"
# Optional C3 (Unlimited-OCR multipart):
# export SIL_PRODUCT_OCR_URL=http://127.0.0.1:9010/v1/parse
# export SIL_PRODUCT_OCR_FIXTURE=/path/to/page.png
bash scripts/ci_phase5_h200_proper_close.sh
# Stages weights.gguf symlinks, boots SPARK_ENGINE__MODE=remote, enables
# gemma+bge-m3+bge-reranker-v2-m3, flips genius/embed/rerank, runs smoke --require
# + exit gate --require-live.
```

#### Hermetic + manual live smoke

```bash
cd "$SIL" && source .venv/bin/activate
# Hermetic programme gate (C1–C3 deferred OK):
python scripts/ci_phase5_exit_gate.py --json

# Live GPU (WS / H200) — optional; writes evidence for disposition:
export SIL_SPARK_BASE_URL=http://127.0.0.1:8900
export SIL_SPARK_TOKEN=...   # if required
# Optional M8:
# export SIL_PRODUCT_OCR_URL=http://127.0.0.1:9011/v1/parse
# export SIL_PRODUCT_OCR_FIXTURE=/path/to/page.png
python scripts/ci_phase5_live_smoke.py --out /tmp/p5-live.json --require --json
export SIL_PHASE5_LIVE_EVIDENCE_PATH=/tmp/p5-live.json
python scripts/ci_phase5_exit_gate.py --json
# Fail if C1–C3 not live-proven:
python scripts/ci_phase5_exit_gate.py --require-live
```

**Null-probe guard:** short / marker / `sparknullrunnerok` responses do **not** tick P5-C1.

Draft ARB: [sil-phase5-exit-arb-2026-08-02](../architecture/sil-phase5-exit-arb-2026-08-02.md) (UNSIGNED).

**3) Classify + run + poll:**

```bash
export SIL_INTEL_TOKEN="$(cat /tmp/sil_intel_token.txt)"

curl -sS http://127.0.0.1:8700/intel/v1/classify \
  -H "Authorization: Bearer $SIL_INTEL_TOKEN" -H "Content-Type: application/json" \
  -d '{"session":{"tenant_id":"t1","product":"corporate","user_id":"u1","auth_scopes":["chat:write"]},
       "ingress":{"message":"Hello, how are you?","locale":"en","attachments":[],"ui_surface":"chat","mode_flags":{},"budget_hints":{}}}'
echo

curl -sS http://127.0.0.1:8700/intel/v1/runs \
  -H "Authorization: Bearer $SIL_INTEL_TOKEN" -H "Content-Type: application/json" \
  -d '{"session":{"tenant_id":"t1","product":"corporate","user_id":"u1","auth_scopes":["chat:write"]},
       "ingress":{"message":"Hello, how are you?","locale":"en","attachments":[],"ui_surface":"chat","mode_flags":{},"budget_hints":{}}}'
echo

RUN_ID=<paste>
curl -sS "http://127.0.0.1:8700/intel/v1/runs/${RUN_ID}" -H "Authorization: Bearer $SIL_INTEL_TOKEN"; echo
curl -sS "http://127.0.0.1:8700/intel/v1/runs/${RUN_ID}/events" -H "Authorization: Bearer $SIL_INTEL_TOKEN"; echo
```

**Pass bar:** `"status":"completed"`, recipe `chat.simple`. Text may be null-probe filler.

**4) After live smoke — restore Spark CPU hygiene:**

```bash
rm -f "$SPARK"/models/*/model.yaml.minisig
```

**5) Optional live note on exit script:**

```bash
cd "$SIL"
export SIL_SPARK_BASE_URL=http://127.0.0.1:8900
python scripts/ci_phase4_exit_gate.py --json --live
# Hermetic cases remain the CI gate; --live only records that the URL is set.
```

---

## Quick matrix (what to run when)

| Goal | Commands |
|---|---|
| PR / source gate Spark | Phase 2/3 CPU + static |
| Close Phase 3 on hardware | Phase 3 GPU suite + `ci_phase3_exit_gate.sh` |
| PR / source gate SIL | Phase 4 `ci_phase4_exit_gate.sh` + `sil-eval cpu` |
| H200 SIL evidence | Phase 4 live smoke (§ above) |
| Full box confidence | P2 CPU → P3 CPU → P3 GPU → P3 exit → P4 hermetic → P4 live |

---

## Phase 4 exit status (2026-08-02)

| Item | Status |
|---|---|
| Hermetic DoD | **PASS** (130 pytest + exit gate + `sil-eval cpu`) |
| H200 live null-probe (chat/search/OCR) | **PASS** (recorded) |
| Exit ARB | **SIGNED B** — [sil-phase4-exit-arb-2026-08-02](../architecture/sil-phase4-exit-arb-2026-08-02.md) |
| Phase 5 entry conditions | [sil-phase5-entry-conditions-2026-08-02](../architecture/sil-phase5-entry-conditions-2026-08-02.md) |
| Progress ledger | [spark-phase4-progress](spark-phase4-progress.md) |

## Explicitly out of these ladders

- Phase 5 desktop-owns-state (may open under Decision B; see entry conditions)
- Free-form LLM DAG enablement (OAD-P4-4)
- Claiming Spark OCR == product OCR
- Real Gemma chat quality (needs remote engine + gemma weights — beyond null-probe orchestration smoke)
