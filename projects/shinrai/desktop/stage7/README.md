# Stage 7 — MOAT desktop signer + OAuth

Gate: byte-parity 20/20 · mint→approve once · replay 409 · F11 key split · RFC 8252 loopback+PKCE · **keyBroker → Core env**

```bash
npm install
npm run gate
```

Requires `python3` on PATH for `moat/hmac/byte_parity_test.mjs`.

## Core env inject (keyBroker)

Electron main (or harness) unwraps WDK via the device key, then injects **derived** materials only:

| Env | Source |
|---|---|
| `SHINRAI_MOAT_SECRET` | `HKDF(WDK,"moat-sign-v1")` hex |
| `SHINRAI_CRED_ENC_KEY` | `HKDF(WDK,"cred-enc-v1")` hex |
| `SHINRAI_MOAT_MINT_EXTERNAL` | `1` (desktop owns mint) |

API: `brokerCoreEnvFromWorkspace(workspaceId)` in `src/keyBroker.js` — never puts raw WDK in the child env.

Register mint at Core boot: `installDesktopMintFromEnv()` (auto from injected secret) or `setMoatMintHandler(createDesktopMintHandler(wdk))`.

## Core spawn

```js
import { spawnCoreWithBrokeredEnv } from "./src/coreLauncher.js";
const core = await spawnCoreWithBrokeredEnv({ workspaceId }); // mode: "fork" (default)
// or mode: "electron" + electronApi inside Electron Main
await core.mint({ tenant, product: "corporate" });
await core.shutdown();
```

```bash
npm run gate                 # hermetic (fork)
npm run gate:electron-core   # utilityProcess + MessagePort (needs stage0 electron)
```
