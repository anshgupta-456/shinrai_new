# SKU pack export/import (Slice B) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Export and import a SKU pack that copies only the Spark plugin directories that SKU needs, so a Corporate-only transfer cannot take Factory vision / 12B / E4B / null-probe.

**Architecture:** Pack YAML is a role filter over Slice A `bindings.yaml`. Python in `spark.models.packs` parses the pack, resolves plugin directory names from bindings (and `plugins_from`), and copies trees. `ops/shinrai-pack-export.sh` / `ops/shinrai-pack-import.sh` are thin wrappers. Import never starts Spark, Qwen, or 12B.

**Tech Stack:** Python 3.12, PyYAML `safe_load`, pytest (`uv run pytest` from `projects/spark`), shutil copytree.

**Spec:** `docs/superpowers/specs/2026-08-19-model-role-plugin-sku-pack-design.md` §6–9.  
**Depends on Slice A (already in the working tree, uncommitted):** `spark.models.roles`, `spark.models.bindings`.

## Global Constraints

- No model family names (`gemma`, `bge-m3`, `qwen`, …) in `projects/spark/src/` — `tests/architecture/test_no_model_specific_logic.py` must stay green. Plugin names belong in pack YAML and tests only.
- `yaml.safe_load` only (never `yaml.load`). Pack parse may live in `spark.models.packs`. Update the PyYAML comment in `projects/spark/pyproject.toml` to name `models.packs`.
- `spark.models` must not import `httpx` / FastAPI.
- No `print` in `src/spark` (ruff T20). Scripts under `projects/spark/scripts/` may write JSON/text to stdout.
- Core keeps `SHINRAI_GENIUS_MODEL=shinrai-genius`. Do not add Core model-name env vars.
- Do not start Qwen `:8009` or Gemma 12B `:8005`. Do not raise `max_llm_residents` above 1.
- Fail closed: missing required role plugin, excluded plugin selected, missing rerank artifact → export/import non-zero, dest incomplete.
- `--with-ocr` / `--with-asr` are recognized and **refuse** (exit 2, `sidecar_export_unsupported`). Do not invent OCR/ASR copy trees in this slice.
- Do not git commit unless the operator explicitly asks (this workspace forbids unsolicited commits). Skip every Step 5 commit.

**Out of this plan:** live H200 import boot, laptop packs, OCI, hot-swap.

**Pack archive layout** (`--out DIR`):

```text
DIR/
  pack.yaml
  bindings.yaml
  overlay.env          # SHINRAI_ALLOWED_PRODUCTS=<csv from pack>
  models/<plugin>/…    # full plugin directory copy (model.yaml + whatever else is there)
```

---

### Task 1: Parse `SkuPack`

**Files:**
- Create: `projects/spark/src/spark/models/packs.py`
- Test: `projects/spark/tests/unit/test_models_packs.py`
- Modify: `projects/spark/pyproject.toml` (PyYAML comment only)

**Interfaces:**
- Consumes: `ProductRole`, `required_roles`
- Produces:
  - `API_VERSION = "shinrai.pack/v1"`, `KIND = "SkuPack"`, `MAX_BYTES = 64 * 1024`
  - `class PackError` frozen: `code: str`, `detail: str`
  - `class SkuPack` frozen: `sku: str`, `allowed_products: tuple[str, ...]`, `roles: tuple[ProductRole, ...]`, `exclude_plugins: tuple[str, ...]`, `plugins_from: str | None`, `sidecars: tuple[str, ...]`
  - `def parse_pack(raw: bytes) -> Outcome[SkuPack, PackError]`

- [ ] **Step 1: Write the failing tests**

Create `projects/spark/tests/unit/test_models_packs.py`:

