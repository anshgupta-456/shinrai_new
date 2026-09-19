# Model role bind (Slice A) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Spark boots and swaps models from a durable `bindings.yaml` (role → plugin), with a capability gate and dual genius aliases, and no hardcoded plugin folder names in bring-up.

**Architecture:** Product roles live in `spark.models.roles` (aliases + capability predicates). Operator bindings are parsed in `spark.models.bindings`. A `RolePlan` lists enable/flip steps in boot order. `scripts/role_plan.py` prints that plan as JSON (print is allowed only under `scripts/`). Bash bring-up and `ops/spark-role-bind.sh` consume the plan and call existing Spark admin HTTP. Core is unchanged.

**Tech Stack:** Python 3.12, pydantic, PyYAML `safe_load`, pytest (`uv run pytest` from `projects/spark`), existing Spark admin (`/admin/registry/scan`, `/admin/models/{digest}/enable`, `/admin/aliases/{alias}/flip`).

**Spec:** `docs/superpowers/specs/2026-08-19-model-role-plugin-sku-pack-design.md`  
**Out of this plan:** Slice B (SKU pack export/import, `packs/*.yaml`). Do not start Slice B here.

## Global Constraints

- No model family names (`gemma`, `bge-m3`, `qwen`, …) in `projects/spark/src/` — `tests/architecture/test_no_model_specific_logic.py` must stay green.
- `yaml.safe_load` in src today exists only in `spark.models.manifest`; bindings parse must use `safe_load` only (never `yaml.load`) and may live in `spark.models.bindings`.
- `spark.models` must not import `httpx` / FastAPI (import-linter: HTTP is gateway-only). Bind HTTP stays in bash.
- No `print` in `src/spark` (ruff T20). JSON stdout belongs in `projects/spark/scripts/`.
- Core keeps `SHINRAI_GENIUS_MODEL=shinrai-genius`. Do not add Core model-name env vars.
- Do not start Qwen `:8009` or Gemma 12B `:8005`. Do not raise `max_llm_residents` above 1.
- Fail closed: missing required role, capability mismatch, enable failure → no alias flip and no bindings write.
- Genius always publishes **both** aliases `genius` and `shinrai-genius` to the same digest.

---

### Task 1: Role catalog and capability gate

**Files:**
- Create: `projects/spark/src/spark/models/roles.py`
- Test: `projects/spark/tests/unit/test_models_roles.py`

**Interfaces:**
- Consumes: `ModelManifest`, `RunnerKind`, `Feature`, `Modality`, `Outcome` / `Ok` / `Err`
- Produces:
  - `class ProductRole(StrEnum)` with members `genius`, `embed`, `rerank`, `fastlane`, `vision`
  - `def aliases_for(role: ProductRole) -> tuple[str, ...]`
  - `BOOT_ORDER: tuple[ProductRole, ...]` = `(embed, rerank, genius, vision, fastlane)`
  - `def required_roles(sku: str) -> tuple[ProductRole, ...]`
  - `class RoleFitError` frozen dataclass: `role: ProductRole`, `code: str`, `detail: str`
  - `def role_fits(role: ProductRole, manifest: ModelManifest) -> Outcome[None, RoleFitError]`

- [ ] **Step 1: Write the failing tests**

Create `projects/spark/tests/unit/test_models_roles.py`:

```python
from spark.common.result import is_err, is_ok, unwrap
from spark.models.manifest import ManifestParser
from spark.models.roles import ProductRole, aliases_for, required_roles, role_fits
from tests.fixtures import manifests

PARSER = ManifestParser()


def _genius_bytes() -> bytes:
    return manifests.VALID_MANIFEST.replace('runner: "null"', "runner: llamacpp").encode()


def test_genius_publishes_both_product_aliases() -> None:
    assert aliases_for(ProductRole.GENIUS) == ("genius", "shinrai-genius")
    assert aliases_for(ProductRole.EMBED) == ("embed",)
    assert aliases_for(ProductRole.RERANK) == ("rerank",)
    assert aliases_for(ProductRole.VISION) == ("factory-vlm",)
    assert aliases_for(ProductRole.FASTLANE) == ("shinrai-fast",)


def test_corporate_required_roles_are_embed_rerank_genius() -> None:
    assert required_roles("corporate") == (
        ProductRole.EMBED,
        ProductRole.RERANK,
        ProductRole.GENIUS,
    )
    assert required_roles("education") == required_roles("corporate")
    assert ProductRole.VISION in required_roles("factory")


def test_llamacpp_chat_tools_ja_en_fits_genius() -> None:
    manifest = unwrap(PARSER.parse(_genius_bytes()))
    assert is_ok(role_fits(ProductRole.GENIUS, manifest))


def test_genius_without_tools_is_refused() -> None:
    raw = manifests.VALID_MANIFEST.replace('runner: "null"', "runner: llamacpp")
    raw = raw.replace("features: [chat, tools, json_mode, streaming]", "features: [chat]")
    manifest = unwrap(PARSER.parse(raw.encode()))
    outcome = role_fits(ProductRole.GENIUS, manifest)
    assert is_err(outcome)
    assert outcome.error.code == "missing_feature"


def test_embedding_manifest_cannot_bind_genius() -> None:
    manifest = unwrap(PARSER.parse(manifests.embedding_bytes()))
    outcome = role_fits(ProductRole.GENIUS, manifest)
    assert is_err(outcome)
    assert outcome.error.code == "wrong_runner"


def test_genius_shaped_manifest_cannot_bind_embed() -> None:
    manifest = unwrap(PARSER.parse(_genius_bytes()))
    outcome = role_fits(ProductRole.EMBED, manifest)
    assert is_err(outcome)
    assert outcome.error.code == "wrong_runner"


def test_embedding_manifest_fits_embed() -> None:
    manifest = unwrap(PARSER.parse(manifests.embedding_bytes()))
    assert is_ok(role_fits(ProductRole.EMBED, manifest))


def test_rerank_manifest_fits_rerank() -> None:
    manifest = unwrap(PARSER.parse(manifests.rerank_bytes()))
    assert is_ok(role_fits(ProductRole.RERANK, manifest))
```

