/**
 * live-e2e-server.mts — P4·5·10 live harness (NOT shipped): the real BE app +
 * a logging side-effect sink, pointed at the REAL corporate runtime + 26B.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 */
import { appendFileSync } from "node:fs";
import { buildApp } from "../src/app.ts";
import { registerActionExecutor } from "../src/lib/actionExecutors.ts";
import { APPROVAL_ACTION_KINDS } from "../src/lib/moat.ts";

const SINK_LOG = process.env.SINK_LOG || "/tmp/shinrai-landed-actions.log";
for (const kind of APPROVAL_ACTION_KINDS) {
    registerActionExecutor(kind, (payload) => {
        appendFileSync(SINK_LOG, JSON.stringify({ landed_at: new Date().toISOString(), ...payload }) + "\n");
    });
}

const PORT = Number(process.env.PORT) || 3051;
buildApp().listen(PORT, () => console.log(`[live-e2e] BE on :${PORT}, sink → ${SINK_LOG}`));
