import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import path from "node:path";
import test from "node:test";

const config = readFileSync(path.join(import.meta.dirname, "../../next.config.ts"), "utf8");

// ---------------------------------------------------------------------------
// RETIRED, and inverted into a regression guard (2026-08-28, K-028)
// ---------------------------------------------------------------------------
//
// This file used to assert that `/factory/:path*` was rewritten, cookie-matched
// on `__Secure-shinrai-factory-session`, to a standalone Open Design workspace
// at `factory-open-design-proxy:7457`. That architecture — Factory retired out
// of Core into a pinned `nexu-io/open-design` submodule reached through a
// private proxy — held from 2026-07-12 to 2026-07-15.
//
// It was superseded. Factory returned to Core as the third product SKU
// (2026-07-22), and `/factory/sketch`, `/factory/cases`, `/factory/drawings`
// and `/factory/quotes` are now Core pages served by `(shell)/[product]`
// (docs/architecture/frontend.md, 2026-08-02). The rewrites themselves were
// dropped mechanically, in the `feat/preset-ui-port` merge conflict resolution
// on next.config.ts (63ea371b) — but the architecture they served had already
// been replaced, so this is a retirement, not a restoration.
//
// Restoring them would now BREAK the live app, which is why the assertions are
// inverted rather than deleted:
//   · `beforeFiles: /factory/:path*` runs ahead of filesystem routing, so every
//     cookie-bearing request to a Factory SKU page would be proxied away.
//   · the companion `/api/:path*` rewrite would swallow `/api/dev-login` and
//     `/api/factory/session` — the bridge would hijack itself.
//
// The standalone Open Design stack still exists and still deploys on its own
// origin (`deploy/factory-open-design/`, `ops/ws-factory-open-design-deploy.sh`,
// `factory.shristyverse.com`). It does not need, and must not get, a rewrite
// under the Core origin.

test("the superseded Open Design workspace proxy stays out of the Core FE config", () => {
    assert.doesNotMatch(config, /source:\s*"\/factory\/:path\*"/u);
    assert.doesNotMatch(config, /factory-open-design-proxy/u);
    assert.doesNotMatch(config, /factoryProxyTarget/u);
    assert.doesNotMatch(config, /__Secure-shinrai-factory-session/u);
});

test("Core keeps owning /factory/* — no rewrite may shadow the Factory SKU pages", () => {
    // `beforeFiles` runs ahead of filesystem routing; a Factory entry there
    // would shadow `(shell)/[product]` for the whole SKU.
    assert.doesNotMatch(config, /beforeFiles:[\s\S]*factory/iu);
    // A blanket `/api/:path*` rewrite would swallow the Core route handlers.
    assert.doesNotMatch(config, /source:\s*"\/api\/:path\*"/u);
});

test("the Core FE still proxies only its own Core BE lanes", () => {
    assert.match(config, /source:\s*"\/agent\/:path\*"[\s\S]*destination:\s*`\$\{beTarget\}\/agent\/:path\*`/u);
    assert.match(config, /source:\s*"\/health"[\s\S]*destination:\s*`\$\{beTarget\}\/health`/u);
});