- [ ] **Step 2: Run tests to verify they fail**

Run (from `projects/spark`):

```bash
uv run pytest tests/unit/test_models_roles.py -v
```

Expected: FAIL with `ModuleNotFoundError: No module named 'spark.models.roles'` (or `ImportError`).

- [ ] **Step 3: Write `roles.py`**

Create `projects/spark/src/spark/models/roles.py`:

```python
"""Product roles: frozen slots a plugin may fill.

The runtime still does not know any model family. A role is a capability predicate
plus the gateway alias names Core already calls. Binding a plugin is
``role_fits`` then an admin flip of ``aliases_for(role)``.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import Final

from spark.common.result import Err, Ok, Outcome
from spark.interfaces.runner import Feature, Modality
from spark.models.manifest import ModelManifest, RunnerKind

COMPONENT: Final = "models.roles"


class ProductRole(StrEnum):
    GENIUS = "genius"
    EMBED = "embed"
    RERANK = "rerank"
    FASTLANE = "fastlane"
    VISION = "vision"


BOOT_ORDER: Final[tuple[ProductRole, ...]] = (
    ProductRole.EMBED,
    ProductRole.RERANK,
    ProductRole.GENIUS,
    ProductRole.VISION,
    ProductRole.FASTLANE,
)

_SKU_REQUIRED: Final[dict[str, tuple[ProductRole, ...]]] = {
    "corporate": (ProductRole.EMBED, ProductRole.RERANK, ProductRole.GENIUS),
    "education": (ProductRole.EMBED, ProductRole.RERANK, ProductRole.GENIUS),
    "factory": (
        ProductRole.EMBED,
        ProductRole.RERANK,
        ProductRole.GENIUS,
        ProductRole.VISION,
    ),
}

_GENIUS_RUNNERS: Final[frozenset[RunnerKind]] = frozenset(
    {RunnerKind.LLAMACPP, RunnerKind.VLLM}
)


@dataclass(frozen=True, slots=True)
class RoleFitError:
    role: ProductRole
    code: str
    detail: str


def aliases_for(role: ProductRole) -> tuple[str, ...]:
    if role is ProductRole.GENIUS:
        return ("genius", "shinrai-genius")
    if role is ProductRole.EMBED:
        return ("embed",)
    if role is ProductRole.RERANK:
        return ("rerank",)
    if role is ProductRole.FASTLANE:
        return ("shinrai-fast",)
    if role is ProductRole.VISION:
        return ("factory-vlm",)
    raise RuntimeError(f"unhandled role {role}")


def required_roles(sku: str) -> tuple[ProductRole, ...]:
    try:
        return _SKU_REQUIRED[sku]
    except KeyError:
        raise ValueError(f"unknown sku: {sku}") from None


def role_fits(role: ProductRole, manifest: ModelManifest) -> Outcome[None, RoleFitError]:
    langs = frozenset(manifest.capabilities.languages)
    feats = frozenset(manifest.capabilities.features)
    mods = frozenset(manifest.capabilities.modalities)
    runner = manifest.runtime.runner

    if role is ProductRole.GENIUS:
        if runner not in _GENIUS_RUNNERS:
            return Err(
                RoleFitError(role, "wrong_runner", f"genius requires llamacpp|vllm, got {runner}")
            )
        for need in (Feature.CHAT, Feature.TOOLS):
            if need not in feats:
                return Err(RoleFitError(role, "missing_feature", need.value))
        for lang in ("ja", "en"):
            if lang not in langs:
                return Err(RoleFitError(role, "missing_language", lang))
        return Ok(None)

    if role is ProductRole.EMBED:
        if runner is not RunnerKind.EMBEDDINGS:
            return Err(
                RoleFitError(role, "wrong_runner", f"embed requires embeddings, got {runner}")
            )
        if Modality.EMBEDDING not in mods:
            return Err(RoleFitError(role, "missing_modality", "embedding"))
        return Ok(None)

    if role is ProductRole.RERANK:
        if runner is not RunnerKind.RERANK:
            return Err(RoleFitError(role, "wrong_runner", f"rerank requires rerank, got {runner}"))
        if Modality.RERANK not in mods:
            return Err(RoleFitError(role, "missing_modality", "rerank"))
        return Ok(None)

    if role is ProductRole.VISION:
        if Modality.VISION not in mods:
            return Err(RoleFitError(role, "missing_modality", "vision"))
        return Ok(None)

    if role is ProductRole.FASTLANE:
        if runner not in _GENIUS_RUNNERS:
            return Err(
                RoleFitError(
                    role, "wrong_runner", f"fastlane requires llamacpp|vllm, got {runner}"
                )
            )
        if Feature.CHAT not in feats:
            return Err(RoleFitError(role, "missing_feature", Feature.CHAT.value))
        return Ok(None)

    return Err(RoleFitError(role, "unknown_role", role.value))
```

Check `tests/fixtures/manifests.py` exports `rerank_bytes`. If the helper has another name, use that name in the test.

