/**
 * localFirstStoreGuard.test.mts — file rows come from the BRANCHED store (D-006).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * The same mistake has now been made five times, and every instance failed the
 * same way: silently, and only on the desktop plane, where nobody is watching.
 *
 * Under `SHINRAI_LOCAL_FIRST` the file row is written to the workspace
 * `catalog.db` — routes/files.ts and routes/ingest.ts both branch on it, and
 * ingest.ts says so in its own comment ("File metadata SoR = workspace
 * catalog.db"). `openNs` resolves to Core's `shinrai.db`, which holds no file
 * rows on that plane. So `openNs(...).getFile()` returns null, the caller takes
 * its "not found" path, and the feature is simply absent. No error, no log line.
 *
 * Found by hand, in order:
 *   chats.ts            pinned document_id never validated → doc-scoping dead
 *   ocrPageVision.ts    hits never enriched → page vision produced NOTHING
 *   ocrPageVision.ts    blob row null → the isLocalFirst() branch below it unreachable
 *   ingest.ts           prior enrichment meta silently discarded
 *   recordExecutors.ts  a landed grade written where the cockpit does not read —
 *                       the teacher seals, the moat lands it, nothing appears
 *
 * That last one is the terminal step of the entire approve-then-send loop.
 *
 * A source scan rather than a runtime check, deliberately: the bug is invisible
 * at runtime unless you happen to be running local-first, which CI is not.
 */
import assert from "node:assert/strict";
import test from "node:test";
import { readdirSync, readFileSync, statSync } from "node:fs";
import { dirname, join, relative } from "node:path";
import { fileURLToPath } from "node:url";

const SRC = join(dirname(fileURLToPath(import.meta.url)), "..", "..", "src");

/** Methods whose rows move to the workspace catalog under local-first. */
const FILE_METHODS = ["getFile", "listFiles", "searchFiles", "insertFile", "deleteFile"];
const METHODS = FILE_METHODS.join("|");

/**
 * Call sites that are CORRECT with openNs, with the reason.
 *
 * Keep this list short and justified. A new entry is a claim that the data in
 * question genuinely lives in Core on both planes — not a way to silence the test.
 */
const ALLOWED: { file: string; why: string }[] = [
    {
        file: "routes/ingest.ts",
        why:
            "PRE-EXISTING and outside this workstream. Only ONE isLocalFirst() branch " +
            "exists in the file (the upload write), so its status/meta helpers operate " +
            "on Core while the row lives in the catalog — ingest status never updates " +
            "on the desktop plane. This is the SHARED ingest spine for all three " +
            "products and cannot be verified without the sidecar, so it is recorded " +
            "as E-012 rather than changed blind. Exempting the FILE, not the pattern.",
    },
    {
        file: "routes/meetings.ts",
        why:
            "PRE-EXISTING, same shape as ingest.ts and same reasoning: a Corporate " +
            "surface, unverifiable here without ASR, tracked as E-012. Not Education's " +
            "to fix in passing.",
    },
];

function walk(dir: string): string[] {
    return readdirSync(dir).flatMap((entry) => {
        const full = join(dir, entry);
        if (statSync(full).isDirectory()) return walk(full);
        return full.endsWith(".ts") ? [full] : [];
    });
}

/**
 * Every place a file-row method is reached through openNs, in either shape:
 *
 *   INLINE     openNs(t, p).getFile(id)
 *   ASSIGNED   const h = openNs(t, p);  …  h.insertFile({})
 *
 * The assigned shape matters more: 3 of the 5 real instances were written that
 * way, and the first version of this guard — which matched only the inline form
 * — called the tree clean while the terminal step of the moat loop was broken.
 * Handles from a BRANCHED helper (handleFor / openMirrorStore) are untouched;
 * only a direct `= openNs(` binding is a finding.
 */
function openNsFileAccesses(src: string): { method: string; line: number }[] {
    const hits: { method: string; line: number }[] = [];
    const lineOf = (i: number) => src.slice(0, i).split("\n").length;

    for (const m of src.matchAll(
        new RegExp(String.raw`openNs\([^)]*\)\s*\.\s*(${METHODS})\b`, "g"),
    )) {
        hits.push({ method: m[1], line: lineOf(m.index ?? 0) });
    }

    // Variables bound directly to openNs(...), including the declare-then-assign
    // form: `let h: X | null = null; … h = openNs(t, p);`
    const bound = new Set<string>();
    for (const m of src.matchAll(
        /(?:const|let|var)\s+([A-Za-z_$][\w$]*)[^=\n]*=\s*openNs\(/g,
    )) {
        bound.add(m[1]);
    }
    for (const m of src.matchAll(/^[ \t]*([A-Za-z_$][\w$]*)\s*=\s*openNs\(/gm)) {
        bound.add(m[1]);
    }

    for (const name of bound) {
        const esc = name.replace(/\$/g, "\\$&");
        for (const m of src.matchAll(
            new RegExp(String.raw`\b${esc}\s*[!?]?\s*\.\s*(${METHODS})\b`, "g"),
        )) {
            hits.push({ method: m[1], line: lineOf(m.index ?? 0) });
        }
    }
    return hits;
}

test("no source reads or writes a file row through openNs", () => {
    const offenders: string[] = [];
    for (const file of walk(SRC)) {
        const rel = relative(SRC, file).split("\\").join("/");
        if (ALLOWED.some((a) => a.file === rel)) continue;
        for (const hit of openNsFileAccesses(readFileSync(file, "utf8"))) {
            offenders.push(`${rel}:${hit.line} openNs(...).${hit.method}()`);
        }
    }
    assert.deepEqual(
        offenders,
        [],
        "file rows must come from openMirrorStore (or a branched handleFor) — " +
            "openNs finds nothing on the local-first plane and the caller fails silently: " +
            offenders.join(" | "),
    );
});

test("the guard catches BOTH shapes — it silently missed 3 of 5 when it did not", () => {
    // A guard that never fires is worse than none. This IS the regression: the
    // first version matched only the inline form, stayed green when the bug was
    // reintroduced into recordExecutors, and declared the tree clean.
    const inline = "const row = openNs(tenant, product).getFile(fileId);";
    const assigned = ["const h = openNs(tenantId, product);", "h.insertFile({ file_id: x });"].join(
        "\n",
    );
    const declaredThenAssigned = [
        "let h: ReturnType<typeof openNs> | null = null;",
        "h = openNs(tenant, product);",
        "const row = h!.getFile(id);",
    ].join("\n");

    assert.equal(openNsFileAccesses(inline).length, 1, "inline shape missed");
    assert.equal(openNsFileAccesses(assigned).length, 1, "assigned shape missed");
    assert.equal(
        openNsFileAccesses(declaredThenAssigned).length,
        1,
        "declare-then-assign shape missed",
    );
});

test("the guard stays quiet on the legitimate uses, which are the majority", () => {
    for (const ok of [
        // Core-only data (chats, drafts, runs) is correct on openNs.
        "const h = openNs(tenant, product);\nh.listChats();\nh.insertDraft({});",
        "const h = openMirrorStore(tenant, product);\nh.getFile(id);",
        "const h = handleFor(req, res);\nh.listFiles();",
    ]) {
        assert.deepEqual(openNsFileAccesses(ok), [], `false positive on: ${ok}`);
    }
});

test("every ALLOWED exemption carries a reason", () => {
    for (const a of ALLOWED) {
        assert.ok(a.why && a.why.length > 20, `${a.file} is exempted without a real reason`);
    }
});
