# SHINRAI Superapp System Audit — 2026-07-24

> Producer: SHRISTYVERSE G.K. (JAPAN) / スリスティバース合同会社
> Scope: Mac source workspace, live WSL2 workstation, public unauthenticated UX,
> local model plane, Docker topology, and live SQLite schemas.
> Method: read-only inspection plus one bounded synthetic model-capacity probe.
> No tenant data, credentials, product writes, container restarts, model switches,
> deployments, or destructive operations were used.

## Executive verdict

SHINRAI is not three disconnected prototypes. The current candidate already has
the correct high-level spine:

- one public Shinrai Design portal and product launcher;
- Corporate, Education, and Factory edition manifests;
- product-scoped agent runners, sessions, GBrain stores, approval executors,
  domain databases, and Docker networks;
- one shared, signed and attested `shinrai-genius` inference plane;
- capability-pack contracts for common and vertical functions;
- a standalone Factory package with its own local identity and CAD authority.

The system is nevertheless still a **single-operator, expo candidate**, not a
20-user production superapp. The blocking gaps are:

1. the platform identity code permits one enabled operator and verifies one
   password against three separately salted product credential databases;
2. the GPU server has two active 262,144-token slots, so only two generations
   execute at once;
3. 16 of the 37 running containers, including Genius and all Corporate and
   Education product services, have Docker restart policy `no`;
4. the public umbrella still exposes a second, visually unrelated Factory login;
5. the canonical `products/corporate` and `products/education` FE/BE links still
   point at the stopped legacy Core implementation rather than the live edition
   repositories;
6. the WSL ext4 root is 86% full while Docker holds 674.9 GB of images and
   525.4 GB of build cache;
7. current documentation mixes superseded fast-lane/Qwen/AI-gateway topology
   with the live single-Genius release.

The correct next move is a strangler migration, not a rewrite:

- unify identity, memberships, browser session, and product switching in one
  control plane;
- preserve separate product domain databases, approval authority, GBrain,
  credentials, networks, and export packages;
- hide standalone Factory local login in umbrella mode while retaining it in
  the standalone Factory package;
- introduce a fair, observable inference admission gateway before increasing
  model slots or changing serving backends.

## Verified environment

| Area | Live fact |
| --- | --- |
| Mac workspace | `/Users/shivashish/Desktop/WS` |
| WS checkout | `/home/dev/projects/shinrai-ws` |
| Source SHA | `cc1a8a3eb35b011959a7b527c42a1fafbe6ec3a2` on both Mac and WS |
| WS source state | detached HEAD at the exact Mac SHA; no WS checkout changes |
| Host | WSL2 Ubuntu 24.04.4, Linux 6.18.33.2 |
| CPU visible to WSL | 20 cores, Intel Core Ultra 7 265K |
| RAM visible to WSL | 94.29 GiB, not the physical 128 GB |
| Swap | 32 GiB |
| GPU | NVIDIA RTX 6000 Ada Generation, 49,140 MiB |
| GPU idle state | 21,950 MiB used, 26,458 MiB free |
| WSL root | 1,007 GB total, 817 GB used, 86% |
| D: model/build drive | 3.7 TB total, 42% used |
| E: product bulk drive | 15 TB total, 1% used |
| F: operations drive | 3.7 TB total, 1% used |
| Docker | 46 containers / 37 running, 740 images, 36 volumes / 33 active |
| Docker storage | 674.9 GB images, 525.4 GB build cache |

### Repository layout

The source has three overlapping ownership eras:

1. **Live edition repositories**
   - `projects/Shinrai-Design`
   - `projects/Shinrai-Corporate`
   - `projects/Shinrai-Education`
   - `projects/Shinrai-Factory-Edition`
   - pinned vendor engine `projects/Factory`
2. **Legacy Core**
   - `projects/shinrai`
   - stopped product containers and retained rollback volumes
3. **Ownership projections**
   - `products/{corporate,education,factory}`
   - `domains/*`