- [ ] **Step 4: Run tests to verify they pass**

```bash
uv run pytest tests/unit/test_models_roles.py tests/architecture/test_no_model_specific_logic.py -v
```

Expected: all PASS. `roles.py` must not contain `gemma`, `bge-m3`, or `qwen`.

- [ ] **Step 5: Commit** (skip if the user forbade commits)

```bash
git add projects/spark/src/spark/models/roles.py projects/spark/tests/unit/test_models_roles.py
git commit -m "feat(spark): product role catalog and capability gate"
```

---

### Task 2: Parse `bindings.yaml`

**Files:**
- Create: `projects/spark/src/spark/models/bindings.py`
- Test: `projects/spark/tests/unit/test_models_bindings.py`

**Interfaces:**
- Consumes: `ProductRole`, `required_roles`, `aliases_for`, `BOOT_ORDER`
- Produces:
  - `class BindingsError` frozen: `code: str`, `detail: str`
  - `class RoleBindings` frozen: `sku: str`, `roles: dict[ProductRole, str]` (plugin directory name)
  - `def parse_bindings(raw: bytes) -> Outcome[RoleBindings, BindingsError]`
  - `API_VERSION = "shinrai.bindings/v1"`, `KIND = "RoleBindings"`

- [ ] **Step 1: Write the failing tests**

Create `projects/spark/tests/unit/test_models_bindings.py`:

```python
from spark.common.result import is_err, is_ok, unwrap
from spark.models.bindings import parse_bindings
from spark.models.roles import ProductRole

VALID = b"""
apiVersion: shinrai.bindings/v1
kind: RoleBindings
sku: corporate
roles:
  genius: plugin-genius
  embed: plugin-embed
  rerank: plugin-rerank
"""


def test_parses_corporate_bindings() -> None:
    bindings = unwrap(parse_bindings(VALID))
    assert bindings.sku == "corporate"
    assert bindings.roles[ProductRole.GENIUS] == "plugin-genius"
    assert bindings.roles[ProductRole.EMBED] == "plugin-embed"


def test_unknown_role_key_is_refused() -> None:
    raw = VALID.replace(b"rerank: plugin-rerank", b"rerank: plugin-rerank\n  wizard: nope")
    outcome = parse_bindings(raw)
    assert is_err(outcome)
    assert outcome.error.code == "unknown_role"


def test_unknown_sku_is_refused() -> None:
    outcome = parse_bindings(VALID.replace(b"sku: corporate", b"sku: hobby"))
    assert is_err(outcome)
    assert outcome.error.code == "unknown_sku"


def test_corporate_missing_genius_is_refused() -> None:
    raw = b"""
apiVersion: shinrai.bindings/v1
kind: RoleBindings
sku: corporate
roles:
  embed: plugin-embed
  rerank: plugin-rerank
"""
    outcome = parse_bindings(raw)
    assert is_err(outcome)
    assert outcome.error.code == "missing_required_role"


def test_factory_missing_vision_is_refused() -> None:
    raw = b"""
apiVersion: shinrai.bindings/v1
kind: RoleBindings
sku: factory
roles:
  genius: plugin-genius
  embed: plugin-embed
  rerank: plugin-rerank
"""
    outcome = parse_bindings(raw)
    assert is_err(outcome)
    assert outcome.error.code == "missing_required_role"


def test_wrong_kind_is_refused() -> None:
    outcome = parse_bindings(VALID.replace(b"kind: RoleBindings", b"kind: ModelPlugin"))
    assert is_err(outcome)
    assert outcome.error.code == "unsupported_kind"


def test_not_yaml_is_refused() -> None:
    outcome = parse_bindings(b"::::")
    assert is_err(outcome)
    assert outcome.error.code in {"not_yaml", "not_a_mapping"}
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
uv run pytest tests/unit/test_models_bindings.py -v
```

Expected: FAIL importing `spark.models.bindings`.

- [ ] **Step 3: Write `bindings.py`**

Create `projects/spark/src/spark/models/bindings.py`. Use `yaml.safe_load` only. Unknown YAML keys on the document (`extra=forbid` via manual check — do not accept `foo:` at the top level). Role map keys must be `ProductRole` values. After parse, every `required_roles(sku)` member must be present.

```python
"""Durable role → plugin pointer. Alias table is in-memory; this file is restart truth."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Final

import yaml
from yaml import YAMLError

from spark.common.result import Err, Ok, Outcome
from spark.models.roles import ProductRole, required_roles

API_VERSION: Final = "shinrai.bindings/v1"
KIND: Final = "RoleBindings"
MAX_BYTES: Final = 64 * 1024


@dataclass(frozen=True, slots=True)
class BindingsError:
    code: str
    detail: str


@dataclass(frozen=True, slots=True)
class RoleBindings:
    sku: str
    roles: dict[ProductRole, str]


def parse_bindings(raw: bytes) -> Outcome[RoleBindings, BindingsError]:
    if len(raw) > MAX_BYTES:
        return Err(BindingsError("too_large", f"{len(raw)} bytes"))
    try:
        document = yaml.safe_load(raw)
    except (YAMLError, UnicodeDecodeError):
        return Err(BindingsError("not_yaml", "safe_load failed"))
    if not isinstance(document, dict):
        return Err(BindingsError("not_a_mapping", type(document).__name__))
    allowed = {"apiVersion", "kind", "sku", "roles"}
    extra = set(document) - allowed
    if extra:
        return Err(BindingsError("unknown_field", ",".join(sorted(extra))))
    if document.get("apiVersion") != API_VERSION:
        return Err(BindingsError("unsupported_api_version", str(document.get("apiVersion"))))
    if document.get("kind") != KIND:
        return Err(BindingsError("unsupported_kind", str(document.get("kind"))))
    sku = document.get("sku")
    if not isinstance(sku, str):
        return Err(BindingsError("unknown_sku", repr(sku)))
    try:
        need = required_roles(sku)
    except ValueError:
        return Err(BindingsError("unknown_sku", sku))
    roles_raw = document.get("roles")
    if not isinstance(roles_raw, dict):
        return Err(BindingsError("roles_not_a_mapping", type(roles_raw).__name__))
    roles: dict[ProductRole, str] = {}
    for key, value in roles_raw.items():
        if not isinstance(key, str) or not isinstance(value, str) or not value:
            return Err(BindingsError("invalid_role_entry", f"{key!r}={value!r}"))
        try:
            role = ProductRole(key)
        except ValueError:
            return Err(BindingsError("unknown_role", key))
        roles[role] = value
    for role in need:
        if role not in roles:
            return Err(BindingsError("missing_required_role", role.value))
    return Ok(RoleBindings(sku=sku, roles=roles))
```

