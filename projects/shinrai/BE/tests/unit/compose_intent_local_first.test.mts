/**
 * compose_intent_local_first.test.mts — a reply's threading on the desktop plane (SHINRAI_LOCAL_FIRST=1).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * The desktop product plane keeps the inbox in the workspace catalog, not in Core's shinrai.db. The compose form's reply
 * must thread on the messages that catalog holds (the store the inbox routes read), or every IMAP reply prepared there
 * goes out with no In-Reply-To / References. The draft stays pending in the same catalog, awaiting the seal.
 */
import assert from "node:assert/strict";
import { createServer, type Server } from "node:http";
import { mkdtempSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { after, before, describe, it } from "node:test";

const root = mkdtempSync(join(tmpdir(), "shinrai-compose-lf-"));
const ENV_KEYS = [
    "SHINRAI_DB_PATH",
    "SUPABASE_JWT_SECRET",
    "SHINRAI_MOAT_SECRET",
    "SHINRAI_LOCAL_FIRST",
    "SHINRAI_DATA_ROOT",
    "SHINRAI_MOAT_MINT_EXTERNAL",
];
const saved: Record<string, string | undefined> = {};
for (const k of ENV_KEYS) saved[k] = process.env[k];
process.env.SHINRAI_DB_PATH = join(root, "core.db");
process.env.SUPABASE_JWT_SECRET = "compose-lf-jwt-secret-0123456789abcdef0123";
process.env.SHINRAI_MOAT_SECRET = "compose-lf-moat-secret-0123456789abcdef0123";
process.env.SHINRAI_LOCAL_FIRST = "1";
process.env.SHINRAI_DATA_ROOT = root;
delete process.env.SHINRAI_MOAT_MINT_EXTERNAL;

const express = (await import("express")).default;
const { composeIntentRouter } = await import("../../src/routes/composeIntent.ts");
const { mintAuthToken } = await import("../../src/middleware/auth.ts");
const { verifiedDraftBody } = await import("../../src/lib/moat.ts");
const { openNs } = await import("../../src/lib/nsDb.ts");
const { openLocalChatStore, openMirrorStore, resetLocalChatStoreCacheForTests } = await import(
    "../../src/lib/localFirst/index.ts"
);

const TENANT = "tenant-compose-lf";
let server: Server;
let base = "";

before(async () => {
    resetLocalChatStoreCacheForTests();
    const app = express();
    app.use(express.json({ limit: "1mb" }));
    app.use("/agent", composeIntentRouter());
    server = createServer(app);
    await new Promise<void>((resolve) => server.listen(0, "127.0.0.1", () => resolve()));
    const address = server.address();
    if (!address || typeof address === "string") throw new Error("no TCP port");
    base = `http://127.0.0.1:${address.port}`;
});

after(async () => {
    await new Promise<void>((resolve) => server.close(() => resolve()));
    resetLocalChatStoreCacheForTests();
    for (const k of ENV_KEYS) {
        if (saved[k] === undefined) delete process.env[k];
        else process.env[k] = saved[k];
    }
    try {
        rmSync(root, { recursive: true, force: true });
    } catch {
        /* Windows may still hold the sqlite files */
    }
});

describe("compose-intent on the local-first plane", () => {
    it("a reply threads on the messages the workspace catalog holds, and stays pending there", async () => {
        const h = openMirrorStore(TENANT, "corporate");
        h.upsertInboxThread({
            thread_id: "imap-subj:納期の件",
            account_id: "me@acme.example",
            subject: "納期の件",
            last_message_at: "2026-11-03T09:00:00.000Z",
        });
        ["<lf1@partner.example>", "imap-uid:3:9", "<lf3@partner.example>"].forEach((id, i) =>
            h.upsertInboxMessage({
                message_id: id,
                thread_id: "imap-subj:納期の件",
                from_addr: "tanaka@partner.example",
                sent_at: `2026-11-0${i + 1}T09:00:00.000Z`,
                body_text: `message ${i}`,
            }),
        );
        // the thread is the catalog's alone: Core's own store has never seen it
        assert.equal(openNs(TENANT, "corporate").listThreadMessages("imap-subj:納期の件").length, 0);

        const res = await fetch(`${base}/agent/inbox/compose-intent`, {
            method: "POST",
            headers: {
                Authorization: `Bearer ${mintAuthToken({ sub: TENANT, scope: "shinrai:ops:corporate" })}`,
                "X-Shinrai-Product": "corporate",
                "Content-Type": "application/json",
            },
            body: JSON.stringify({
                mode: "reply",
                thread_id: "imap-subj:納期の件",
                to: "tanaka@partner.example",
                subject: "Re: 納期の件",
                body: "承知いたしました。",
            }),
        });
        assert.equal(res.status, 201);
        const { draft } = (await res.json()) as { draft: { draft_id: string; body: Record<string, string> } };
        assert.equal(draft.body.in_reply_to, "<lf3@partner.example>");
        assert.equal(draft.body.references, "<lf1@partner.example> <lf3@partner.example>");

        const row = openLocalChatStore(TENANT, "corporate").getDraft(draft.draft_id);
        assert.ok(row, "the draft is persisted in the workspace catalog");
        assert.equal(row.status, "pending", "nothing lands without the human seal");
        assert.deepEqual(verifiedDraftBody(row.token), draft.body);
    });
});