The current `products/corporate/{FE,BE}` and
`products/education/{FE,BE}` symlinks still resolve into
`projects/shinrai/{frontend,BE}`. This is historically accurate for the legacy
Core but misleading for the live Shinrai Design candidate. The ownership
verifier and cleanup ledger still encode this transitional state.

Tracked-file counts show why copying is not an option:

| Repository | Tracked files |
| --- | ---: |
| Root superproject | 1,439 |
| Shinrai Design adapter/platform | 88 |
| Corporate edition | 78 |
| Education edition | 35 |
| Factory edition adapter | 168 |
| Pinned Factory engine | 11,177 |
| Legacy Core | 798 |

The correct cleanup is to repoint ownership manifests after cutover, not to copy
shared code into each product.

## Live runtime topology

### Public and loopback endpoints

| Endpoint | Binding | Purpose | Status |
| --- | --- | --- | --- |
| `:80`, `:443` | public | Factory public edge / Cloudflare origin | active |
| `127.0.0.1:3210` | loopback | Shinrai Design candidate | healthy |
| `127.0.0.1:7457` | loopback | Factory edition edge | active |
| `127.0.0.1:8003` | loopback | `shinrai-genius` | healthy |
| `127.0.0.1:8220` | loopback | BGE-M3 embeddings | healthy |
| `127.0.0.1:8221` | loopback | BGE reranker | healthy |
| `127.0.0.1:8230` | loopback | SearXNG | active |

There is no active `:8004` fast-lane, `:8009` Qwen vision server, `:8090` AI
gateway, or ASR container. Documentation that describes those as the live
topology is stale.

### Product isolation

The live network graph is directionally correct:

- `llm-stack-net` contains Genius, embedding, reranking, product model proxies,
  product GBrain services, and Factory model bridges;
- Corporate services are on `shinrai-corporate_corporate-net`;
- Education services are on `shinrai-education_education-net`;
- Factory uses separate app, AI, mail-egress, and auth-edge networks;
- the identity portal is on the public edge and platform identity network, not
  on product domain networks;
- approval executors use isolated product approval networks.

Only Caddy/Cloudflare-facing edges publish public ports. Raw model ports bind to
loopback.

### Restart and resource policy

Twenty-one running containers use `unless-stopped`. Sixteen use `no`:

- `llm-genius`;
- all eight Corporate edition services, including its model proxy;
- all seven Education edition services;

The source of the Genius discrepancy is explicit:
`deploy/llm-stack/docker-compose.yml` declares `unless-stopped`, but
`ops/ws-exclusive-model-switch.sh` recreates Genius using `docker run` without a
restart flag. Corporate and Education edition Compose files do not declare
restart policies.

This is a reboot-recovery P0. A six-day WSL uptime does not prove the product
returns after a host reboot.

Many product containers also have no memory or CPU limit. This is acceptable
for source qualification but not for a reproducible client appliance profile.

## Model and inference audit

### Active release

`llm-genius` runs:

- model: qualified Gemma 4 26B-A4B Q4 GGUF;
- projector: qualified Gemma 4 26B multimodal projector;
- alias: `shinrai-genius`;
- context: 262,144 tokens per slot;
- slots: 2;
- aggregate configured context: 524,288 tokens;
- KV: `turbo4`, unified;
- reasoning budget: unlimited;
- batch / ubatch: 2,048 / 2,048;
- image budget: up to 1,120 tokens;
- runtime image: `shinrai/llama.cpp-turboquant:f272689`;
- CUDA target: `sm_89`;
- model mount: `/mnt/d/models`, read-only.

Embedding and reranking use BGE-M3 and BGE-reranker-v2-m3 FP16, respectively.

### Local weight inventory

| Root | Apparent size | Lifecycle |
| --- | ---: | --- |
| `/mnt/d/models/gemma-4` | 53 GB | qualified production + cold/rejected GGUFs |
| `/mnt/d/models/gemma-4-vllm` | 29 GB | 12B/E4B/E2B evaluation assets |
| `/mnt/d/models/cosmos3-edge` | 8.6 GB | rejected, evaluation-only |
| `/mnt/d/models/unlimited-ocr` | 6.3 GB | rejected, evaluation-only |
| `/mnt/d/models/retrieval` | 2.2 GB | active embedding + reranker |

