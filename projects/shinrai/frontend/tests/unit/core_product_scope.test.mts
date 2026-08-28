import assert from "node:assert/strict";
import { readdirSync, readFileSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { test } from "node:test";

import { FACTORY_ONLY_SEGMENTS } from "../../src/lib/product-routes.ts";

const frontendRoot = fileURLToPath(new URL("../..", import.meta.url));
const sourceRoots = [path.join(frontendRoot, "src"), path.join(frontendRoot, "../BE/src")];
const sourceExtensions = new Set([".css", ".js", ".mjs", ".ts", ".tsx"]);

/** Seed/demo fixtures are not shared runtime Core — they populate every SKU by design. */
const NOT_SHARED_RUNTIME = /(?:^|\/)seed(?:\/|$)/u;

function sourceFiles(root: string): string[] {
    return readdirSync(root, { withFileTypes: true }).flatMap((entry) => {
        const target = path.join(root, entry.name);
        if (entry.isDirectory()) return sourceFiles(target);
        return sourceExtensions.has(path.extname(entry.name)) ? [target] : [];
    });
}

/**
 * Repo-relative path, always POSIX-separated.
 *
 * `path.relative` yields backslashes on Windows. Comparing those against
 * `"src/lib/x.ts"` literals is a silent always-false — an assertion that can
 * never fail, on the platform this repo is developed on. See K-029.
 */
function relKey(file: string): string {
    return path.relative(frontendRoot, file).split(path.sep).join("/");
}

// ---------------------------------------------------------------------------
// What this gate protects
// ---------------------------------------------------------------------------
//
// FACTORY is SHINRAI's third product SKU, sharing the Core Next.js shell and
// Core BE with Corporate and Education (docs/architecture/frontend.md,
// docs/architecture/factory.md). Naming "factory" is therefore NOT a
// violation — it is a product-namespace value, exactly like "corporate" and
// "education", and it legitimately appears in product enums, route maps, db
// path resolvers, tenancy scoping and i18n.
//
// What must NOT happen is Factory *business logic* diffusing into shared Core
// infrastructure: the day `emailExecutors.ts`, `gbrainClient.ts`, `FilesView`
// or a grading surface imports a Factory module, Factory has stopped being a
// SKU and become a dependency of everything.
//
// So the ownership signal is the IMPORT, not the word. Shared Core may cross
// into Factory only at the bounded seams named below.
//
// Superseded assertions (retired 2026-08-28, recorded as K-028):
//   · "shared Core source permits only the Factory session bridge" — a
//     word-ban with a 6-file allowlist. Its premise (Factory is not a Core
//     product) was reversed on 2026-07-22 and re-documented on 2026-08-02.
//     58 files carry real ownership signals under it; no pattern narrowing
//     rescues a 6-file allowlist, and widening it to match would make the
//     gate vacuous.
//   · "retired Factory helper modules cannot return to shared Core" — all
//     three listed modules (`sketchCopilot.ts`, `drawingAttachments.ts`,
//     `drawingEmailHook.ts`) legitimately returned with the SKU. The list is
//     empty under the current architecture, and the assertion had never
//     actually run on Windows anyway (K-029).

/** The ownership signal: pulling Factory code into a module. */
const FACTORY_MODULE_IMPORT = /from\s*["'][^"']*(?:[Ff]actory|sketchCopilot)[^"']*["']/u;

/**
 * Asking "is the Factory lane switched on?" is not ownership.
 *
 * `factoryIntelligence/flag.ts` exports a capability predicate and nothing
 * else, so a shared module importing it is doing per-product dispatch — the
 * same category as reading the product enum — not taking on Factory logic.
 * This is deliberately narrower than seam-listing each caller: any shared
 * module may check the flag; none may import Factory behaviour.
 */
const FACTORY_CAPABILITY_FLAG = /from\s*["'][^"']*factoryIntelligence\/flag(?:\.ts)?["']/u;

/** Factory-module imports in a file, minus the capability-flag exemption. */
function ownsFactoryLogic(contents: string): boolean {
    const imports = contents.match(/from\s*["'][^"']*(?:[Ff]actory|sketchCopilot)[^"']*["']/gu) ?? [];
    return imports.some((line) => !FACTORY_CAPABILITY_FLAG.test(line));
}

/** Route segments the FE route map declares Factory-exclusive (single source of truth). */
const OWNED_SEGMENTS = [...FACTORY_ONLY_SEGMENTS].join("|");

/**
 * Files that ARE the Factory SKU. Owned by directory (`components/factory/`),
 * by a Factory-exclusive route segment, or by a `factory*` / `Factory*` /
 * `sketchCopilot` module name.
 *
 * Note the safe failure direction: dropping a segment from
 * `FACTORY_ONLY_SEGMENTS` moves those files into the shared set and makes this
 * gate STRICTER, never weaker.
 */
const FACTORY_OWNED = new RegExp(
    String.raw`(?:^|/)(?:[Ff]actory[A-Za-z0-9]*|${OWNED_SEGMENTS})(?:/|$)` +
        String.raw`|(?:^|/)[Ff]actory[A-Za-z0-9]*\.(?:ts|tsx)$` +
        String.raw`|(?:^|/)sketchCopilot\.ts$`,
    "u",
);

/**
 * The bounded seams: shared Core files allowed to import Factory modules,
 * each because it is the one place a three-SKU shell must dispatch per product.
 * Adding a sixth entry is an architectural decision, not a test fix.
 */
const FACTORY_SEAMS = new Set([
    // BE router mount — where the Factory routers join the Core app.
    "../BE/src/app.ts",
    // BE database bootstrap — per-product db path + Factory case schema.
    "../BE/src/db/shinraiDb.ts",
    // Shared assistant surfaces — Factory sample sketches / sketch copilot,
    // the one Factory capability the cross-SKU assistant chrome exposes.
    "src/app/(shell)/[product]/assistant/page.tsx",
    "src/components/dock/ShellAssistantDock.tsx",
    "src/components/pageAgent/PageAgentBar.tsx",
]);

function factoryImportersOutsideFactory(): string[] {
    return sourceRoots
        .flatMap((root) => sourceFiles(root))
        .map(relKey)
        .filter((rel) => !FACTORY_OWNED.test(rel) && !NOT_SHARED_RUNTIME.test(rel))
        .filter((rel) => ownsFactoryLogic(readFileSync(path.join(frontendRoot, rel), "utf8")));
}

test("Factory logic stays inside the Factory SKU — shared Core crosses over only at named seams", () => {
    assert.deepEqual(factoryImportersOutsideFactory().sort(), [...FACTORY_SEAMS].sort());
});

test("positive control: the ownership detector bites on an import and ignores a bare mention", () => {
    // The wall is breached — a shared Core module pulling in Factory code.
    assert.equal(FACTORY_MODULE_IMPORT.test(`import { runFactoryJob } from "@/lib/factoryPipeline";`), true);
    assert.equal(FACTORY_MODULE_IMPORT.test(`import { draft } from "../lib/sketchCopilot";`), true);
    assert.equal(FACTORY_MODULE_IMPORT.test(`import x from "./routes/factoryCases.ts";`), true);

    // Not ownership: a capability-flag check is per-product dispatch, but any
    // OTHER import from the same Factory package still is.
    assert.equal(ownsFactoryLogic(`import { isFactoryIntelligenceEnabled } from "../factoryIntelligence/flag.ts";`), false);
    assert.equal(ownsFactoryLogic(`import { runDrawing } from "../factoryIntelligence/drawing.ts";`), true);

    // Not ownership: the product-namespace value, a URL, a comment.
    assert.equal(ownsFactoryLogic(`const p: Product = "factory";`), false);
    assert.equal(ownsFactoryLogic(`// Corporate/Factory are no-ops here.`), false);
    assert.equal(ownsFactoryLogic(`await fetch("/agent/factory/jobs");`), false);

    // Zone detection: a factory* package directory is Factory-owned, shared dirs are not.
    assert.equal(FACTORY_OWNED.test("../BE/src/lib/factoryIntelligence/qa.ts"), true);
    assert.equal(FACTORY_OWNED.test("../BE/src/lib/brainIntelligence/search.ts"), false);

    // And the gate is measuring a real, non-empty population — a rule that
    // matched nothing would pass while proving nothing.
    assert.equal(FACTORY_SEAMS.size > 0, true);
    assert.equal(
        sourceRoots.flatMap((root) => sourceFiles(root)).map(relKey).some((rel) => FACTORY_OWNED.test(rel)),
        true,
    );
});

test("Factory bridge keeps the validated session HttpOnly and secure for same-origin proxy routes", () => {
    // NOTE: this bridge is currently dead code — its BE counterpart
    // `/auth/factory/session` no longer exists, so the launcher always fails
    // closed. Recorded as K-030; the file's cookie hygiene is pinned here
    // meanwhile so a revival cannot come back weaker.
    const route = readFileSync(
        path.join(frontendRoot, "src/app/api/factory/session/route.ts"),
        "utf8",
    );
    assert.match(route, /auth\/factory\/session/u);
    assert.match(route, /httpOnly:\s*true/u);
    assert.match(route, /secure:\s*process\.env\.NODE_ENV === "production"/u);
    assert.match(route, /path:\s*"\/"/u);
    assert.doesNotMatch(route, /NEXT_PUBLIC|localStorage|sessionStorage/u);
});

test("Factory's Core launcher is not overridden by a legacy external redirect", () => {
    const config = readFileSync(path.join(frontendRoot, "next.config.ts"), "utf8");
    assert.doesNotMatch(config, /factory\.shristyverse\.com/u);
    assert.doesNotMatch(config, /async redirects\(\)/u);
});