Also add `def bindings_to_yaml(bindings: RoleBindings) -> str` that dumps the same schema (used by Task 6 to rewrite the file). Include it in this task so Task 6 does not invent a second serializer:

```python
def bindings_to_yaml(bindings: RoleBindings) -> str:
    roles = {role.value: plugin for role, plugin in bindings.roles.items()}
    document = {
        "apiVersion": API_VERSION,
        "kind": KIND,
        "sku": bindings.sku,
        "roles": roles,
    }
    dumped: str = yaml.safe_dump(document, sort_keys=False, allow_unicode=True)
    return dumped
```

Add a round-trip test: `unwrap(parse_bindings(bindings_to_yaml(unwrap(parse_bindings(VALID))).encode())).roles == ...`

Update the PyYAML comment in `projects/spark/pyproject.toml` (the paragraph that says the import is confined to `models.manifest`) to also name `models.bindings`.

- [ ] **Step 4: Run tests**

```bash
uv run pytest tests/unit/test_models_bindings.py tests/unit/test_models_roles.py -v
```

Expected: PASS.

- [ ] **Step 5: Commit** (skip if forbidden)

```bash
git add projects/spark/src/spark/models/bindings.py projects/spark/tests/unit/test_models_bindings.py projects/spark/pyproject.toml
git commit -m "feat(spark): parse durable role bindings yaml"
```

---

### Task 3: Build the enable/flip plan from a registry directory

**Files:**
- Modify: `projects/spark/src/spark/models/bindings.py` (add `build_role_plan`)
- Test: `projects/spark/tests/unit/test_models_role_plan.py`
- Create: `projects/spark/scripts/role_plan.py`

**Interfaces:**
- Consumes: `parse_bindings`, `role_fits`, `aliases_for`, `BOOT_ORDER`, `ManifestParser.parse`, `compute_digest`
- Produces:
  - `class RolePlanStep` frozen: `role: ProductRole`, `plugin: str`, `aliases: tuple[str, ...]`, `digest: str`, `manifest_path: str`
  - `class RolePlan` frozen: `sku: str`, `steps: tuple[RolePlanStep, ...]`
  - `def build_role_plan(raw: bytes, registry_root: Path) -> Outcome[RolePlan, BindingsError]`
  - `def role_plan_to_json(plan: RolePlan) -> dict[str, Any]`

- [ ] **Step 1: Write the failing tests**

Create `projects/spark/tests/unit/test_models_role_plan.py` using `tmp_path`. Write three plugin dirs (`plugin-genius`, `plugin-embed`, `plugin-rerank`) each with `model.yaml` bytes from Task 1 helpers (genius = VALID_MANIFEST with llamacpp runner; embed = `embedding_bytes()` with `metadata.name` changed to `plugin-embed`; same for rerank). Easiest path: write files whose `metadata.name` equals the directory name. Use `manifests.embedding_bytes().replace(b"name: shinrai-embed", b"name: plugin-embed")` (confirm the fixture name string).

