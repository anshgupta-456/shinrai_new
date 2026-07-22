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

After GCP save (allow about one minute to propagate), sign in through `/login`
with the operator email and protected password-file value, select Corporate,
then open Settings → **Connect Google**. It should reach the consent screen
without `redirect_uri_mismatch`. Do not mint or paste a JWT for this check.
