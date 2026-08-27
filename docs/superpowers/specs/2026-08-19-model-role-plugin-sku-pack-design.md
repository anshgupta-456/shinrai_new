# Design: Model roles, plugins, and SKU packs

Date: 2026-08-19  
Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社  
Status: design approved in session; not implemented  
Approach: role catalog + Spark plugin bind, then SKU packs as a filter over roles (C, then 1)

## Decision

SHINRAI product code names **roles**. Spark loads **plugins**. A **SKU pack** copies only the plugins (and optional sidecars) that SKU needs.

Swap a model = drop a plugin + bind it to a role. Sell Corporate-only = export the Corporate pack. Core never names a GGUF, a plugin folder, or a raw engine port.

This is the missing middle layer. Spark already has `model.yaml` plugins and in-memory alias flips (`POST /admin/models/{digest}/enable`, `POST /admin/aliases/{alias}/flip`). Bring-up still hardcodes folders in `ops/h200-spark-b1-bringup.sh`. Product env still uses `SHINRAI_GENIUS_MODEL=shinrai-genius`. Transfer still can pull Factory vision/CAD weights because nothing filters by SKU.

## Non-goals (this spec)

- Live hot-swap under traffic, OCI plugin pull, cosign registry (GPU OS end state).
- Turning Unlimited-OCR or ASR into Spark plugins.
- Co-resident 26B+12B+E4B (`max_llm_residents > 1`) without a new OAD.
- Shipping weights to user laptops (forbidden; existing topology).
- Changing HMAC moat, Edu⟂Corp namespace walls, or bbox TRUST.

## Implementation order

1. **Slice A — roles + bind.** Frozen role catalog, `bindings.yaml`, capability gate, bring-up reads the binding file, `spark role bind`.
2. **Slice B — packs.** `pack.yaml` per SKU, `shinrai pack export/import` copies only listed plugin dirs.

Slice B must not start until Slice A boots Corporate from `bindings.yaml` with no hardcoded plugin names in bring-up.

---

## 1. Role catalog

A **role** is a frozen product slot. A **Spark alias** is what the gateway actually serves. For v1 they are 1:1 except genius, which publishes two aliases to the same digest (bring-up today flips `genius`; Core/Hermes already call `shinrai-genius`).

### v1 required roles (every SKU that runs RAG + assistant)

| Role | Spark aliases (both must resolve to the same digest) | Capability required | Default plugin |
|---|---|---|---|
| `genius` | `genius`, `shinrai-genius` | chat, tools, `ja`, `en` | `gemma-4-26b-a4b-qat` |
| `embed` | `embed` | embed | `bge-m3` |
| `rerank` | `rerank` | rerank | `bge-reranker-v2-m3` |

Genius may declare vision in its manifest (current 26B does). That does **not** fill the Factory `vision` role. One plugin fills one role.

### Declared, not in Slice A/B Corporate pack

| Role | Alias | When |
|---|---|---|
| `fastlane` | `shinrai-fast` | Optional. Unbound means genius covers fast-lane calls. Do not invent a Qwopus Spark resident. |
| `vision` | `factory-vlm` | Factory pack only. Default plugin `qwen35-9b-vision`. |
| `ocr` | sidecar, not a Spark alias | Unlimited-OCR process/container. Optional Corporate add-on. |
| `asr` | sidecar, not a Spark alias | Whisper sidecar `:8211`. Optional Corporate add-on (meetings). |

Adding a new **role** is a product contract change (this spec + Core). Adding a new **plugin** for an existing role is not.

Product env stays:

- `SHINRAI_GENIUS_MODEL=shinrai-genius`
- GBrain / Spark embed+rerank request `model: embed` / `model: rerank`

No new Core model-name env vars for Slice A.

---

## 2. Plugin vs role vs pack

```text
plugin (Spark model.yaml + weights)
    └── bound to a role in bindings.yaml
            └── listed by a SKU pack
                    └── copied on export
```

- **Plugin** lives at `projects/spark/models/<metadata.name>/` with `model.yaml` and weights (symlink or file). Spark already refuses unknown manifest fields and unsigned plugins when `REQUIRE_SIGNATURES=true`.
- **Role binding** is the durable pointer the compute plane currently lacks (alias table is in-memory and dies on restart).
- **Pack** is a list of roles (+ optional sidecar names). It never lists a GGUF path.

A plugin may exist on disk and still be unused (Factory vision on a Corporate box). Unused plugins are not enabled and are not in the Corporate export.

---

## 3. Durable binding

Path on an appliance: `deploy/model-plane/bindings.yaml` (repo default) or `$SHINRAI_MODEL_BINDINGS` override.