```python
from pathlib import Path

from spark.common.result import is_err, unwrap
from spark.models.bindings import build_role_plan
from spark.models.roles import ProductRole
from tests.fixtures import manifests

BINDINGS = b"""
apiVersion: shinrai.bindings/v1
kind: RoleBindings
sku: corporate
roles:
  genius: plugin-genius
  embed: plugin-embed
  rerank: plugin-rerank
"""


def _write_plugin(root: Path, name: str, raw: bytes) -> None:
    directory = root / name
    directory.mkdir()
    (directory / "model.yaml").write_bytes(raw)


def test_plan_orders_embed_rerank_then_genius(tmp_path: Path) -> None:
    genius = manifests.VALID_MANIFEST.replace('runner: "null"', "runner: llamacpp")
    genius = genius.replace("name: shinrai-genius-26b", "name: plugin-genius")
    embed = manifests.EMBEDDING_MANIFEST.replace("name: shinrai-embed", "name: plugin-embed")
    rerank = manifests.RERANK_MANIFEST.replace("name: shinrai-rerank", "name: plugin-rerank")
    _write_plugin(tmp_path, "plugin-genius", genius.encode())
    _write_plugin(tmp_path, "plugin-embed", embed.encode())
    _write_plugin(tmp_path, "plugin-rerank", rerank.encode())
    plan = unwrap(build_role_plan(BINDINGS, tmp_path))
    assert [s.role for s in plan.steps] == [
        ProductRole.EMBED,
        ProductRole.RERANK,
        ProductRole.GENIUS,
    ]
    assert plan.steps[2].aliases == ("genius", "shinrai-genius")
    assert plan.steps[0].digest.startswith("sha256:")


def test_missing_plugin_dir_fails(tmp_path: Path) -> None:
    outcome = build_role_plan(BINDINGS, tmp_path)
    assert is_err(outcome)
    assert outcome.error.code == "plugin_missing"


def test_name_mismatch_fails(tmp_path: Path) -> None:
    genius = manifests.VALID_MANIFEST.replace('runner: "null"', "runner: llamacpp")
    embed = manifests.EMBEDDING_MANIFEST.replace("name: shinrai-embed", "name: plugin-embed")
    rerank = manifests.RERANK_MANIFEST.replace("name: shinrai-rerank", "name: plugin-rerank")
    _write_plugin(tmp_path, "plugin-genius", genius.encode())  # metadata.name still shinrai-genius-26b
    _write_plugin(tmp_path, "plugin-embed", embed.encode())
    _write_plugin(tmp_path, "plugin-rerank", rerank.encode())
    outcome = build_role_plan(BINDINGS, tmp_path)
    assert is_err(outcome)
    assert outcome.error.code == "name_mismatch"


def test_capability_mismatch_fails_before_digest_use(tmp_path: Path) -> None:
    # embed plugin placed in the genius slot
    embed = manifests.EMBEDDING_MANIFEST.replace("name: shinrai-embed", "name: plugin-genius")
    embed2 = manifests.EMBEDDING_MANIFEST.replace("name: shinrai-embed", "name: plugin-embed")
    rerank = manifests.RERANK_MANIFEST.replace("name: shinrai-rerank", "name: plugin-rerank")
    _write_plugin(tmp_path, "plugin-genius", embed.encode())
    _write_plugin(tmp_path, "plugin-embed", embed2.encode())
    _write_plugin(tmp_path, "plugin-rerank", rerank.encode())
    outcome = build_role_plan(BINDINGS, tmp_path)
    assert is_err(outcome)
    assert outcome.error.code == "role_unfit"
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
uv run pytest tests/unit/test_models_role_plan.py -v
```

Expected: FAIL `build_role_plan` not defined.

- [ ] **Step 3: Implement `build_role_plan` + JSON helper + script**

In `bindings.py`:

```python
from pathlib import Path

from spark.models.manifest import ManifestParser
from spark.models.registry import compute_digest
from spark.models.roles import BOOT_ORDER, aliases_for, role_fits

PARSER = ManifestParser()


@dataclass(frozen=True, slots=True)
class RolePlanStep:
    role: ProductRole
    plugin: str
    aliases: tuple[str, ...]
    digest: str
    manifest_path: str


@dataclass(frozen=True, slots=True)
class RolePlan:
    sku: str
    steps: tuple[RolePlanStep, ...]


def build_role_plan(raw: bytes, registry_root: Path) -> Outcome[RolePlan, BindingsError]:
    parsed = parse_bindings(raw)
    if isinstance(parsed, Err):
        return parsed
    bindings = parsed.value
    steps: list[RolePlanStep] = []
    for role in BOOT_ORDER:
        plugin = bindings.roles.get(role)
        if plugin is None:
            continue
        directory = registry_root / plugin
        manifest_path = directory / "model.yaml"
        if not manifest_path.is_file():
            return Err(BindingsError("plugin_missing", str(manifest_path)))
        file_bytes = manifest_path.read_bytes()
        manifest_outcome = PARSER.parse(file_bytes)
        if isinstance(manifest_outcome, Err):
            return Err(BindingsError("manifest_invalid", manifest_outcome.error.code))
        manifest = manifest_outcome.value
        if manifest.metadata.name != plugin:
            return Err(
                BindingsError(
                    "name_mismatch",
                    f"{plugin} != {manifest.metadata.name}",
                )
            )
        fit = role_fits(role, manifest)
        if isinstance(fit, Err):
            return Err(BindingsError("role_unfit", f"{role.value}:{fit.error.code}"))
        steps.append(
            RolePlanStep(
                role=role,
                plugin=plugin,
                aliases=aliases_for(role),
                digest=str(compute_digest(file_bytes)),
                manifest_path=str(manifest_path),
            )
        )
    return Ok(RolePlan(sku=bindings.sku, steps=tuple(steps)))


def role_plan_to_json(plan: RolePlan) -> dict[str, Any]:
    return {
        "sku": plan.sku,
        "steps": [
            {
                "role": step.role.value,
                "plugin": step.plugin,
                "aliases": list(step.aliases),
                "digest": step.digest,
                "manifest_path": step.manifest_path,
            }
            for step in plan.steps
        ],
    }
```

Fix `Err` usage: `spark.common.result.Err` vs isinstance. Follow existing `is_err` style from Task 1.

Create `projects/spark/scripts/role_plan.py`:

```python
#!/usr/bin/env python3
"""Print the enable/flip plan for bindings.yaml + a plugin registry directory."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from spark.common.result import is_err
from spark.models.bindings import build_role_plan, role_plan_to_json


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--bindings", type=Path, required=True)
    parser.add_argument("--registry", type=Path, required=True)
    args = parser.parse_args()
    raw = args.bindings.read_bytes()
    outcome = build_role_plan(raw, args.registry)
    if is_err(outcome):
        sys.stderr.write(f"{outcome.error.code}: {outcome.error.detail}\n")
        return 2
    json.dump(role_plan_to_json(outcome.value), sys.stdout)
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
```

