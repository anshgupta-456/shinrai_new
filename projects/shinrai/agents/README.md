# Agent runtime — the SHINRAI "soul"

A **vendored fork of nousresearch/hermes-agent** wrapped by an additive SHINRAI overlay.
100 % on-prem, zero cloud egress: every cloud provider adapter is **deleted** (only the
OpenAI-compatible `custom` provider remains, pointed at the on-prem genius).

| Folder | Role |
|---|---|
| `hermes/` | the vendored engine (loop, gateway, tools, cron, CLI). Never patch where a seam exists — see `hermes/VENDOR.md` |
| `shinrai/` | the overlay: `soul/SOUL.md`, 6 personas, **mint-only write tools** (the moat, agent side), web gate, skills |
| `shinrai_read/` | read-only overlay — email/calendar/web reads, UNTRUSTED-fenced + threat-scanned |
| `runtime/` | one `HERMES_HOME` per `(tenant, product)`: `mk-home.sh` + `run-api-server.sh` |
| `forge/` `kaizen/` `scout/` | offline **propose-only** self-improvement loops (code / config / direction); human git review is the approval |

**The moat, agent side:** the 10 write tools only **mint** HMAC approval drafts via
`shinrai/tools/_mint.py` + `moat_signer.py` (loads the byte-intact
`moat/hmac/approvals.py`). No SMTP/IMAP/HTTP-write surface ships in this package — the
side effect can only happen in Core's verified `POST /agent/approve`.

**Core ↔ runtime seam:** `POST /v1/runs` + SSE `/v1/runs/{id}/events` on the aiohttp
gateway (`hermes/gateway/platforms/api_server.py`, Bearer `API_SERVER_KEY` mandatory;
homes run on :8801-8805). Tenant is bound by Core into a contextvar — the model never
controls it.

Boot one runtime:

```bash
runtime/mk-home.sh <home> <product> <genius-url> <port>   # prints the API key
runtime/run-api-server.sh <home>
```

⚠ Known discrepancy: `_mint.py`/`_read.py` accept only `corporate|education` while
`mk-home.sh` also provisions `factory` — a factory home fails closed. See the TODO in
the docs.

Docs: [architecture/agents](../../../docs/architecture/agents.md) ·
[architecture/authentication](../../../docs/architecture/authentication.md)
