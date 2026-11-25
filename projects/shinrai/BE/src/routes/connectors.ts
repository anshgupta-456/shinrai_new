/**
 * routes/connectors.ts — the connector + briefing seam (A1/A2).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * ns-gated by the verified principal (tenant/product from the JWT + header —
 * NEVER a body field), read-only apart from the GitHub credential link.
 *
 * SECURITY: no response on this router ever contains a credential. The GitHub
 * PAT is accepted once over the authed channel, verified, encrypted at rest
 * (AES-256-GCM, google/tokenStore.ts) and thereafter only decrypted inside the
 * connector. `GET` returns a login label + scope names, never the token.
 */
import { Router } from "express";
import { productOf, requireAuth, tenantOf } from "../middleware/auth.ts";
import { getBriefingCached, invalidateBriefing } from "../lib/connectors/briefing.ts";
import { allStatuses } from "../lib/connectors/registry.ts";
import { verifyGithubToken } from "../lib/connectors/github.ts";
import { encryptSecret } from "../lib/google/tokenStore.ts";
import { openNs } from "../lib/nsDb.ts";
import { openCredentialStore } from "../lib/localFirst/index.ts";

/** A PAT is opaque; bound it so a malformed body can't be pushed upstream. */
const MAX_TOKEN_CHARS = 512;

export function connectorsRouter(): Router {
    const router = Router();

    /**
     * A2 — connector health for the Assistant "Grounded on" rail, Brain's
     * "Connected sources", and Settings. Fail-safe: a broken connector reports
     * sync.state:"error"; the request still 200s.
     */
    router.get("/connectors", requireAuth, async (req, res) => {
        const product = productOf(req, res);
        if (product === null) return;
        res.setHeader("Cache-Control", "no-store");
        const statuses = await allStatuses({ tenant: tenantOf(res), product });
        res.json({ connectors: statuses });
    });

    /**
     * A1 — Today's Briefing. DETERMINISTIC: counted signals → fixed bilingual
     * templates (no model call), so it cannot fabricate and costs no inference.
     * Every item carries `sources` + `evidence` — the grounding audit trail.
     */
    router.get("/briefing", requireAuth, async (req, res) => {
        const product = productOf(req, res);
        if (product === null) return;
        res.setHeader("Cache-Control", "no-store");
        // Bounded on both sides: a negative limit (`?limit=-1`) used to pass straight through.
        const limit = Math.min(Math.max(Math.floor(Number(req.query.limit)) || 25, 1), 50);
        const briefing = await getBriefingCached({ tenant: tenantOf(res), product, limit });
        res.json(briefing);
    });

    /**
     * Link a GitHub PAT. Verified against the API BEFORE storage so we never
     * persist a dead credential, then encrypted at rest. The token is not
     * echoed back.
     */
    router.post("/connectors/github", requireAuth, async (req, res) => {
        const product = productOf(req, res);
        if (product === null) return;
        const body = (req.body ?? {}) as { token?: unknown; scopes?: unknown };
        const token = typeof body.token === "string" ? body.token.trim() : "";
        if (!token || token.length > MAX_TOKEN_CHARS) {
            res.status(400).json({ error: "token_required" });
            return;
        }
        let login: string;
        try {
            ({ login } = await verifyGithubToken(token));
        } catch {
            // Deliberately generic — never reflect upstream text for a credential.
            res.status(400).json({ error: "invalid_token" });
            return;
        }
        const scopes = typeof body.scopes === "string" ? body.scopes.slice(0, 400) : "";
        openCredentialStore(tenantOf(res), product).upsertGithubAccount({
            login,
            encrypted_token: encryptSecret(token),
            scopes,
        });
        invalidateBriefing({ tenant: tenantOf(res), product });
        res.setHeader("Cache-Control", "no-store");
        res.json({ connected: true, account: login });
    });

    /** Unlink GitHub — removes the encrypted credential from this ns. */
    router.delete("/connectors/github", requireAuth, (req, res) => {
        const product = productOf(req, res);
        if (product === null) return;
        const removed = openCredentialStore(tenantOf(res), product).deleteGithubAccount();
        invalidateBriefing({ tenant: tenantOf(res), product });
        res.setHeader("Cache-Control", "no-store");
        res.json({ connected: false, removed });
    });

    return router;
}