- [ ] **Step 4: Run tests**

```bash
uv run pytest tests/unit/test_models_role_plan.py tests/unit/test_models_bindings.py tests/unit/test_models_roles.py tests/architecture/test_no_model_specific_logic.py -v
```

Expected: PASS.

- [ ] **Step 5: Commit** (skip if forbidden)

```bash
git add projects/spark/src/spark/models/bindings.py projects/spark/tests/unit/test_models_role_plan.py projects/spark/scripts/role_plan.py
git commit -m "feat(spark): build role enable/flip plan from bindings"
```

---

### Task 4: Default Corporate `bindings.yaml` + shipped-manifest fit

**Files:**
- Create: `deploy/model-plane/bindings.yaml`
- Modify: `projects/spark/tests/unit/test_shipped_manifests.py` (add role-fit tests at end)
- Test: `projects/spark/tests/unit/test_default_bindings_plan.py`

**Interfaces:**
- Consumes: `build_role_plan`, `role_fits`, shipped `models/*/model.yaml`
- Produces: repo default bindings for sku `corporate`

- [ ] **Step 1: Write failing tests**

Add to `test_shipped_manifests.py` (tests may name plugin directories):

```python
from spark.models.roles import ProductRole, role_fits

def test_shipped_genius_fits_genius_role() -> None:
    manifest = unwrap(_parse_named(GENIUS))
    assert is_ok(role_fits(ProductRole.GENIUS, manifest))


def test_shipped_embed_fits_embed_role() -> None:
    manifest = unwrap(_parse_named(EMBED))
    assert is_ok(role_fits(ProductRole.EMBED, manifest))


def test_shipped_rerank_fits_rerank_role() -> None:
    manifest = unwrap(_parse_named(RERANK))
    assert is_ok(role_fits(ProductRole.RERANK, manifest))


def test_shipped_factory_vlm_does_not_fit_genius() -> None:
    from spark.models.roles import ProductRole, role_fits
    manifest = unwrap(_parse_named("qwen35-9b-vision"))
    outcome = role_fits(ProductRole.GENIUS, manifest)
    assert is_err(outcome)
```

Reuse existing `_parse_named` if present; otherwise `PARSER.parse((MODELS_DIR / name / "model.yaml").read_bytes())`. Confirm `EMBED` / `RERANK` constants already exist in that file (`bge-m3`, `bge-reranker-v2-m3`).

Create `projects/spark/tests/unit/test_default_bindings_plan.py`:

```python
from pathlib import Path

from spark.common.result import is_ok, unwrap
from spark.models.bindings import build_role_plan
from spark.models.roles import ProductRole

REPO = Path(__file__).resolve().parents[4]
BINDINGS = REPO / "deploy" / "model-plane" / "bindings.yaml"
REGISTRY = Path(__file__).resolve().parents[2] / "models"


def test_repo_corporate_bindings_plan_against_shipped_plugins() -> None:
    assert BINDINGS.is_file()
    plan = unwrap(build_role_plan(BINDINGS.read_bytes(), REGISTRY))
    assert plan.sku == "corporate"
    roles = [s.role for s in plan.steps]
    assert roles == [ProductRole.EMBED, ProductRole.RERANK, ProductRole.GENIUS]
    assert plan.steps[2].aliases == ("genius", "shinrai-genius")
```

`parents[4]` must be the git root (`SHINRAI`). From `projects/spark/tests/unit/file.py`: unit→tests→spark→projects→repo = parents[4]. If a trial run points at the wrong directory, fix the index; do not guess in production — print `REPO` once if the test fails.

- [ ] **Step 2: Run tests to verify they fail**

```bash
uv run pytest tests/unit/test_default_bindings_plan.py tests/unit/test_shipped_manifests.py -k role -v
```

Expected: FAIL missing `deploy/model-plane/bindings.yaml` and/or missing `role_fits` imports in shipped tests.

- [ ] **Step 3: Add default bindings**

Create `deploy/model-plane/bindings.yaml`:

```yaml
apiVersion: shinrai.bindings/v1
kind: RoleBindings
sku: corporate
roles:
  genius: gemma-4-26b-a4b-qat
  embed: bge-m3
  rerank: bge-reranker-v2-m3
```

Wire the shipped-manifest tests. Do not put those plugin names in `src/`.

- [ ] **Step 4: Run tests**

```bash
uv run pytest tests/unit/test_default_bindings_plan.py tests/unit/test_shipped_manifests.py tests/unit/test_models_role_plan.py -v
```

Expected: PASS. If Qwen lacks `tools`, genius unfit assertion passes. If a shipped genius manifest is missing `tools` or `ja`, stop and report — do not weaken the gate.

- [ ] **Step 5: Commit** (skip if forbidden)

```bash
git add deploy/model-plane/bindings.yaml projects/spark/tests/unit/test_default_bindings_plan.py projects/spark/tests/unit/test_shipped_manifests.py
git commit -m "feat: default corporate role bindings for Spark plugins"
```

---

### Task 5: Bring-up reads the plan (no hardcoded plugin folders)

**Files:**
- Modify: `ops/h200-spark-b1-bringup.sh`
- Modify: `ops/h200-spark-reenable-aliases.sh`
- Test: `projects/spark/tests/architecture/test_bringup_bindings.py`

**Interfaces:**
- Consumes: `scripts/role_plan.py` JSON `{steps:[{aliases, digest, role}]}`
- Produces: enable then flip **every** alias in each step; genius gets two flips

