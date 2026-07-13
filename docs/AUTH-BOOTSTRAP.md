# Core Auth Bootstrap

Password login is available only to an operator-provisioned principal. The
private WS env file must define both values:

```dotenv
SHINRAI_OPERATOR_BOOTSTRAP_EMAIL=operator@example.com
SHINRAI_OPERATOR_BOOTSTRAP_PASSWORD=<at least 32 random characters>
```

Keep these values in `~/.shinrai/product.env` (mode `0600`) or the equivalent
private deployment environment. Never commit them or print them in deploy
output. `ops/ws-product-deploy.sh` and Compose fail closed when either value is
missing, partial, or too short.

On Core DB startup, the historical public demo identity is first disabled by
replacing its password hash with a fresh random bcrypt hash. When the operator
contract is present, the configured email is then inserted or updated in one
transaction and receives the existing Corporate and Education memberships.
The configured secret always replaces the stored hash, so an existing password
is never silently preserved. This makes the first restart after upgrading an
existing deployment the migration/rotation event: provision the new values,
then rerun `ops/ws-product-deploy.sh` or recreate `core-be`.

To rotate the operator secret, replace only
`SHINRAI_OPERATOR_BOOTSTRAP_PASSWORD` with a newly generated value and restart
Core. To retire the historical demo login without provisioning a replacement,
start the BE once with both bootstrap variables absent; the DB migration still
disables that identity and creates no replacement account. The normal deploy
script intentionally refuses to expose an unavailable production login.
