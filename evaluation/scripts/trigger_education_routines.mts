/**
 * trigger_education_routines.mts — one-shot live call of runEducationRoutinesOnce.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Loads Core's local .env the same way server.ts does, then runs ONE Education
 * overnight pass. Does not enable the scheduled loop. Does not approve anything.
 *
 *   npx tsx scripts/trigger_education_routines.mts --tenant <id> --max 1 --min-age 0
 *
 * cwd may be evaluation/; we chdir into projects/shinrai/BE before importing Core.
 */
import { existsSync, readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

function arg(name: string, fallback?: string): string {
    const i = process.argv.indexOf(`--${name}`);
    const v = i >= 0 ? process.argv[i + 1] : fallback;
    if (!v) {
        throw new Error(`missing --${name}`);
    }
    return v;
}

function loadLocalEnv(beRoot: string): void {
    const path = join(beRoot, ".env");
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

const here = dirname(fileURLToPath(import.meta.url));
const repo = join(here, "..", "..");
const beRoot = join(repo, "projects", "shinrai", "BE");
process.chdir(beRoot);
loadLocalEnv(beRoot);

const tenant = arg("tenant");
const maxPerRun = Number(arg("max", "1"));
const minAgeMinutes = Number(arg("min-age", "0"));
const onlyI = process.argv.indexOf("--only");
const onlySubmissionId = onlyI >= 0 ? process.argv[onlyI + 1] : undefined;

const { runEducationRoutinesOnce } = await import(
    new URL("../../projects/shinrai/BE/src/lib/educationRoutines.ts", import.meta.url).href
);

const report = await runEducationRoutinesOnce(tenant, "education", {
    maxPerRun,
    minAgeMinutes,
    onlySubmissionId,
});
process.stdout.write(`${JSON.stringify(report)}\n`);