- [ ] **Step 1: Write the failing architecture test**

Create `projects/spark/tests/architecture/test_bringup_bindings.py`:

```python
from pathlib import Path

REPO = Path(__file__).resolve().parents[4]
BRINGUP = REPO / "ops" / "h200-spark-b1-bringup.sh"
REENABLE = REPO / "ops" / "h200-spark-reenable-aliases.sh"
FORBIDDEN = ("bge-m3", "bge-reranker-v2-m3", "gemma-4-26b-a4b-qat")


def test_b1_bringup_has_no_hardcoded_plugin_directories() -> None:
    text = BRINGUP.read_text(encoding="utf-8")
    for name in FORBIDDEN:
        assert name not in text, name
    assert "role_plan.py" in text
    assert "SHINRAI_MODEL_BINDINGS" in text


def test_reenable_script_has_no_hardcoded_plugin_directories() -> None:
    text = REENABLE.read_text(encoding="utf-8")
    for name in FORBIDDEN:
        assert name not in text, name
    assert "role_plan.py" in text
```

These names in the **test** file are allowed.

- [ ] **Step 2: Run test to verify it fails**

```bash
uv run pytest tests/architecture/test_bringup_bindings.py -v
```

Expected: FAIL because bring-up still contains `models/bge-m3/model.yaml`.

- [ ] **Step 3: Rewrite bring-up enable/flip tail**

In `ops/h200-spark-b1-bringup.sh`, **delete** the three hardcoded lines:

```bash
enable_and_flip embed "$(digest_of models/bge-m3/model.yaml)" 300
enable_and_flip rerank "$(digest_of models/bge-reranker-v2-m3/model.yaml)" 300
enable_and_flip genius "$(digest_of models/gemma-4-26b-a4b-qat/model.yaml)" 1200
```

Keep `enable_and_flip` as a function of `(alias, digest, timeout)`. After Spark is live, add:

```bash
REPO_ROOT="$(cd "$SPARK_ROOT/../.." && pwd)"
BINDINGS="${SHINRAI_MODEL_BINDINGS:-$REPO_ROOT/deploy/model-plane/bindings.yaml}"
[[ -f "$BINDINGS" ]] || { echo "ERROR: bindings missing: $BINDINGS"; exit 1; }
PLAN_JSON="$(
  cd "$SPARK_ROOT"
  uv run python scripts/role_plan.py --bindings "$BINDINGS" --registry "$SPARK_ROOT/models"
)" || { echo "ERROR: role plan failed"; exit 1; }
python3 - <<'PY' "$PLAN_JSON"
import json, sys
plan = json.loads(sys.argv[1])
for step in plan["steps"]:
    timeout = 1200 if step["role"] == "genius" else 300
    print(step["role"], timeout, step["digest"], ",".join(step["aliases"]))
PY
```

Do **not** leave plugin directory names in the shell file. Loop in bash with `python3 -c` emitting `alias digest timeout` lines (one alias per line):

```bash
while read -r alias digest timeout; do
  [[ -n "$alias" ]] || continue
  enable_and_flip "$alias" "$digest" "$timeout" || exit 1
done < <(python3 -c '
import json, os, sys
plan = json.loads(os.environ["SPARK_ROLE_PLAN"])
for step in plan["steps"]:
    timeout = "1200" if step["role"] == "genius" else "300"
    for alias in step["aliases"]:
        print(alias, step["digest"], timeout)
')
```

Export `SPARK_ROLE_PLAN="$PLAN_JSON"` before the loop. If `uv` is missing on H200, call `"$SPARK_ROOT/.venv/bin/python" scripts/role_plan.py` instead of `uv run` (prefer `.venv` if it exists, else `uv run`).

Apply the same plan loop to `ops/h200-spark-reenable-aliases.sh`, deleting its hardcoded `digest_of "$SPARK_ROOT/models/bge-m3/model.yaml"` lines.

- [ ] **Step 4: Run architecture test**

```bash
uv run pytest tests/architecture/test_bringup_bindings.py tests/unit/test_default_bindings_plan.py -v
```

Expected: PASS.

- [ ] **Step 5: Commit** (skip if forbidden)

```bash
git add ops/h200-spark-b1-bringup.sh ops/h200-spark-reenable-aliases.sh projects/spark/tests/architecture/test_bringup_bindings.py
git commit -m "fix(ops): Spark bring-up binds roles from bindings.yaml"
```

---

### Task 6: `spark role bind` / `spark role status` wrapper

**Files:**
- Create: `ops/spark-role-bind.sh`
- Create: `projects/spark/scripts/role_bind_write.py`
- Modify: `projects/spark/src/spark/models/bindings.py` (`with_role` helper)

**Interfaces:**
- Consumes: admin HTTP (same as bring-up), `parse_bindings`, `bindings_to_yaml`, `build_role_plan`
- Produces: exit 0 only after enable+all alias flips 200 **and** bindings file rewritten; `.bak` written first

- [ ] **Step 1: Write a failing unit test for `with_role`**

Add to `test_models_bindings.py`:

```python
from spark.models.bindings import parse_bindings, with_role, bindings_to_yaml
from spark.models.roles import ProductRole

def test_with_role_replaces_one_plugin() -> None:
    bindings = unwrap(parse_bindings(VALID))
    updated = with_role(bindings, ProductRole.GENIUS, "other-genius")
    assert updated.roles[ProductRole.GENIUS] == "other-genius"
    assert updated.roles[ProductRole.EMBED] == "plugin-embed"
    again = unwrap(parse_bindings(bindings_to_yaml(updated).encode()))
    assert again.roles[ProductRole.GENIUS] == "other-genius"
```

