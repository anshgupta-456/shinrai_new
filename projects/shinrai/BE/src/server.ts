/**
 * server.ts — the BE bootstrap (listen).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Reads PORT from env (default 3001 — product plane / brief §2). Fail-closed:
 * if SUPABASE_JWT_SECRET is unset we still boot (so /health works for a probe)
 * but every authed route will 401 — the secret is validated lazily per request,
 * never silently defaulted.
 */
// FIRST: load BE/.env before any other module evaluates (several read settings when they load).
import "./loadLocalEnv.ts";
import { buildApp, buildInternalReadApp, BOOT_MARKER } from "./app.ts";
import { moatBootSelfTest } from "./lib/moat.ts";
import { installDesktopMintFromEnv } from "./lib/desktopMintBoot.ts";
import { isExternalMoatMint } from "./lib/actionIntent.ts";
import { wireGoogleExecutors } from "./lib/wireGoogleExecutors.ts";
import { wireRecordExecutors } from "./lib/wireRecordExecutors.ts";
import { startSyncLoop } from "./lib/google/sync.ts";
import { startRecorderSweep } from "./routes/meetRecorder.ts";
import { startProjectSweep } from "./routes/projects.ts";
import { startEducationRoutinesLoop } from "./lib/educationRoutines.ts";
import { isWorkspaceRuntimeEnabled } from "./lib/workspace/flag.ts";
import { recoverWorkspacesOnBoot } from "./lib/workspace/recovery.ts";
import { scheduleInterruptedJobRecovery } from "./lib/interruptedJobs.ts";
import { scheduleTranscriptBrainCatchUp } from "./lib/transcriptBrainIndex.ts";
import { getDb, getFactoryDb } from "./db/shinraiDb.ts";

// Before anything can create a file row: a row from before this instant has no job running anywhere.
const STARTED_AT = new Date().toISOString();

// BE/.env was loaded by the first import (./loadLocalEnv.ts), before any module could read a setting.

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
// Meetings the Meet-recorder extension left unfinished (laptop closed, tab crashed) are finished after a few quiet minutes.
startRecorderSweep();
// Projects: new mail, files, meetings and chats are sorted into projects every 3 minutes (SHINRAI_PROJECTS_SWEEP=0 stops it).
startProjectSweep();
// E5.1 overnight Education routines. Self-gates on SHINRAI_ROUTINES_ENABLED=1
// and logs which way it went — a scheduler that starts agent turns must never
// be something a deployment acquires silently by upgrading.
startEducationRoutinesLoop();
// Uploads and transcriptions a restart cut off: run them again from the stored originals.
scheduleInterruptedJobRecovery(STARTED_AT);
// Transcripts the Brain does not hold yet (an outage when they finished, renamed speakers, or made before this
// existed) are indexed shortly after start and every five minutes.
scheduleTranscriptBrainCatchUp();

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

// The agent runtimes' read channel on a port of its own (loopback only), for a reverse tunnel from the machine they run on.
const internalReadPort = Number(process.env.SHINRAI_INTERNAL_READ_PORT) || 0;
if (internalReadPort > 0) {
    buildInternalReadApp().listen(internalReadPort, "127.0.0.1", () => {
        // eslint-disable-next-line no-console
        console.log(`[shinrai-be] runtime read channel listening on 127.0.0.1:${internalReadPort} (/internal/read only)`);
    });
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
