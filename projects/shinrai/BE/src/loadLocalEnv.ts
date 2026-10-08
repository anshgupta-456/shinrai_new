/**
 * loadLocalEnv.ts — load `projects/shinrai/BE/.env` for local dev (gitignored; never commit secrets).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Imported FIRST by server.ts, for its side effect. It used to be a function server.ts called in its body — but ES
 * modules evaluate every import before the importing module's body runs, so a module that reads a setting when it
 * loads (brainClient.ts read SHINRAI_BRAIN_SEARCH_TIMEOUT_MS that way) saw the variable unset and fell back to its
 * default: the Brain search timeout in .env never applied, and grounding gave up after 5 s (2026-10-07: a cold
 * Japanese search took longer, and an AI reply draft was written with no sources). A variable already set in the
 * environment wins over the file, as before.
 */
import { existsSync, readFileSync } from "node:fs";
import { join } from "node:path";

export function loadLocalEnv(path = join(process.cwd(), ".env"), env: NodeJS.ProcessEnv = process.env): number {
    if (!existsSync(path)) return 0;
    let loaded = 0;
    for (const line of readFileSync(path, "utf8").split(/\r?\n/)) {
        const trimmed = line.trim();
        if (!trimmed || trimmed.startsWith("#")) continue;
        const eq = trimmed.indexOf("=");
        if (eq < 0) continue;
        const key = trimmed.slice(0, eq).trim();
        if (!key || key in env) continue;
        let val = trimmed.slice(eq + 1).trim();
        if ((val.startsWith('"') && val.endsWith('"')) || (val.startsWith("'") && val.endsWith("'"))) {
            val = val.slice(1, -1);
        }
        env[key] = val;
        loaded += 1;
    }
    return loaded;
}

loadLocalEnv();