- [ ] **Step 2: Run to verify fail**

```bash
uv run pytest tests/unit/test_models_bindings.py::test_with_role_replaces_one_plugin -v
```

Expected: FAIL `with_role` missing.

- [ ] **Step 3: Implement `with_role` and the scripts**

```python
def with_role(bindings: RoleBindings, role: ProductRole, plugin: str) -> RoleBindings:
    roles = dict(bindings.roles)
    roles[role] = plugin
    return RoleBindings(sku=bindings.sku, roles=roles)
```

`projects/spark/scripts/role_bind_write.py`: argparse `--bindings` `--role` `--plugin`; read yaml; `with_role`; write `bindings.yaml.bak` then `bindings.yaml`. Exit 2 on parse error.

`ops/spark-role-bind.sh`:

```bash
#!/usr/bin/env bash
# spark role bind <role> <plugin>
# spark role status
set -euo pipefail
SPARK_ROOT="${SPARK_ROOT:-$HOME/ansh/shinrai/shinrai_new/projects/spark}"
REPO_ROOT="$(cd "$SPARK_ROOT/../.." && pwd)"
BINDINGS="${SHINRAI_MODEL_BINDINGS:-$REPO_ROOT/deploy/model-plane/bindings.yaml}"
GATEWAY="${SHINRAI_SPARK_BASE_URL:-http://127.0.0.1:8900}"
PY="${SPARK_ROOT}/.venv/bin/python"
[[ -x "$PY" ]] || PY="uv run python"

# AUTH_HDR same pattern as h200-spark-b1-bringup.sh (token file / SHINRAI_SPARK_TOKEN)

cmd="${1:-}"
case "$cmd" in
  status)
    "$PY" "$SPARK_ROOT/scripts/role_plan.py" --bindings "$BINDINGS" --registry "$SPARK_ROOT/models"
    ;;
  bind)
    role="${2:?role}"
    plugin="${3:?plugin}"
    tmp="$(mktemp)"
    python3 -c '
import pathlib, sys, yaml
p = pathlib.Path(sys.argv[1])
d = yaml.safe_load(p.read_text())
d["roles"][sys.argv[2]] = sys.argv[3]
pathlib.Path(sys.argv[4]).write_text(yaml.safe_dump(d, sort_keys=False))
' "$BINDINGS" "$role" "$plugin" "$tmp"
    PLAN="$("$PY" "$SPARK_ROOT/scripts/role_plan.py" --bindings "$tmp" --registry "$SPARK_ROOT/models")" || exit 2
    curl -sS "${AUTH_HDR[@]}" -X POST "$GATEWAY/admin/registry/scan" >/dev/null
    # enable+flip only the matching role's aliases from PLAN JSON
    # on any non-200 (except already_resident): rm tmp; exit 1; do not write bindings
    cp "$BINDINGS" "$BINDINGS.bak"
    "$PY" "$SPARK_ROOT/scripts/role_bind_write.py" --bindings "$BINDINGS" --role "$role" --plugin "$plugin"
    rm -f "$tmp"
    ;;
  *)
    echo "usage: $0 status | bind <role> <plugin>" >&2
    exit 2
    ;;
esac
```

Implement the bind path **without** putting plugin family names in the script. Reuse `enable_and_flip` logic copied from bring-up (alias+digest only). Filter PLAN steps where `step["role"] == "$role"`. If the filtered list is empty, exit 2 (role_plan would already have failed if bindings were invalid).

Capability failure: `role_plan.py` exits 2 **before** any curl — aliases unchanged, bindings unchanged.

- [ ] **Step 4: Run unit tests**

```bash
uv run pytest tests/unit/test_models_bindings.py tests/architecture/test_bringup_bindings.py tests/architecture/test_no_model_specific_logic.py -v
```

Expected: PASS. Optionally `bash -n ops/spark-role-bind.sh ops/h200-spark-b1-bringup.sh`.

- [ ] **Step 5: Commit** (skip if forbidden)

```bash
git add ops/spark-role-bind.sh projects/spark/scripts/role_bind_write.py projects/spark/src/spark/models/bindings.py projects/spark/tests/unit/test_models_bindings.py
git commit -m "feat(ops): spark role bind/status against bindings.yaml"
```

Live H200 proof is **operator-gated**, not CI: after a later Spark start, `bash ops/spark-role-bind.sh status` shows three steps; one `POST /v1/embed` and one chat via `shinrai-genius`. Do not start 12B/Qwen for that proof.

---

## Self-review (spec coverage)

| Spec requirement | Task |
|---|---|
| Role catalog + dual genius aliases | 1 |
| Capability gate (runner/features/languages/modalities) | 1 |
| `bindings.yaml` schema, unknown role/sku, missing required | 2 |
| Factory requires vision | 2 |
| Enable/flip plan, name mismatch, plugin missing, unfit | 3 |
| Default corporate bindings + shipped plugins fit | 4 |
| Qwen cannot fill genius | 4 |
| Bring-up has no hardcoded plugin dirs | 5 |
| Reenable script same | 5 |
| `spark role bind` / `status`; write after successful flip; `.bak` | 6 |
| Fail closed on plan/enable | 3, 6 |
| `test_no_model_specific_logic` | 1–6 |
| Slice B packs | **not in this plan** |
| Core env unchanged | global constraint |

No TBD/placeholder steps remain.