Production opens approximately 16.8 GB of model/projector/retrieval artifacts.
The remaining model bytes are cold or quarantined and must never be selected by
product aliases.

### 20-request bounded capacity probe

The audit sent 20 concurrent, synthetic, non-streaming requests directly to
loopback `shinrai-genius`. Each request had a 64-token output ceiling and no
tenant content.

| Metric | Result |
| --- | ---: |
| HTTP success | 20 / 20 |
| Active processing peak | 2 |
| Deferred queue peak | 18 |
| Mean completion latency | 3.839 s |
| P50 | 3.700 s |
| P95 | 6.500 s |
| Maximum | 6.694 s |
| Single-request measured generation rate | 145.5 tokens/s |
| Probe peak GPU utilization | 88% |

Interpretation:

- the current server can **queue 20 short requests** successfully;
- it cannot execute 20 generations concurrently;
- this probe is not proof for long RAG prompts, 256K contexts, vision, unlimited
  reasoning, or three-call reviewer workflows;
- one high-risk product turn may fan out to two concurrent reviewers followed by
  the primary, consuming both slots before another primary turn can run;
- “20 users” must therefore be an admission/SLO contract, not a marketing
  synonym for 20 model slots.

The existing `ops/ws-load-verify.sh` is not a valid current acceptance gate. It
defaults to stopped legacy Core ports, treats HTTP 4xx/5xx as successful curl
transport, uses a 16-token response that can be consumed entirely by hidden
reasoning, and applies no model latency or content assertion.

## Database audit

All discovered non-empty SHINRAI SQLite databases passed `PRAGMA quick_check`.

### Identity

The umbrella currently uses four attached databases:

- platform `identity.db`: operators, memberships, platform assertions, device
  codes, and metadata;
- Corporate auth `identity.db`: operator password hash and revocation version;
- Education auth `identity.db`: operator password hash and revocation version;
- Factory auth `identity.db`: operator password hash and revocation version.

The platform database intentionally stores an unusable random password hash in
separated mode. Login succeeds only when all declared product credential stores
accept the password and share the same `auth_version`.

Additional Factory standalone auth persists:

- local principals and password hash;
- CAD approval records;
- platform CAD approval bridge records;
- single-use approval consumption records.

This gives strong failure isolation but creates four/five credential authorities
for one demonstration person. More importantly, `ensureOperator()` explicitly
rejects more than one enabled operator. It cannot onboard 20 users.

The browser already receives a signed eight-hour platform session and
five-minute product assertions in `HttpOnly`, `Secure` cookies. That is the
right control-plane pattern; the credential storage beneath it must become
multi-user and singular.

### Product databases

The live candidate correctly separates:

- Corporate workspace, communications, meeting, approvals, memory, GBrain, and
  agent-session databases;
- Education workspace, assessment, approvals, memory, GBrain, and agent-session
  databases;
- Factory workspace, mail intake/catalog, local auth/CAD approval, GBrain, and
  engineering artifacts.

The schema boundaries are suitable for standalone packaging.

Transitional debt remains:

- both Corporate and Education have `memory.db` in the edition data volume and
  a second dedicated memory volume;
- three edition workspace databases carry the same large upstream design-engine
  schema, which is expected for isolation but increases migration/test surface;
- legacy `shinrai-product_be-data/shinrai.db` and its legacy GBrain volume remain
  present for rollback;
- several newly created database files are 4 KiB or empty while the operative
  data lives in other volume files, so backup manifests must bind exact paths,
  not infer “the database” from a volume name.

### Database decision

SQLite remains appropriate for this target:

- identity and product writes are short and low-frequency;
- WAL and bounded busy timeouts already exist;
- file-per-product or file-per-tenant is the cleanest on-prem backup and export
  unit;
- the 20-user risk is write contention, which must be measured before any
  Postgres migration.

