# P8·4 Google OAuth — GCP setup (redirect_uri_mismatch fix)

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

## Error 400: redirect_uri_mismatch

Google rejects the OAuth request when the `redirect_uri` SHINRAI sends is **not listed exactly** on your OAuth 2.0 Web client. Fix is in [Google Cloud Console](https://console.cloud.google.com/apis/credentials) — not in code.

## 1. OAuth client type

- Type: **Web application** (not Desktop, not iOS/Android)
- Client name: e.g. `Shinrai`

## 2. Authorized redirect URIs (add both)

```
https://shinrai-api.shristyverse.com/agent/oauth/google/callback
https://shinrai.shristyverse.com/agent/oauth/google/callback
```

The **active** URI is whatever `GOOGLE_OAUTH_REDIRECT_URI` is in `~/.shinrai/product.env` on WS. Default after P8·4 fix: the **API** URI (callback hits `core-be` directly; success still redirects to Settings on the FE domain).

## 3. Authorized JavaScript origins

```
https://shinrai.shristyverse.com
```

## 4. APIs enabled

- Gmail API
- Google Calendar API

## 5. OAuth consent screen (Testing mode)

Add test users (e.g. `jaishyshivash@gmail.com`) under **OAuth consent screen → Test users**.

## 6. Scopes (requested at connect)

- `https://www.googleapis.com/auth/gmail.modify`
- `https://www.googleapis.com/auth/calendar.events`
- `openid`, `email`

## 7. WS env (`~/.shinrai/product.env` — never commit)

```bash
GOOGLE_OAUTH_CLIENT_ID=<your-client-id>.apps.googleusercontent.com
GOOGLE_OAUTH_CLIENT_SECRET=<rotated-secret>
GOOGLE_OAUTH_REDIRECT_URI=https://shinrai-api.shristyverse.com/agent/oauth/google/callback
```

**Local reference (gitignored, never commit):** Mac `salvage/google-oauth/client_secret_<gcp-client-id>.json` — GCP download with redirect URIs + JS origin pre-filled. Copy values into WS `product.env` only; do not add to git.

Restart `core-be` after env change: `docker compose ... up -d core-be` from `deploy/product`.

## Verify

```bash
# After GCP save (can take ~1 min to propagate)
curl -sS -X POST https://shinrai.shristyverse.com/api/dev-login \
  -H 'Content-Type: application/json' \
  -d '{"tenantId":"tenant-corp-0001","product":"corporate"}' \
| jq -r .token | read TOKEN
curl -sS https://shinrai.shristyverse.com/agent/oauth/google/start \
  -H "Authorization: Bearer $TOKEN" -H "x-shinrai-product: corporate" \
| jq -r '.url' | grep -o 'redirect_uri=[^&]*'
```

Settings → **Connect Google** should reach the consent screen (not `redirect_uri_mismatch`).