```python
from spark.common.result import is_err, unwrap
from spark.models.packs import parse_pack
from spark.models.roles import ProductRole

CORPORATE = b"""
apiVersion: shinrai.pack/v1
kind: SkuPack
sku: corporate
allowed_products: [corporate]
roles: [genius, embed, rerank]
sidecars: []
exclude_plugins:
  - extra-vision
  - extra-mid
"""


def test_parses_corporate_pack() -> None:
    pack = unwrap(parse_pack(CORPORATE))
    assert pack.sku == "corporate"
    assert pack.roles == (ProductRole.GENIUS, ProductRole.EMBED, ProductRole.RERANK)
    assert pack.exclude_plugins == ("extra-vision", "extra-mid")
    assert pack.plugins_from is None


def test_plugins_from_is_recorded() -> None:
    raw = b"""
apiVersion: shinrai.pack/v1
kind: SkuPack
sku: education
allowed_products: [education]
roles: [genius, embed, rerank]
plugins_from: corporate
"""
    pack = unwrap(parse_pack(raw))
    assert pack.plugins_from == "corporate"


def test_unknown_role_in_pack_is_refused() -> None:
    raw = CORPORATE.replace(b"rerank", b"rerank\n  - wizard")
    outcome = parse_pack(raw)
    assert is_err(outcome)
    assert outcome.error.code == "unknown_role"


def test_pack_roles_must_cover_sku_required() -> None:
    raw = b"""
apiVersion: shinrai.pack/v1
kind: SkuPack
sku: factory
allowed_products: [factory]
roles: [genius, embed, rerank]
"""
    outcome = parse_pack(raw)
    assert is_err(outcome)
    assert outcome.error.code == "missing_required_role"


def test_wrong_kind_is_refused() -> None:
    outcome = parse_pack(CORPORATE.replace(b"kind: SkuPack", b"kind: RoleBindings"))
    assert is_err(outcome)
    assert outcome.error.code == "unsupported_kind"
```

If the `unknown_role` replace is fragile, use a full factory-missing-vision YAML (already in `test_pack_roles_must_cover_sku_required`) and a dedicated wizard YAML for unknown_role.

- [ ] **Step 2: Run tests to verify they fail**

```bash
uv run pytest tests/unit/test_models_packs.py -v
```

Expected: FAIL `parse_pack` not defined.

- [ ] **Step 3: Implement `parse_pack`**

Mirror `parse_bindings` fail-closed style (`yaml.safe_load`, whitelist keys, `PackError` codes: `too_large`, `not_yaml`, `not_a_mapping`, `unknown_field`, `unsupported_api_version`, `unsupported_kind`, `unknown_sku`, `unknown_role`, `missing_required_role`, `invalid_entry`).

Allowed top-level keys: `apiVersion`, `kind`, `sku`, `allowed_products`, `roles`, `sidecars`, `exclude_plugins`, `plugins_from`.

Rules:
- `sku` must pass `required_roles(sku)` (same SKUs as Slice A).
- `roles` is a list of known `ProductRole` values. Must include every `required_roles(sku)` member. Extra declared roles (e.g. unused) are allowed only if they are known ProductRoles.
- `allowed_products` non-empty list of strings; each must be `corporate` | `education` | `factory`.
- `exclude_plugins` optional list of non-empty strings (opaque directory names).
- `plugins_from` optional string SKU (`corporate` | `education` | `factory`) or omitted/null.
- `sidecars` optional list of strings (opaque); default `()`.
- `plugins_from` if set must differ from `sku`.

Use `is_err` / `Err` / `Ok` like bindings. Add `# noqa: PLR0911,PLR0912` if ruff complains, same comment style as `parse_bindings`.

- [ ] **Step 4: Run tests**

```bash
uv run pytest tests/unit/test_models_packs.py tests/unit/test_models_bindings.py tests/architecture/test_no_model_specific_logic.py -v
```

Expected: PASS.

- [ ] **Step 5: Commit** (skip)

---

### Task 2: Resolve export plugin names

**Files:**
- Modify: `projects/spark/src/spark/models/packs.py`
- Test: `projects/spark/tests/unit/test_models_pack_resolve.py`

**Interfaces:**
- Consumes: `parse_pack`, `parse_bindings`, `RoleBindings`, `SkuPack`, `required_roles`
- Produces:
  - `class PackPlan` frozen: `sku: str`, `allowed_products: tuple[str, ...]`, `plugins: tuple[str, ...]`, `roles: dict[ProductRole, str]`
  - `def load_pack(path: Path) -> Outcome[SkuPack, PackError]`
  - `def resolve_pack_plan(pack: SkuPack, bindings: RoleBindings, *, related: SkuPack | None = None) -> Outcome[PackPlan, PackError]`

`related` is the parsed `plugins_from` pack (caller loads it). If `pack.plugins_from` is set and `related` is None → `PackError("plugins_from_missing", ...)`. If `related.sku != pack.plugins_from` → `plugins_from_mismatch`.

Resolution:
1. `role_list = related.roles if related is not None else pack.roles`
2. For each role in `role_list`, `plugin = bindings.roles.get(role)`; missing → `missing_required_role`.
3. If `plugin` is in `pack.exclude_plugins` **or** `related.exclude_plugins` (if related) → `excluded_plugin`.
4. Deduplicate plugins preserving first-seen order.
5. `PackPlan.roles` is `{role: plugin}` for `role_list`.
6. `PackPlan.sku` / `allowed_products` come from the **requested** pack (education keeps `sku=education` even when plugins_from corporate).

