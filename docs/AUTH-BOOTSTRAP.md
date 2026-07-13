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

Core BE opens the mounted file with `O_NOFOLLOW`, rechecks mode, inode, regular
file type, and size, then performs one bounded read. Empty, shorter than 32,
larger than 256, non-UTF-8, whitespace-containing, or non-printable values fail
closed. Password content is never logged.

## Session Revocation

Each user has a durable monotonic `auth_version`. Password login and
`/auth/switch-product` tokens bind the current version, user, tenant, product,
email, and membership. Core checks all of them against SQLite on every rich
token use. Tokens missing the version, carrying a stale or forged version, or
referencing a removed membership are rejected.

Disabling the historical public identity and changing the operator password
increment `auth_version`, immediately revoking prior rich tokens. Recreating
Core with the same password does not change the hash or version, so a normal
restart does not log out the operator.

To rotate the password, replace the file content with another 32-256 character
printable ASCII secret, restore mode `0600`, and rerun
`ops/ws-product-deploy.sh` so `core-be` is recreated with the mounted file.

Public signup remains retired. `/login` is an EN/JA password-login surface only.
The optional dev escape hatch is separately gated and can mint only an exact
product-scoped ops token with no rich user, tenant, email, or version claims; it
cannot represent or refresh the retired public password login.
