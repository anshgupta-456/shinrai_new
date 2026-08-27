# SHINRAI PRODUCT-SPLIT ARCHITECTURE — Corporate ⊥ Education as separate shippables
> Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
> Design of record 2026-06-11. Migration steps 1–4 are non-breaking for the dev workstation.

## Repository ownership layout

The canonical product ownership entrypoints are:

```text
projects/
├── Corporate/{FE,BE,AI,Infra,Docs}
├── Factory/{FE,BE,AI,Infra,Docs}
└── Education/{FE,BE,AI,Infra,Docs}
```

Each surface contains a README and a `source` entrypoint. The entrypoints are
symlinks to the canonical implementation under `projects/shinrai/`, `deploy/`,
`ops/`, and `docs/`; they are intentionally not copies. The older lowercase
`products/corporate`, `products/factory`, and `products/education` roots are
compatibility views for existing scripts. Validate the contract with
`bash ops/verify-project-layout.sh`.

## 3. PRODUCT SPLIT: two shippable architectures

**Mechanism: compose overlays + one env pin per layer.** Overlays beat profiles here because the blocking issue is the mandatory `${RUNTIME_KEY_*:?}` interpolation in `deploy/product/docker-compose.yml`, which fails at parse time regardless of profiles.

### Changes (all small)

1. **`deploy/product/docker-compose.yml`** → base: strip both `SHINRAI_AGENT_RUNTIME_URL_*`/`RUNTIME_KEY_*` pairs and Google OAuth env. Add:
   - **`deploy/product/compose.corporate.yml`** — sets `SHINRAI_AGENT_RUNTIME_URL_CORPORATE`/`RUNTIME_KEY_CORPORATE:?`, `SHINRAI_ALLOWED_PRODUCTS=corporate`, FE build arg `NEXT_PUBLIC_SHINRAI_PRODUCT=corporate`, `GOOGLE_OAUTH_*:?`.
   - **`deploy/product/compose.education.yml`** — education pair only, `SHINRAI_ALLOWED_PRODUCTS=education`, FE pin `education`, no Google env.
   - **`deploy/product/compose.dev.yml`** — both pairs, `SHINRAI_ALLOWED_PRODUCTS=corporate,education`, no FE pin (switcher stays). Ship: `docker compose -f docker-compose.yml -f compose.corporate.yml up -d`.
2. **BE hardening (closes the real hole):** `SHINRAI_ALLOWED_PRODUCTS` enforced in `BE/src/lib/product.ts` `currentProduct()` → 403 for unlicensed product. **Shipped 2026-08-26.** Unset/empty env keeps the workstation (all three SKUs). Login's body-only product path hits the same pin. JWT `prd` cross-check was already 403-on-mismatch; the license pin is the missing site-level gate. The pin is applied by Spark **pack import** (`overlay.env`), not by a second compose file.
3. **FE pin (shipped 2026-08-27):** `NEXT_PUBLIC_SHINRAI_PRODUCT` is parsed by `frontend/src/lib/productState.ts` (`parseSkuPin`) and consumed in `app-context.tsx` (force product; a stored session for another SKU is dropped). `ProfileMenu` hides **Switch product** (the old header `<select name="product">` is gone). Login hides the picker and always submits the pin. `(shell)/[product]/layout.tsx` bounces other-SKU URLs onto the licensed product (`pinnedShellRedirect`); exclusive pages of another SKU land on the licensed home rather than switching. Unset/empty env = workstation (switcher stays). The retired `dev-login` route is not rebuilt. Dead routes of the other product remain in the bundle for v1 (conditional exclusion is v2). The pin is a `core-fe` **build ARG** (`deploy/product/Dockerfile.fe`); it does not belong in Spark `overlay.env` (that file may only pin `SHINRAI_ALLOWED_PRODUCTS`). Do not add `compose.education.yml`.
4. **`ops/ws-product-deploy.sh` + hermes repair loop (shipped 2026-08-27):** `shinrai_hermes_deploy_products` / `shinrai_runtime_resync_products` in `ops/lib/ws-product-env.sh`. Unset pins → workstation (deploy: corporate+education; resync: +factory). `SHINRAI_ALLOWED_PRODUCTS=education` skips Corporate and Factory mint. `ws-runtime-bind-all-fix.sh`, the `ws-runtime-restart.sh` fallback, and `ws-genius-product-verify.sh` use the same licensed list. Unknown tokens fail closed. Do not put `SHINRAI_PRODUCTS` in Spark `overlay.env`.
5. **Client-site runtime productization (source 2026-08-27):** `ops/systemd/shinrai-hermes@.service` wraps `run-api-server.sh` per SKU. `ops/ws-client-runtime-install.sh` enables licensed instances only (`SHINRAI_ALLOWED_PRODUCTS=education` → `shinrai-hermes@education`). Workstation boot can keep the oneshot `shinrai-runtimes.service` (SKU-aware resync). Not live-installed on a client box from this checkout.
6. **Ingress (source 2026-08-27):** `shinrai_render_cloudflared_config` writes tunnel id + FE/API hostnames from `CLOUDFLARED_TUNNEL_ID` / `SHINRAI_PUBLIC_HOST` / `SHINRAI_API_PUBLIC_HOST`. Unset keeps workstation `shinrai.shristyverse.com`. Compose mounts `${CLOUDFLARED_CONFIG_FILE:-./cloudflared-config.yml}`. Cloudflared remains optional; a client may bring their own reverse proxy. **Per-site secrets:** fresh `SHINRAI_MOAT_SECRET` + `SUPABASE_JWT_SECRET` per client — never reuse across sites.

