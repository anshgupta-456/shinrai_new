# Core Auth Bootstrap

Core password login is available only to one operator-provisioned principal.
The password bytes must never be stored in `product.env`. Provision a separate
operator-owned file on the WS:

```bash
install -d -m 700 /home/dev/.shinrai
umask 077
openssl rand -base64 48 | tr -d '\n' > /home/dev/.shinrai/operator-bootstrap-password
chmod 600 /home/dev/.shinrai/operator-bootstrap-password
```

Set only the email and nonsecret host path in the operator-owned `0600`
`~/.shinrai/product.env`:

```dotenv
SHINRAI_OPERATOR_BOOTSTRAP_EMAIL=operator@example.com
SHINRAI_OPERATOR_BOOTSTRAP_PASSWORD_FILE=/home/dev/.shinrai/operator-bootstrap-password
```

`ops/ws-product-deploy.sh` rejects an env or password file that is not an
operator-owned `0600` regular non-symlink file, has an untrusted writable
parent, or exceeds its size bound. Compose mounts the password file read-only
at `/run/secrets/operator-bootstrap-password` only in `core-be`. Service
environment and rendered Compose state contain only that in-container path.
`ops/ws-fix-be-env.sh` is a Compose-only compatibility wrapper: it validates
both protected files, renders the canonical contract, recreates only `core-be`,
and fails unless Docker reports exactly one read-only bootstrap bind. Full
deploy, hot BE/FE deploy, runtime resync, and the compatibility wrapper all
enter Core Compose through the same validation and clean-environment helper.

The supported launch/recreate inventory is intentionally closed:

- Core Compose: `ws-product-deploy.sh`, `ws-hot-deploy-be-fe.sh`,
  `ws-runtime-resync.sh`, and `ws-fix-be-env.sh`.
- Hermes runtime: `ws-product-deploy.sh`, `ws-runtime-resync.sh`,
  `ws-runtime-restart.sh`, and `ws-runtime-bind-all-fix.sh`.

The restart and bind-all wrappers delegate through a clean control allowlist;
the boundary test fails when an unenumerated entry point appears.

Core BE opens the mounted file with `O_NOFOLLOW`, rechecks mode, inode, regular
file type, and size, then performs one bounded read. Empty, shorter than 32,
larger than 256, non-UTF-8, whitespace-containing, or non-printable values fail
closed. Password content is never logged.

Product orchestration may read `product.env`, but deploy, resync, and restart
fallback launch Hermes from the same explicit `env -i` allowlist. JWT,
bootstrap, moat, OAuth, mail, tunnel, and runtime-key values are not inherited
from the orchestration process. `mk-home.sh` receives only the runtime key,
moat secret, and runtime service key over anonymous file descriptors 3-5; no
secret is accepted in argv. Runtime-owned configuration is loaded only from the
isolated `0600` home prepared for that product.

## Session Revocation

Each user has a durable monotonic `auth_version`. Password login and
`/auth/switch-product` tokens bind the current version, user, tenant, product,
email, and membership. Core checks all of them against SQLite on every rich
token use. Tokens missing the version, carrying a stale or forged version, or
referencing a removed membership are rejected.

The one-time password-boundary migration disables every enabled account that
predates the boundary, replaces its password hash, and increments
`auth_version`. Only the explicitly configured operator is then re-provisioned;
all former self-signup/password principals remain disabled. Core also persists
one active operator principal. Changing the configured email to a new address
atomically creates the replacement, grants both Core memberships, disables and
rotates every prior enabled password principal, and advances their
`auth_version`. A handoff to an already-existing non-active account is rejected
instead of re-enabling a pre-migration principal. Changing only the operator
password increments the active principal's `auth_version` and immediately
revokes prior rich tokens. After the migration marker exists, recreating Core
with the same email/password does not change the hash or version, so a normal
restart does not log out the operator.

To rotate the password, replace the file content with another 32-256 character
printable ASCII secret, restore mode `0600`, and rerun
`ops/ws-product-deploy.sh` so `core-be` is recreated with the mounted file.

Public signup remains retired. `/login` is an EN/JA password-login surface only.
Core FE has no JWT secret, signing library import, or `/api/dev-login` route.
Local development uses the same `/auth/login` contract with a local operator
bootstrap file; production signing authority remains exclusively in Core BE.

Live verification scripts use the same contract. Supply `--operator-email`
with `--operator-password-file`, or provide `--operator-token-file` as an
operator-owned `0600` JSON file containing Corporate and Education
`token`/`principalId`/`operatorEmail`/`tenantId`/`product` records. Token-file
mode calls authenticated `GET /auth/session` for each record. That endpoint
accepts only the current password-auth operator, never a product-scoped ops
token, and returns the authoritative principal/email/tenant/product binding.
Every declared field must match Core and both product records must belong to
one principal; stale, forged, or metadata-mismatched records fail closed before
any direct sidecar call. Passwords and tokens are never accepted as command-line
values or ambient environment variables.

```json
{
  "corporate": {
    "token": "...",
    "principalId": "operator-...",
    "operatorEmail": "operator@example.com",
    "tenantId": "tenant-corp-0001",
    "product": "corporate"
  },
  "education": {
    "token": "...",
    "principalId": "operator-...",
    "operatorEmail": "operator@example.com",
    "tenantId": "tenant-edu-0001",
    "product": "education"
  }
}
```

All four `RUNTIME_PORT_*` values are required and controlled only by the
protected `product.env`. Launchers reject ambient port variables, validate that
the resolved ports are unique and within `1024..65535`, and pass the same
resolved values explicitly to Hermes home generation and Core Compose
interpolation. Compose has no independent runtime-port defaults.