Also: every role in `required_roles(pack.sku)` must appear in `PackPlan.roles` after resolution. Education required roles are embed/rerank/genius — satisfied by corporate's three. Factory pack without vision in bindings fails `missing_required_role`.

- [ ] **Step 1: Write failing tests**

```python
from spark.common.result import is_err, unwrap
from spark.models.bindings import parse_bindings
from spark.models.packs import parse_pack, resolve_pack_plan
from spark.models.roles import ProductRole

BINDINGS = b"""
apiVersion: shinrai.bindings/v1
kind: RoleBindings
sku: corporate
roles:
  genius: plugin-genius
  embed: plugin-embed
  rerank: plugin-rerank
"""

CORP_PACK = b"""
apiVersion: shinrai.pack/v1
kind: SkuPack
sku: corporate
allowed_products: [corporate]
roles: [genius, embed, rerank]
exclude_plugins: [plugin-vision]
"""

EDU_PACK = b"""
apiVersion: shinrai.pack/v1
kind: SkuPack
sku: education
allowed_products: [education]
roles: [genius, embed, rerank]
plugins_from: corporate
"""


def test_corporate_plan_three_plugins() -> None:
    pack = unwrap(parse_pack(CORP_PACK))
    bindings = unwrap(parse_bindings(BINDINGS))
    plan = unwrap(resolve_pack_plan(pack, bindings))
    assert plan.plugins == ("plugin-genius", "plugin-embed", "plugin-rerank")
    assert plan.sku == "corporate"


def test_education_plugins_from_does_not_add_a_fourth() -> None:
    corp = unwrap(parse_pack(CORP_PACK))
    edu = unwrap(parse_pack(EDU_PACK))
    bindings = unwrap(parse_bindings(BINDINGS))
    plan = unwrap(resolve_pack_plan(edu, bindings, related=corp))
    assert plan.sku == "education"
    assert plan.plugins == ("plugin-genius", "plugin-embed", "plugin-rerank")


def test_excluded_plugin_in_bindings_fails() -> None:
    pack = unwrap(parse_pack(CORP_PACK.replace(b"plugin-vision", b"plugin-genius")))
    bindings = unwrap(parse_bindings(BINDINGS))
    outcome = resolve_pack_plan(pack, bindings)
    assert is_err(outcome)
    assert outcome.error.code == "excluded_plugin"


def test_factory_without_vision_binding_fails() -> None:
    raw = b"""
apiVersion: shinrai.pack/v1
kind: SkuPack
sku: factory
allowed_products: [factory]
roles: [genius, embed, rerank, vision]
"""
    pack = unwrap(parse_pack(raw))
    bindings = unwrap(parse_bindings(BINDINGS))
    outcome = resolve_pack_plan(pack, bindings)
    assert is_err(outcome)
    assert outcome.error.code == "missing_required_role"
```

- [ ] **Step 2: RED**

```bash
uv run pytest tests/unit/test_models_pack_resolve.py -v
```

Expected: FAIL `resolve_pack_plan` missing.

- [ ] **Step 3: Implement**

- [ ] **Step 4: GREEN**

```bash
uv run pytest tests/unit/test_models_packs.py tests/unit/test_models_pack_resolve.py tests/architecture/test_no_model_specific_logic.py -v
```

- [ ] **Step 5: Commit** (skip)

---

### Task 3: Shipped pack YAML + export copy

**Files:**
- Create: `deploy/model-plane/packs/corporate.yaml`
- Create: `deploy/model-plane/packs/education.yaml`
- Create: `deploy/model-plane/packs/factory.yaml`
- Create: `projects/spark/src/spark/models/pack_io.py` (copy helpers; no family names)
- Create: `projects/spark/scripts/pack_export.py`
- Test: `projects/spark/tests/unit/test_pack_export.py`

**Interfaces:**
- Consumes: `parse_pack`, `parse_bindings`, `resolve_pack_plan`, `bindings_to_yaml`
- Produces:
  - `def export_pack(*, pack_path: Path, bindings_path: Path, packs_dir: Path, registry_root: Path, dest: Path) -> Outcome[PackPlan, PackError]`
  - Writes dest layout as in the plan header. `overlay.env` is exactly `SHINRAI_ALLOWED_PRODUCTS=` + comma-joined `allowed_products` + newline.
  - Dest `bindings.yaml` uses `RoleBindings(sku=pack.sku, roles=plan.roles)` so education export rewrites sku to `education`.
  - Dest `pack.yaml` is a byte copy of `pack_path`.
  - Copy each plugin dir with `shutil.copytree`. Missing source dir → `plugin_missing`.
  - Refuse if dest exists and is non-empty (`dest_not_empty`).
  - A plugin listed in `exclude_plugins` that merely **exists** on the source registry is not copied (resolution already omits it). Add an assertion in the test that a sibling `extra-vision` dir is absent from dest.

