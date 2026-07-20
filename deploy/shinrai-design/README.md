# Shinrai Design blue/green candidate

This deployment layer exposes one platform login and the three canonical
edition paths through a candidate-only loopback port. It does not change the
Cloudflare route and it does not delete the legacy Corporate or Education
runtime.

The `shinrai-edge-candidate` network contains only the edge, portal, and each
edition's public gateway. Product databases, blobs, sessions, credentials,
Grok homes, GBrain indexes, approval keys, connector networks, and model
proxies remain on their edition-local networks.

Credential parity is seeded from one protected password file into three
separate named volumes: Corporate auth, Education auth, and Factory platform
auth. Each database receives an independently salted hash and separate SQLite
WAL. The platform identity volume stores launcher/session metadata only; it
does not retain a usable copy of the product password. Factory's standalone
local-operator database remains a fourth, separately owned boundary and is
seeded from the same protected credential for direct deployments.

The portal additionally joins the narrow `shinrai-platform-identity-net` as
`shinrai-identity-gateway`; only the Factory platform edge may use that path
for cookie-bound password re-confirmation. The candidate edge joins the
existing public `shinrai-factory-edge` solely to reach the canonical
`shinrai-factory-edition` gateway. Neither bridge exposes a Factory data,
model, mail, GBrain, or CAD-executor network.

Corporate Meeting device pairing uses a different internal network,
`shinrai-meeting-identity-net`. A separate identity-authority broker container
and the Corporate Meeting service are its only members. The public portal and
Factory bridge do not join it. The broker mounts only platform identity
metadata, Corporate auth, and the signing key; it exposes only bounded create,
exchange, revoke, and health
routes. The candidate portal selects explicit account-only login throttling;
Caddy owns any per-client address throttling because the portal's direct peer
is always Caddy and forwarded headers are not trusted.

The candidate starts its own stateless Factory platform edge on the accepted
Factory auth-edge network. Before candidate work begins it read-only verifies the
exact Compose project/service labels and Docker state/health for the accepted
Factory application, auth gateway, CAD executor, application proxy, public edge,
mail intake, LLM/embed/rerank umbrella bridges, model proxy, GBrain, and evidence
indexer. It also checks mail `/ready`, CAD and auth health, the approved model
alias through the Factory proxy, GBrain configuration, the native application
readiness contract, and the loopback proxy. The base Factory platform-edge must
remain absent because the candidate edge owns that alias. The candidate never
calls the Factory deployment script and never builds, starts, restarts, recreates,
or removes an accepted Factory runtime service, container, network, or volume.

`Caddyfile.candidate` routes explicit `/corporate`, `/education`, `/factory`,
and product-qualified APIs directly. Root-relative native design APIs use an
HttpOnly active-product routing hint. That hint is not authorization: each
edition still verifies its own signed, short-lived product assertion and will
reject cross-product replay.

The candidate is started by `ops/ws-shinrai-design-candidate-deploy.sh` only
after exact repository, platform, model, and secret gates pass. Cloudflare may
be switched to the candidate edge only after API, ACP, security, desktop,
mobile, EN/JA, and live connector acceptance completes.

Candidate data and its exact path-selected credentials are protected by the exact-volume snapshot and scratch-only restore
drill documented in `docs/SHINRAI-DESIGN-BACKUP-RESTORE.md`. The snapshot freezes
all writers across identity, Corporate, and Education before copying any volume;
the drill never targets a live Docker volume.

The deploy builds both GBrain and the stateless Shinrai document-ingest
sidecar from the pinned WS root SHA, then injects those exact image tags into
Corporate and Education. Each edition still owns a separate GBrain volume and
private network; the parser image shares no state between products.

Provision its product-separated credentials once with
`ops/ws-shinrai-design-secrets.sh`. The idempotent bootstrap generates raw
32-byte connector/Corporate approval keys, a base64 Education approval key,
independent per-edition model tokens, two directional Ed25519 service-key
pairs, and a random initial operator password file. It never prints secret
values and never rotates an existing valid file. Factory's CAD bridge token
continues to live in the separately owned Factory auth-secret directory.