**Data plane: zero changes.** Row-level ns PKs in the one SQLite, per-ns GBrain files (`nsstore.py ns_key()`), ingest/brain guards mean a single-product site simply never materializes the other namespace. Education GBrain data is already liftable file-by-file.

**Shared in dev:** today's full stack — one llm-stack, one BE/FE/GBrain/ingest, both runtimes on :8801/:8802, switcher enabled via `compose.dev.yml`.

**Migration path (order matters):** (1) BE `SHINRAI_ALLOWED_PRODUCTS` guard ✅ 2026-08-26 → (2) Spark pack `overlay.env` on H200 next to `bindings.yaml`; laptop Core via `spark-cutover.env` (cutover `--apply` / laptop-cutover-up scp) ✅ 2026-08-26 → (3) FE pin env ✅ 2026-08-27 → (4) deploy + resync + bind-all/restart/genius-verify hermes loops ✅ 2026-08-27 → (5–6) client systemd `@` units + env-driven cloudflared render ✅ source 2026-08-27 (not live-installed). There is no Product WS. Compose overlay YAMLs are not the license path.

### SHINRAI Corporate — client-site deployment

```
                         client ingress (cloudflared / client RP)
                                   |
              +--------------------+--------------------+
              |                                         |
        core-fe :3137                             core-be :3001
   (NEXT_PUBLIC_SHINRAI_PRODUCT=corporate)   (SHINRAI_ALLOWED_PRODUCTS=corporate)
   no switcher, CORP_NAV only                 shinrai.db  [ns: (tenant,corporate)]
                                                   |            |           |
                                       +-----------+      groundInBrain   HMAC moat
                                       |                       |        approvals
                            hermes runtime :8801          gbrain :8210
                          (systemd; HERMES_HOME corp;   [per-ns SQLite files]
                           toolsets: inbox, calendar,         |
                           meetings, files, brain)       ingest :8209
                                       |
            +--------------------------+---------------------------+
            |                          |                           |
     llm-genius :8003           llm-embed :8220            llm-rerank :8221
     (Gemma 26B, ~42GB GPU)        (bge-m3)                (bge-reranker)
            |
   memory jobs (BE memory.ts queue) + suggestions share this endpoint
   [+ GOOGLE_OAUTH_* env]   [searxng :8230 optional]   [mcp-asr :8207 optional]
```

### SHINRAI Education — client-site deployment

```
                         client ingress (cloudflared / client RP)
                                   |
              +--------------------+--------------------+
              |                                         |
        core-fe :3137                             core-be :3001
   (NEXT_PUBLIC_SHINRAI_PRODUCT=education)   (SHINRAI_ALLOWED_PRODUCTS=education)
   no switcher, EDU_NAV only                  shinrai.db  [ns: (tenant,education)]
                                                   |            |           |
                                       +-----------+      groundInBrain   HMAC moat
                                       |                       |        approvals
                            hermes runtime :8802          gbrain :8210
                          (systemd; HERMES_HOME edu;    [per-ns SQLite files]
                           toolsets: files, brain,            |
                           grading, exams)               ingest :8209
                                       |
            +--------------------------+---------------------------+
            |                          |                           |
     llm-genius :8003           llm-embed :8220            llm-rerank :8221
            |
   memory jobs + suggestions share this endpoint
   [NO Google OAuth — zero external integrations]   [searxng/asr optional]
```

Each site needs a ~48GB-class GPU (genius alone ~42GB). The corporate request that arrives with `x-shinrai-product: education` dies twice: 403 at `product.ts` (new guard), 503 at `runtimeFor()` (no runtime configured). Memory tables inherit the same wall — episodic and semantic rows are PK-bound to `(tenant_id, product)`, so memory can never bridge Edu⟂Corp.