Shipped YAML (plugin names allowed here):

`deploy/model-plane/packs/corporate.yaml`:

```yaml
apiVersion: shinrai.pack/v1
kind: SkuPack
sku: corporate
allowed_products: [corporate]
roles: [genius, embed, rerank]
sidecars: []
exclude_plugins:
  - qwen35-9b-vision
  - gemma-4-12b-it
  - gemma-4-e4b-it
  - null-probe
```

`deploy/model-plane/packs/education.yaml`:

```yaml
apiVersion: shinrai.pack/v1
kind: SkuPack
sku: education
allowed_products: [education]
roles: [genius, embed, rerank]
plugins_from: corporate
```

`deploy/model-plane/packs/factory.yaml`:

```yaml
apiVersion: shinrai.pack/v1
kind: SkuPack
sku: factory
allowed_products: [factory]
roles: [genius, embed, rerank, vision]
sidecars: []
exclude_plugins:
  - gemma-4-12b-it
  - gemma-4-e4b-it
  - null-probe
```

- [ ] **Step 1: Failing tests** in `test_pack_export.py` using `tmp_path`:

Build a fake registry with dirs `plugin-genius`, `plugin-embed`, `plugin-rerank`, `plugin-vision` each containing `model.yaml` bytes `"n: {name}\n"`. Bindings corporate three plugins. Corporate pack YAML in tmp (exclude `plugin-vision`). Call `export_pack`. Assert dest `models/` has exactly those three names (sorted compare). Assert `plugin-vision` not in dest.

Second test: education pack with `plugins_from: corporate` → still three plugins, `bindings.yaml` sku education.

Third test: factory pack + factory bindings that include `vision: plugin-vision` → dest models includes `plugin-vision` (four dirs).

Fourth: `test_shipped_corporate_pack_parses` reads repo `deploy/model-plane/packs/corporate.yaml` via `Path(__file__).resolve().parents[4]` and `unwrap(parse_pack(...))`. Plugin names may appear in this test file.

- [ ] **Step 2: RED**

- [ ] **Step 3: Implement `export_pack` + script `pack_export.py`**

Script argparse: `--pack`, `--bindings`, `--packs-dir`, `--registry`, `--out`. Prefer loading related pack from `--packs-dir / {plugins_from}.yaml`. JSON plan to stdout on success; stderr+exit 2 on error. `--with-ocr` / `--with-asr` flags: if either set, exit 2 `sidecar_export_unsupported` before copy.

- [ ] **Step 4: GREEN**

```bash
uv run pytest tests/unit/test_pack_export.py tests/unit/test_models_packs.py tests/unit/test_models_pack_resolve.py tests/architecture/test_no_model_specific_logic.py -v
```

If shipped factory.yaml fails parse because vision is in roles — that is intended; `parse_pack` requires factory roles include vision. Corporate/education shipped files must parse.

- [ ] **Step 5: Commit** (skip)

---

### Task 4: Import fail-closed + shell wrappers

**Files:**
- Modify: `projects/spark/src/spark/models/pack_io.py` (`import_pack`)
- Create: `projects/spark/scripts/pack_import.py`
- Create: `ops/shinrai-pack-export.sh`
- Create: `ops/shinrai-pack-import.sh`
- Test: `projects/spark/tests/unit/test_pack_import.py`
- Test: `projects/spark/tests/architecture/test_pack_scripts.py`

