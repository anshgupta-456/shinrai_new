/* INSPECTOR:FILE — temporary developer surface. Remove with ops/remove-inspector.sh.
 *
 * Containment test for the Pipeline Inspector.
 *
 * The Inspector is temporary by design and must stay trivially deletable. The
 * Engineering Trace surface shows what happens without this guard: 289 lines of
 * `trace-*` rules are inlined in globals.css, so deleting that feature would
 * leave orphan CSS behind forever.
 *
 * These assertions encode the removal contract:
 *   1. everything the Inspector owns lives in its two directories
 *   2. no product code imports it — deletion can never break the operator UI
 *   3. it adds nothing to shared files (globals.css, coreClient.ts, sketch page)
 *   4. the removal script exists and targets exactly what the Inspector owns
 *
 * If any of these go red, removal has stopped being a `rm -rf` and someone needs
 * to put the leak back inside the boundary.
 */
import assert from "node:assert/strict";
import { existsSync, readdirSync, readFileSync, statSync } from "node:fs";
import path from "node:path";
import test from "node:test";

const FE = path.join(import.meta.dirname, "../..");
const REPO = path.join(FE, "../../..");

const OWNED_DIRS = [
    path.join(FE, "src/app/(shell)/[product]/inspector"),
    path.join(FE, "src/app/(shell)/[product]/benchmark"),
    path.join(FE, "src/components/inspector"),
];

function walk(dir: string): string[] {
    if (!existsSync(dir)) return [];
    return readdirSync(dir).flatMap((entry) => {
        const full = path.join(dir, entry);
        return statSync(full).isDirectory() ? walk(full) : [full];
    });
}

/** Every source file under the frontend that is NOT owned by the Inspector. */
function productSources(): string[] {
    const owned = OWNED_DIRS.map((d) => path.resolve(d));
    return [...walk(path.join(FE, "src")), ...walk(path.join(FE, "tests"))]
        .filter((f) => /\.(ts|tsx|mts|css)$/u.test(f))
        .filter((f) => !owned.some((o) => path.resolve(f).startsWith(o)))
        // the containment test itself necessarily names the Inspector
        .filter((f) => !f.endsWith("inspector_containment.test.mts"));
}

test("Inspector: every file it owns lives in its two directories", () => {
    for (const dir of OWNED_DIRS) {
        assert.ok(existsSync(dir), `missing owned directory: ${dir}`);
    }
    const owned = OWNED_DIRS.flatMap(walk);
    assert.ok(owned.length >= 3, "expected the route, the component and its CSS module");
    for (const file of owned) {
        const body = readFileSync(file, "utf8");
        assert.match(
            body,
            /INSPECTOR:FILE/u,
            `${path.basename(file)} is missing the INSPECTOR:FILE removal marker`,
        );
    }
});

/** The ONE product file allowed to reference the Inspector, and only inside fences. */
const EMBED_HOST = path.join(FE, "src/app/(shell)/[product]/sketch/page.tsx");

/** Strip INSPECTOR:BEGIN..INSPECTOR:END blocks — what the removal script does. */
function stripFences(body: string): string {
    const out: string[] = [];
    let inside = false;
    for (const line of body.split(/\r?\n/u)) {
        if (line.includes("INSPECTOR:BEGIN")) { inside = true; continue; }
        if (line.includes("INSPECTOR:END")) { inside = false; continue; }
        if (!inside) out.push(line);
    }
    return out.join("\n");
}

test("Inspector: no product code imports it, except the fenced Sketch embed", () => {
    for (const file of productSources()) {
        const body = readFileSync(file, "utf8");
        if (path.resolve(file) === path.resolve(EMBED_HOST)) continue;
        assert.doesNotMatch(
            body,
            /components\/inspector/u,
            `${path.relative(FE, file)} imports the Inspector — deleting it would break this file`,
        );
    }
});

test("Inspector: the Sketch embed lives ENTIRELY inside balanced fences", () => {
    const body = readFileSync(EMBED_HOST, "utf8");
    const begins = (body.match(/INSPECTOR:BEGIN/gu) ?? []).length;
    const ends = (body.match(/INSPECTOR:END/gu) ?? []).length;
    assert.ok(begins > 0, "Sketch embed is missing its INSPECTOR:BEGIN fence");
    assert.equal(begins, ends, "unbalanced INSPECTOR fences — removal would corrupt the file");

    // The load-bearing assertion: with the fences stripped, NOTHING referencing
    // the Inspector may survive. If this fails, `remove-inspector.sh` would leave
    // a dangling import or JSX behind and the page would not compile.
    const stripped = stripFences(body);
    for (const needle of [/components\/inspector/u, /PipelineFlow/u, /inspectorEnabled/u, /FACTORY_INSPECTOR/u]) {
        assert.doesNotMatch(
            stripped,
            needle,
            `${needle} survives fence-stripping — it must move inside an INSPECTOR:BEGIN/END block`,
        );
    }
});

test("Inspector: adds no styles to globals.css", () => {
    const globals = readFileSync(path.join(FE, "src/app/globals.css"), "utf8");
    assert.doesNotMatch(globals, /inspector/iu, "Inspector styles leaked into globals.css");
});

test("Inspector: adds nothing to the shared API client", () => {
    const body = readFileSync(path.join(FE, "src/lib/coreClient.ts"), "utf8");
    assert.doesNotMatch(
        body,
        /inspector/iu,
        "coreClient.ts gained an Inspector reference — keep the surface self-contained",
    );
});

test("Inspector: the removal script exists and targets exactly what it owns", () => {
    const script = path.join(REPO, "ops/remove-inspector.sh");
    assert.ok(existsSync(script), "ops/remove-inspector.sh is missing — removability is unproven");
    const body = readFileSync(script, "utf8");
    for (const fragment of [
        "src/app/(shell)/[product]/inspector",
        "src/app/(shell)/[product]/benchmark",
        "src/components/inspector",
        "tests/unit/inspector_containment.test.mts",
        "ops/remove-inspector.sh",
    ]) {
        assert.ok(body.includes(fragment), `removal script does not remove ${fragment}`);
    }
    // and it must strip the fenced Sketch embed, not just delete directories
    assert.ok(
        body.includes("sketch/page.tsx"),
        "removal script does not strip the fenced Sketch embed",
    );
    assert.ok(
        body.includes("INSPECTOR:BEGIN/,/INSPECTOR:END"),
        "removal script has no fence-stripping rule",
    );
});