```yaml
apiVersion: shinrai.bindings/v1
kind: RoleBindings
sku: corporate
roles:
  genius: gemma-4-26b-a4b-qat
  embed: bge-m3
  rerank: bge-reranker-v2-m3
```

Rules:

- Keys must be known roles. Unknown key → refuse boot.
- Values must be plugin directory names that exist under the Spark registry root after scan.
- `sku` must be one of `corporate`, `education`, `factory`.
- Genius binding implies **both** aliases `genius` and `shinrai-genius`.
- File is the restart source of truth. Admin flip without rewriting this file is a lab-only leak; Slice A `spark role bind` writes the file **after** a successful enable+flip.
- Compare-and-swap on Spark’s alias fence is unchanged. The file is updated only after flip HTTP 200.

---

## 4. Bind / swap flow

Operator (or pack import) never edits Core.

1. Stage plugin dir: `model.yaml` + weights under `projects/spark/models/<name>/`.
2. `POST /admin/registry/scan`.
3. Capability gate against the **target role** (below). Fail → stop; aliases unchanged.
4. `POST /admin/models/{digest}/enable` (digest = sha256 of that `model.yaml`, same as today’s bring-up). Fail or not `already_resident` → stop; aliases unchanged.
5. Flip every alias for that role to the digest.
6. Write `bindings.yaml` role key to the plugin name.
7. Smoke: `GET /v1/models` lists the aliases; one probe per role (chat ping / embed ping / rerank ping).

v1 CLI (thin wrapper over the existing admin API, not a second scheduler):

```text
spark role bind <role> <plugin-name>
spark role status
```

`spark role bind genius some-new-plugin` is the whole product-facing swap. Rollback:

```text
POST /admin/aliases/{alias}/rollback
```

then rewrite `bindings.yaml` to the plugin name of the restored digest (resolve via registry). If rollback has no previous version, restore from the last-good `bindings.yaml` copy written beside it (`bindings.yaml.bak`).

Boot (`ops/h200-spark-b1-bringup.sh` and any successor): **delete hardcoded** `enable_and_flip embed|rerank|genius` folder names. Loop `bindings.yaml` roles instead. Missing required role → exit non-zero, do not serve.

---

## 5. Capability gate

Evaluated from the plugin `model.yaml` **before** flip. A plugin that loads but cannot do the role must not take the alias.

| Role | Must have |
|---|---|
| `genius` | `runtime.runner` is `llamacpp` or `vllm`; `capabilities.features` includes `chat` and `tools`; `capabilities.languages` includes `ja` and `en` |
| `embed` | `runtime.runner` is `embeddings`; `capabilities.modalities` includes `embedding` |
| `rerank` | `runtime.runner` is `rerank`; `capabilities.modalities` includes `rerank` |
| `vision` (later) | `capabilities.modalities` includes `vision` |

Manifest `metadata.name` must equal the directory name. Weight path must exist. `stateless: true` remains mandatory (existing Spark privacy law).

Do not put model family names in Python. Gate on capability fields only (`tests/architecture/test_no_model_specific_logic.py` stays green).

---

## 6. SKU packs

Path: `deploy/model-plane/packs/<sku>.yaml`.

### Corporate (`packs/corporate.yaml`)

```yaml
apiVersion: shinrai.pack/v1
kind: SkuPack
sku: corporate
allowed_products: [corporate]
roles: [genius, embed, rerank]
sidecars: []          # ocr / asr are optional add-ons, not default copy
exclude_plugins:
  - qwen35-9b-vision
  - gemma-4-12b-it
  - gemma-4-e4b-it
  - null-probe
```

**Copied on `pack export corporate`:** plugin dirs named by `bindings.yaml` for those three roles, plus `bindings.yaml`, plus `packs/corporate.yaml`. Product-plane overlay pin: `SHINRAI_ALLOWED_PRODUCTS=corporate`.

**Not copied:** Factory VLM, Gemma 12B, E4B, Factory CAD images/services, `gbrain-factory`, Factory Hermes runtime.

### Education

```yaml
apiVersion: shinrai.pack/v1
kind: SkuPack
sku: education
allowed_products: [education]
roles: [genius, embed, rerank]
plugins_from: corporate
```

Same three Spark roles and the same three plugin artifacts as Corporate. `plugins_from: corporate` means export does not copy a second genius/embed/rerank tree. A Corp+Edu site still runs one bound plugin per role.

### Factory

Corporate three roles **plus** `vision` → `qwen35-9b-vision` (`factory-vlm`). Factory CAD/OCR remain product sidecars, not extra genius plugins.

### Optional sidecars

`ocr` and `asr` are named in an `addons:` list only when the operator passes `--with-ocr` / `--with-asr`. They are copied as service+weights trees, not as Spark plugins. Default Corporate export does not include them.

---

## 7. Transfer