**Interfaces:**
- Consumes: `parse_pack`, `parse_bindings`, `resolve_pack_plan`, `export_pack` (for round-trip)
- Produces:
  - `def import_pack(*, archive: Path, registry_root: Path, bindings_path: Path) -> Outcome[PackPlan, PackError]`
  - Copy `archive/models/<plugin>` → `registry_root/<plugin>` (fail if source missing: `plugin_missing`).
  - Install `archive/bindings.yaml` to `bindings_path` (write `.bak` first if dest exists).
  - Do **not** start Spark, curl, Qwen, or 12B.
  - Before copy: parse archive pack+bindings, resolve plan, require every `plan.plugins` dir exists under `archive/models`. Missing rerank dir → `plugin_missing`.
  - If archive `pack.yaml` `plugins_from` is set, related pack is **not** required in the archive (plan.roles already in dest bindings). Resolve using archive pack + archive bindings only: if `plugins_from` set, treat roles from the archive pack's own `roles` field (already the three) — **do not** require related file at import. Implement: `import_pack` calls `resolve_pack_plan(pack, bindings, related=None)` only when `plugins_from` is None; when `plugins_from` is set, resolve against `pack.roles` directly (same as related.roles would have been) by passing a synthetic related **or** by a `related=SkuPack(... copy roles ...)` built from the archive pack itself (`plugins_from` ignored at import because the archive already filtered). Simplest: `resolve_pack_plan` gains `ignore_plugins_from: bool = False`; import sets True.

  Cleaner: on import, if `plugins_from` is set, call `resolve_pack_plan` with `related=pack` replaced by constructing `SkuPack` with `plugins_from=None` and same roles. Add `SkuPack` without plugins_from via dataclass replace:

  ```python
  from dataclasses import replace
  effective = replace(pack, plugins_from=None)
  ```

  Then `resolve_pack_plan(effective, bindings)` uses `pack.roles`.

- [ ] **Step 1: Failing tests**

```python
def test_import_missing_rerank_dir_fails(tmp_path: Path) -> None:
    # export a valid three-plugin pack, then delete dest/models/plugin-rerank, then import
    ...
    outcome = import_pack(archive=archive, registry_root=reg2, bindings_path=reg2 / "bindings.yaml")
    assert is_err(outcome)
    assert outcome.error.code == "plugin_missing"


def test_import_round_trip_restores_three_plugins(tmp_path: Path) -> None:
    ...
    plan = unwrap(import_pack(...))
    assert (reg2 / "plugin-embed" / "model.yaml").is_file()
    assert (reg2 / "plugin-vision").exists() is False
```

Architecture test `test_pack_scripts.py`:

```python
from pathlib import Path

REPO = Path(__file__).resolve().parents[4]
EXPORT = REPO / "ops" / "shinrai-pack-export.sh"
IMPORT = REPO / "ops" / "shinrai-pack-import.sh"
FORBIDDEN_START = (":8009", ":8005")


def test_export_import_scripts_exist_and_call_python() -> None:
    assert EXPORT.is_file()
    assert IMPORT.is_file()
    for path in (EXPORT, IMPORT):
        text = path.read_text(encoding="utf-8")
        assert "pack_export.py" in text or "pack_import.py" in text
        for token in FORBIDDEN_START:
            assert token not in text
```

- [ ] **Step 2: RED**

- [ ] **Step 3: Implement import + shells**

`ops/shinrai-pack-export.sh`:

```bash
#!/usr/bin/env bash
set -euo pipefail
SPARK_ROOT="${SPARK_ROOT:-$HOME/ansh/shinrai/shinrai_new/projects/spark}"
REPO_ROOT="$(cd "$SPARK_ROOT/../.." && pwd)"
SKU="${1:?usage: $0 <sku> --out <dir>}"
# parse --out, optional --with-ocr/--with-asr
BINDINGS="${SHINRAI_MODEL_BINDINGS:-$REPO_ROOT/deploy/model-plane/bindings.yaml}"
PACKS="$REPO_ROOT/deploy/model-plane/packs"
PACK="$PACKS/${SKU}.yaml"
# .venv python or uv run, same pattern as ops/spark-role-bind.sh
```

`ops/shinrai-pack-import.sh`:

```bash
# usage: $0 <archive-dir>
# registry: $SPARK_ROOT/models
# bindings: $SHINRAI_MODEL_BINDINGS or repo deploy/model-plane/bindings.yaml
```

No plugin family names in the shell files. No `llama-server`, no gpurun, no curl to :8009/:8005.

- [ ] **Step 4: GREEN**

```bash
uv run pytest tests/unit/test_pack_import.py tests/unit/test_pack_export.py tests/architecture/test_pack_scripts.py tests/architecture/test_no_model_specific_logic.py tests/architecture/test_bringup_bindings.py -v
```

- [ ] **Step 5: Commit** (skip)

---

## Self-review (spec coverage)

| Spec requirement | Task |
|---|---|
| `packs/corporate.yaml` roles + exclude list | 3 |
| Education `plugins_from: corporate`, no fourth plugin | 2, 3 |
| Factory export includes vision plugin | 3 |
| Export copies bindings + pack + plugin dirs | 3 |
| Export refuses exclude_plugins | 2, 3 |
| Import missing rerank fails closed | 4 |
| No Qwen/12B start | 4 |
| Sidecars opt-in not default | 3 (`--with-ocr` refuse) |
| Laptop / OCI / hot-swap | out of scope |
