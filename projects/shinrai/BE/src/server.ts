/**
 * server.ts — the BE bootstrap (listen).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Reads PORT from env (default 3051). Fail-closed: if SUPABASE_JWT_SECRET is
 * unset we still boot (so /health works for a probe) but every authed route
 * will 401 — the secret is validated lazily per request, never silently
 * defaulted.
 */
import { buildApp, BOOT_MARKER } from "./app.ts";
import { moatBootSelfTest } from "./lib/moat.ts";
import { wireGoogleExecutors } from "./lib/wireGoogleExecutors.ts";
import { wireRecordExecutors } from "./lib/wireRecordExecutors.ts";
import { startSyncLoop } from "./lib/google/sync.ts";
import { startMemoryFabricMaintenance } from "./lib/memoryFabric.ts";

const PORT = Number(process.env.PORT) || 3051;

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
startMemoryFabricMaintenance();

const app = buildApp();
app.listen(PORT, () => {
    // eslint-disable-next-line no-console
    console.log(`[shinrai-be] ${BOOT_MARKER} listening on :${PORT}`);
    if (!process.env.SUPABASE_JWT_SECRET) {
        // eslint-disable-next-line no-console
        console.warn(
            "[shinrai-be] WARNING: SUPABASE_JWT_SECRET unset — all authed routes will 401 (fail-closed)",
        );
    }
});