Laptop/user devices: no pack, no weights (existing `inference-topology.json` `forbidden_on_laptop`).

GPU appliance:

```text
shinrai pack export corporate --out ./dist/shinrai-pack-corporate
shinrai pack import ./dist/shinrai-pack-corporate
```

Import:

1. Copy plugin dirs into the Spark registry root.
2. Install `bindings.yaml`.
3. Require `overlay.env` and refuse if it does not match `pack.allowed_products` (one key only). Write it next to `bindings.yaml` (H200 pin). Laptop Core reads the same pin from `~/.shinrai/spark-cutover.env` (cutover `--apply` / `h200-laptop-cutover-up.sh` scp). `--overlay-only` upserts that file without copying weights. There is no Product WS `product.env` on this path.
4. Do not start Qwen `:8009` or Gemma 12B `:8005`.
5. Boot Spark from bindings (Slice A bring-up).
6. If a required role cannot enable/flip → leave aliases unset, exit non-zero, `503 ai_model_missing` to Core. No cloud fallback.

Export refuses to include any path under `exclude_plugins` even if it exists on the source box.

---

## 8. Fail-closed behavior

| Condition | Result |
|---|---|
| Required role missing from `bindings.yaml` | Boot fails |
| Plugin dir missing or manifest invalid | Bind/import fails; previous aliases kept if already serving |
| Capability mismatch | Bind fails; aliases unchanged |
| Enable fails | Flip not attempted |
| Alias flip non-200 | Binding file not written |
| Unsigned plugin in production | Existing Spark refuse |
| Core calls an alias that is not bound | Spark 404/unknown alias → Core `503 ai_model_missing` |
| Factory vision present on a Corporate appliance | Ignored unless SKU is factory; not exported |

Do not silently fall back to BM25-only as a “successful” Corporate pack import. Retrieval degrade remains a **runtime** honesty path when embed is down later; **import/boot** of a RAG SKU requires embed+rerank bound.

---

## 9. Testing

Slice A (no GPU required for unit tests):

- Parse `bindings.yaml`: unknown role, missing plugin, genius dual-alias expansion.
- Capability gate: a text-only plugin cannot bind `genius` if `tools` or `ja` is missing; an LLM manifest cannot bind `embed`.
- Bring-up dry-run: script reads bindings and emits the enable/flip sequence; fixture uses the three default plugin names; **no** hardcoded `bge-m3` in the bring-up script body (only in the fixture binding file).
- `test_no_model_specific_logic.py` still forbids family names in Spark runtime code.

Slice B:

- `pack export corporate` from a tree that also contains `qwen35-9b-vision` produces a dest with exactly three plugin dirs.
- Education pack export does not add a fourth plugin.
- Factory pack export includes `qwen35-9b-vision`.
- Import of a pack missing `rerank` fails closed.

Live GPU proof (H200, after Slice A): `spark role status` shows genius/embed/rerank; one embed + one chat probe. Do not start 12B/Qwen for this proof.

---

## 10. Files (expected)

| Path | Responsibility |
|---|---|
| `deploy/model-plane/bindings.yaml` | Durable role → plugin |
| `deploy/model-plane/packs/corporate.yaml` | Corporate copy filter |
| `deploy/model-plane/packs/education.yaml` | Same plugins, edu overlay |
| `deploy/model-plane/packs/factory.yaml` | Corporate roles + vision |
| `projects/spark/src/spark/models/roles.py` (new) | Known roles, alias sets, capability predicates |
| `ops/h200-spark-b1-bringup.sh` | Enable/flip from bindings, not hardcoded folders |
| `ops/spark-role-bind.sh` (or `projects/spark` CLI) | Bind wrapper |
| `ops/shinrai-pack-export.sh` / `ops/shinrai-pack-import.sh` | Slice B |

Do not add model family names to Core TypeScript. Core keeps calling `shinrai-genius` / `embed` / `rerank`.

---

## 11. Relationship to existing docs

- Spark plugin ABI: `docs/architecture/spark-gpu-os.md` §4.4 — unchanged; this spec consumes it.
- Alias flips: `projects/spark/src/spark/models/aliases.py` — unchanged protocol; bindings file is the missing restart input.
- Topology: `projects/spark/config/inference-topology.json` B1 pinned aliases (`genius`, `embed`, `rerank`) — this spec adds `shinrai-genius` as a dual alias for the same genius digest, and SKU export filters.
- Client appliance: `docs/CLIENT-ONPREM-APPLIANCE-ARCHITECTURE.md` — gateway contract unchanged; packs are how models arrive on the appliance.
- SKU flip: `docs/adr/0005-edu-corp-namespace-separation.md` — product isolation unchanged; this spec only limits **which weights** travel with a SKU.
