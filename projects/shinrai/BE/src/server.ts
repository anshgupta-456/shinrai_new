/**
 * server.ts — the BE bootstrap (listen).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Reads PORT from env (default 3001 — product plane / brief §2). Fail-closed:
 * if SUPABASE_JWT_SECRET is unset we still boot (so /health works for a probe)
 * but every authed route will 401 — the secret is validated lazily per request,
 * never silently defaulted.
 */
import { readFileSync, existsSync } from "node:fs";
import { join } from "node:path";
import { buildApp, BOOT_MARKER } from "./app.ts";
import { moatBootSelfTest } from "./lib/moat.ts";
import { installDesktopMintFromEnv } from "./lib/desktopMintBoot.ts";
import { isExternalMoatMint } from "./lib/actionIntent.ts";
import { wireGoogleExecutors } from "./lib/wireGoogleExecutors.ts";
import { wireRecordExecutors } from "./lib/wireRecordExecutors.ts";
import { startSyncLoop } from "./lib/google/sync.ts";
import { startEducationRoutinesLoop } from "./lib/educationRoutines.ts";
import { isWorkspaceRuntimeEnabled } from "./lib/workspace/flag.ts";
import { recoverWorkspacesOnBoot } from "./lib/workspace/recovery.ts";
import { getDb, getFactoryDb } from "./db/shinraiDb.ts";

/** Load `projects/shinrai/BE/.env` for local dev (gitignored; never commit secrets). */
function loadLocalEnv(): void {
    const path = join(process.cwd(), ".env");
    if (!existsSync(path)) return;
    for (const line of readFileSync(path, "utf8").split(/\r?\n/)) {
        const trimmed = line.trim();
        if (!trimmed || trimmed.startsWith("#")) continue;
        const eq = trimmed.indexOf("=");
        if (eq < 0) continue;
        const key = trimmed.slice(0, eq).trim();
        if (!key || key in process.env) continue;
        let val = trimmed.slice(eq + 1).trim();
        if (
            (val.startsWith('"') && val.endsWith('"')) ||
            (val.startsWith("'") && val.endsWith("'"))
        ) {
            val = val.slice(1, -1);
        }
        process.env[key] = val;
    }
}

loadLocalEnv();

const PORT = Number(process.env.PORT) || 3001;

// Desktop sole-signer: register mint handler from injected MOAT_SECRET before
// self-test. EXTERNAL off → no-op (appliance Core first-sign path).
if (isExternalMoatMint()) {
    if (!installDesktopMintFromEnv()) {
        // eslint-disable-next-line no-console
        console.warn(
            "[shinrai-be] WARNING: SHINRAI_MOAT_MINT_EXTERNAL=1 but mint handler not installed — mint fail-closed",
        );
    }
}

// Moat verifier self-test BEFORE listen — a broken verifier must crash the
// boot, not come up healthy. Unset secret = warn; approve paths fail closed.
if (!moatBootSelfTest()) {
    // eslint-disable-next-line no-console
    console.warn(
        "[shinrai-be] WARNING: SHINRAI_MOAT_SECRET unset — every approve will 403 (fail-closed)",
    );
}

wireGoogleExecutors();
wireRecordExecutors();
startSyncLoop();
// E5.1 overnight Education routines. Self-gates on SHINRAI_ROUTINES_ENABLED=1
// and logs which way it went — a scheduler that starts agent turns must never
// be something a deployment acquires silently by upgrading.
startEducationRoutinesLoop();

// WR-1 boot recovery (only when Workspace Runtime flag is on).
if (isWorkspaceRuntimeEnabled()) {
    try {
        getDb();
        getFactoryDb();
        recoverWorkspacesOnBoot();
    } catch (err) {
        // Fail closed for WR routes only — rest of Core still boots (brief §11).
        // eslint-disable-next-line no-console
        console.error("[workspace] boot recovery failed — workspace routes may 503:", err);
        process.env.SHINRAI_WORKSPACE_RUNTIME_DEGRADED = "1";
    }
}

const app = buildApp();
app.listen(PORT, () => {
    // eslint-disable-next-line no-console
    console.log(`[shinrai-be] ${BOOT_MARKER} listening on :${PORT}`);
    if (isWorkspaceRuntimeEnabled()) {
        // eslint-disable-next-line no-console
        console.log("[shinrai-be] Workspace Runtime (WR-1) ENABLED");
    }
    if (!process.env.SUPABASE_JWT_SECRET) {
        // eslint-disable-next-line no-console
        console.warn(
            "[shinrai-be] WARNING: SUPABASE_JWT_SECRET unset — all authed routes will 401 (fail-closed)",
        );
    }
});