PostgreSQL is an escape hatch for a customer requiring multi-node HA or after a
measured SQLite writer SLO failure. It is not the default superapp prerequisite.

## Public UX audit

### What works

- `/login` is a polished Shinrai-branded bilingual platform entry.
- Copy already communicates “One account. Three protected workspaces.”
- Corporate, Education, and Factory product memberships are visible in one
  consistent launcher concept.
- unauthenticated `/corporate` and `/education` correctly return to platform
  login;
- the login page is responsive and has a valid 390 px layout;
- both login surfaces set `Cache-Control: no-store`;
- Factory local login has a strict CSP and explicit on-prem/CAD reauthentication
  copy.

### Fragmentation still visible

Unauthenticated route behavior:

| Route | Result |
| --- | --- |
| `/corporate` | `/login` |
| `/education` | `/login` |
| `/factory` | `/factory/login` |

`/factory/login` is a separate dark, gold-accented “From drawing to 3D CAD”
screen with a prefilled operator email and a second password form. The root
portal is a light indigo launcher. Both are individually polished, but together
they contradict the promised superapp mental model.

The dual route exists because the umbrella and standalone Factory auth modes are
registered simultaneously in the same edge configuration. Packaging requires
both modes; the umbrella public surface does not.

### Header inconsistency

The public Factory login returns a strict CSP including `frame-ancestors
'none'`. The root platform `/login` returns no CSP or explicit frame-ancestor
policy. The portal source applies CSP on `/launcher` but not on the normal or
failed login page. This is a straightforward security-header gap.

## Prioritized debt register

### P0 — before claiming a 20-user or reboot-safe appliance

1. Replace single-operator identity with a multi-user primary identity schema.
2. Remove product password hashes from umbrella login authority.
3. Add an explicit, tested restart/reconciliation contract for Genius,
   Corporate, and Education services.
4. Add fair inference admission, queue limits, cancellation, and product/user
   quotas ahead of the raw model server.
5. Replace the stale load script with authenticated product and bounded direct
   inference gates that fail on HTTP status, content, timeout, and p95.
6. Protect current/candidate/two rollback image digests, then reclaim bounded
   Docker cache before the ext4 root crosses the operational red line.

### P1 — superapp and security coherence

1. In umbrella mode, redirect `/factory/login` to platform login/launcher.
2. Add CSP and anti-framing headers to every portal HTML response.
3. Repoint `products/*` ownership surfaces to the accepted edition code after
   legacy retirement.
4. Remove duplicate/unused memory database mounts after backup and restore proof.
5. Make common Mail, Calendar, Meeting, Files, Knowledge, Memory, and Approvals
   packages reusable platform packs with per-product admission and data stores.
6. Add one global shell, product switcher, account/settings surface, status
   indicator, and command/search entry across all editions.

### P2 — client appliance productization

1. Build ARM64/Blackwell images for DGX Spark; the current x86-64 `sm_89` image
   is not portable as-is.
2. Implement the missing appliance profiles and fail-closed capacity checker.
3. Benchmark llama.cpp slot/context matrices and vLLM/TensorRT-LLM candidates
   with the same JA/EN, tool, vision, citation, approval, and latency corpus.
4. Add Prometheus/Grafana or equivalent local dashboards for queue, token,
   latency, memory, database writer, and product error budgets.
5. Produce one umbrella package and three standalone edition packages from the
   same release manifest.

## Non-negotiable invariants retained

- tenant data never reaches a cloud LLM, ASR, OCR, embedder, or reranker;
- a product assertion never grants another product's data or approval authority;
- model output can draft but cannot approve or execute irreversible actions;
- Factory CAD remains evidence-bound, deterministic, reauthenticated, one-use,
  and non-manufacturing until all release gates pass;
- product data, GBrain, approval, connector credentials, and audit stay
  separately exportable;
- Japanese and English are acceptance dimensions, not translation afterthoughts;
- no legacy volume, database, image, or source path is deleted without the
  existing backup, restore, soak, inventory, and signed retirement gates.
