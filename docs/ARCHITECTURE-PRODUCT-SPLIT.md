# SHINRAI PRODUCT-SPLIT ARCHITECTURE - Corporate and Education Core
> Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
> Design of record 2026-06-11. Migration steps 1–4 are non-breaking for the dev workstation.

## Repository ownership layout

The canonical product ownership entrypoints are:

```text
projects/
├── Corporate/{FE,BE,AI,Infra,Docs}
├── Education/{FE,BE,AI,Infra,Docs}
└── Factory/                         # pinned Open Design engine submodule
```

Corporate and Education surfaces contain a README and a `source` entrypoint. The entrypoints are
symlinks to the canonical implementation under `projects/shinrai/`, `deploy/`,
`ops/`, and `docs/`; they are intentionally not copies. The lowercase
`products/corporate` and `products/education` roots are compatibility views for
existing scripts. Factory has no Core compatibility tree, namespace, or shared
runtime. Its SHINRAI edition is applied outside the clean submodule and its
integration boundary is documented in `FACTORY-PHASE-1-RESET.md`.
Validate the contract with
`bash ops/verify-project-layout.sh`.

## 3. PRODUCT SPLIT: two shippable architectures

**Mechanism: compose overlays + one env pin per layer.** Overlays beat profiles here because the blocking issue is the mandatory `${RUNTIME_KEY_*:?}` interpolation in `deploy/product/docker-compose.yml`, which fails at parse time regardless of profiles.

### Changes (all small)

1. **`deploy/product/docker-compose.yml`** → base: strip both `SHINRAI_AGENT_RUNTIME_URL_*`/`RUNTIME_KEY_*` pairs and Google OAuth env. Add:
   - **`deploy/product/compose.corporate.yml`** — sets `SHINRAI_AGENT_RUNTIME_URL_CORPORATE`/`RUNTIME_KEY_CORPORATE:?`, `SHINRAI_ALLOWED_PRODUCTS=corporate`, FE build arg `NEXT_PUBLIC_SHINRAI_PRODUCT=corporate`, `GOOGLE_OAUTH_*:?`.
   - **`deploy/product/compose.education.yml`** — education pair only, `SHINRAI_ALLOWED_PRODUCTS=education`, FE pin `education`, no Google env.
   - **`deploy/product/compose.dev.yml`** — both pairs, `SHINRAI_ALLOWED_PRODUCTS=corporate,education`, no FE pin (switcher stays). Ship: `docker compose -f docker-compose.yml -f compose.corporate.yml up -d`.
2. **BE hardening (closes the real hole):** `SHINRAI_ALLOWED_PRODUCTS` enforced in `BE/src/lib/product.ts` `currentProduct()` → 403 for unlicensed product. Today nothing binds tenant/JWT to product; the 503 fail-closed in `agentRuntime.ts runtimeFor()` is incidental, not a policy.
3. **FE pin:** `NEXT_PUBLIC_SHINRAI_PRODUCT` consumed in `frontend/src/lib/app-context.tsx` (force product, line ~81 default), `src/components/shell/AppChrome.tsx` (hide the header `<select name="product">` switcher), and `src/app/login/page.tsx` (hide picker). Core BE `/auth/login` remains the only signer and refuses products outside the operator's membership. Dead routes of the other product remain in the bundle for v1 (acceptable; conditional exclusion is v2).
4. **`ops/ws-product-deploy.sh`:** replace unconditional `start_runtime corporate; start_runtime education` with a `SHINRAI_PRODUCTS="${SHINRAI_PRODUCTS:-corporate education}"` loop; skip unused port/key minting.
5. **Client-site runtime productization:** hermes runtime becomes a systemd unit (or container) wrapping the parameterized `agents/runtime/mk-home.sh <home> <product> <base-url> <port> <model>` FD-secret contract plus `run-api-server.sh` — drop the WSL nohup/drvfs path for client sites.
6. **Ingress:** tunnel ID/hostnames in `deploy/product/cloudflared-config.yml` env-driven; cloudflared optional per site (client may bring own reverse proxy). **Per-site secrets:** fresh `SHINRAI_MOAT_SECRET` + `SUPABASE_JWT_SECRET` per client — never reuse across sites.

**Data plane: zero changes.** Row-level ns PKs in the one SQLite, per-ns GBrain files (`nsstore.py ns_key()`), ingest/brain guards mean a single-product site simply never materializes the other namespace. Education GBrain data is already liftable file-by-file.

**Shared in dev:** today's full stack — one llm-stack, one BE/FE/GBrain/ingest, both runtimes on :8801/:8802, switcher enabled via `compose.dev.yml`.

**Migration path (order matters):** (1) BE `SHINRAI_ALLOWED_PRODUCTS` guard → (2) FE pin env → (3) compose split into base+overlays → (4) deploy-script product list → (5) runtime systemd unit → (6) per-site secret minting + ingress parameterization. Steps 1–4 are non-breaking for the current dual-product workstation (dev overlay reproduces today exactly).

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
