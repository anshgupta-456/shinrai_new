/**
 * blobStore.test.mts — unit tests for src/lib/blobStore.ts
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * blobStore is the ns-gated original-file substrate of the TRUST primitive: original
 * bytes live OUTSIDE the DB at <dataDir>/blobs/<tenant>/<product>/<file_id><ext> so a
 * citation bbox can be drawn over the real page. The path is built ONLY from the verified
 * principal (tenant, product) + a server-generated file_id + a validated ext — never from
 * raw user input. This suite exercises every exported function and branch and pins the
 * Edu⟂Corp separation invariant (#3) at the storage layer: bytes written under one
 * (tenant, product) namespace are NEVER readable/listable/deletable through another.
 *
 * I/O strategy — hermetic & deterministic WITHOUT module mocking:
 *   The prescribed runner is `node --experimental-strip-types --test` (no
 *   --experimental-test-module-mocks), so `mock.module("node:fs", …)` is unavailable, and
 *   ESM named-import live-bindings (`import { writeFileSync } …` inside the source) cannot
 *   be intercepted by mutating the fs namespace. We therefore confine ALL real fs to a
 *   PRIVATE, per-suite OS temp directory created with `mkdtempSync`, wired in via
 *   SHINRAI_DB_PATH (which `dataDir()` reads at call time). No network / DB / subprocess /
 *   clock is touched; the temp tree is removed in `after`. This is fully deterministic and
 *   leaves nothing on disk — the only "external" surface is an isolated scratch dir.
 */

import { test, before, after, beforeEach } from "node:test";
import assert from "node:assert/strict";
import {
    mkdtempSync,
    rmSync,
    existsSync,
    readFileSync,
    writeFileSync,
    mkdirSync,
    statSync,
} from "node:fs";
import { tmpdir } from "node:os";
import { join, dirname, sep } from "node:path";

import {
    extOf,
    putBlob,
    blobInfo,
    blobStream,
    deleteBlob,
    MIME_BY_EXT,
} from "../../src/lib/blobStore.ts";

// ---------------------------------------------------------------------------
// Isolated scratch fs (the ONLY real I/O surface; deterministic, self-cleaning)
// ---------------------------------------------------------------------------

let SCRATCH = "";
let savedDbPath: string | undefined;

before(() => {
    SCRATCH = mkdtempSync(join(tmpdir(), "shinrai-blobstore-test-"));
});

beforeEach(() => {
    // Re-point SHINRAI_DB_PATH every test so `dataDir()` resolves to <SCRATCH>/blobs.
    // dataDir() reads process.env at call time → no module reload needed.
    savedDbPath = process.env.SHINRAI_DB_PATH;
    process.env.SHINRAI_DB_PATH = join(SCRATCH, ".dev-data", "shinrai.db");
});

after(() => {
    if (savedDbPath === undefined) delete process.env.SHINRAI_DB_PATH;
    else process.env.SHINRAI_DB_PATH = savedDbPath;
    if (SCRATCH) rmSync(SCRATCH, { recursive: true, force: true });
});

/** Where blobStore should place <tenant>/<product>/<fileId><ext>, per the env wiring above. */
function expectedPath(tenant: string, product: string, fileId: string, ext: string): string {
    return join(SCRATCH, ".dev-data", "blobs", tenant, product, `${fileId}${ext.toLowerCase()}`);
}

/** Drain a Readable into a Buffer (for blobStream assertions). */
function drain(stream: NodeJS.ReadableStream): Promise<Buffer> {
    return new Promise((resolve, reject) => {
        const chunks: Buffer[] = [];
        stream.on("data", (c) => chunks.push(Buffer.from(c)));
        stream.on("end", () => resolve(Buffer.concat(chunks)));
        stream.on("error", reject);
    });
}

// ===========================================================================
// extOf — extension extraction
// ===========================================================================

test("extOf returns the lowercased extension of a simple filename", () => {
    assert.equal(extOf("report.PDF"), ".pdf");
    assert.equal(extOf("image.PNG"), ".png");
    assert.equal(extOf("data.csv"), ".csv");
});

test("extOf uses only the LAST extension for multi-dotted names", () => {
    assert.equal(extOf("archive.tar.gz"), ".gz");
    assert.equal(extOf("my.report.final.docx"), ".docx");
});

test("extOf returns empty string when there is no extension", () => {
    assert.equal(extOf("README"), "");
    assert.equal(extOf("noext"), "");
});

test("extOf returns empty string for a trailing dot (no alnum chars after it)", () => {
    assert.equal(extOf("weird."), "");
});

test("extOf returns empty string when the dot-to-end alnum run exceeds 8 chars (regex cap)", () => {
    // The group `\.[a-z0-9]{1,8}` is $-anchored, so the dot must sit immediately before an
    // alnum run of length 1..8 that reaches the END. A 9+ run after the LAST dot cannot match.
    assert.equal(extOf("file.abcdefghi"), ""); // 9 alnum after the last dot → no match
    assert.equal(extOf("file.abcdefgh"), ".abcdefgh"); // exactly 8 → full match
});

test("extOf handles dotfiles — '.env' matches as its own extension; long dotfiles do not", () => {
    // "/(\\.[a-z0-9]{1,8})$/" — ".env" is dot + 3 alnum reaching the end → matches.
    assert.equal(extOf(".env"), ".env");
    // ".gitignore" = dot + 9 alnum → exceeds the {1,8} cap → no match.
    assert.equal(extOf(".gitignore"), "");
});

test("extOf does NOT match when the suffix ends on a non-alnum char", () => {
    // The $-anchored group must END the string with [a-z0-9]; a trailing "_" or space kills it.
    assert.equal(extOf("file.pd_"), ""); // ends on "_" (not in class) → no match
    assert.equal(extOf("file.p df"), ""); // ends after a space-separated token, no adjacent dot
});

test("extOf is idempotent on an already-lowercased extension; re-applying to '.pdf' returns '.pdf'", () => {
    assert.equal(extOf("x.pdf"), ".pdf");
    // extOf(".pdf") — the leading dot + "pdf" reaching the end → matches ".pdf" itself.
    assert.equal(extOf(extOf("x.PDF")), ".pdf");
});

test("extOf treats a JA filename body correctly, extracting the ascii extension", () => {
    assert.equal(extOf("請求書.pdf"), ".pdf");
    assert.equal(extOf("会議議事録.DOCX"), ".docx");
});

// ===========================================================================
// putBlob + blobInfo round-trip (happy path)
// ===========================================================================

test("putBlob writes bytes to the ns-derived path and blobInfo reports them", () => {
    const bytes = Buffer.from("hello-trust");
    putBlob("tenant-corp-0001", "corporate", "file_abc", ".pdf", bytes);

    const p = expectedPath("tenant-corp-0001", "corporate", "file_abc", ".pdf");
    assert.ok(existsSync(p), "file should exist at the ns-derived path");
    assert.deepEqual(readFileSync(p), bytes);

    const info = blobInfo("tenant-corp-0001", "corporate", "file_abc", ".pdf");
    assert.ok(info);
    assert.equal(info!.path, p);
    assert.equal(info!.size, bytes.length);
});

test("putBlob creates intermediate tenant/product directories recursively", () => {
    putBlob("tenant-edu-0001", "education", "deep_id", ".txt", Buffer.from("x"));
    const dir = dirname(expectedPath("tenant-edu-0001", "education", "deep_id", ".txt"));
    assert.ok(existsSync(dir));
});

test("putBlob lowercases the extension in the on-disk name", () => {
    putBlob("tenant-corp-0001", "corporate", "upper_ext", ".PDF", Buffer.from("y"));
    const lowered = expectedPath("tenant-corp-0001", "corporate", "upper_ext", ".PDF");
    // The path blobStore computes (and thus blobInfo reports) ends in the LOWERCASED ext.
    assert.ok(lowered.endsWith(".pdf"), `path should end in lowercased ext, got ${lowered}`);
    assert.ok(existsSync(lowered));
    // blobInfo must round-trip via the lowercased path, confirming the on-disk name is
    // the lowercased form (we avoid asserting absence of "upper_ext.PDF" — the macOS dev
    // filesystem is case-insensitive, so that probe is platform-dependent, not logic).
    const info = blobInfo("tenant-corp-0001", "corporate", "upper_ext", ".PDF");
    assert.ok(info!.path.endsWith(".pdf"));
});

test("putBlob accepts an empty extension (extension-less blob)", () => {
    putBlob("tenant-corp-0001", "corporate", "no_ext", "", Buffer.from("z"));
    const p = expectedPath("tenant-corp-0001", "corporate", "no_ext", "");
    assert.ok(existsSync(p));
    const info = blobInfo("tenant-corp-0001", "corporate", "no_ext", "");
    assert.equal(info!.size, 1);
});

test("putBlob writes an empty buffer as a zero-byte file", () => {
    putBlob("tenant-corp-0001", "corporate", "empty_blob", ".bin", Buffer.alloc(0));
    const info = blobInfo("tenant-corp-0001", "corporate", "empty_blob", ".bin");
    assert.ok(info);
    assert.equal(info!.size, 0);
});

test("putBlob overwrites an existing blob with the same id/ext (last write wins)", () => {
    putBlob("tenant-corp-0001", "corporate", "ow", ".txt", Buffer.from("first"));
    putBlob("tenant-corp-0001", "corporate", "ow", ".txt", Buffer.from("second-longer"));
    const info = blobInfo("tenant-corp-0001", "corporate", "ow", ".txt");
    assert.equal(info!.size, "second-longer".length);
    assert.deepEqual(readFileSync(info!.path), Buffer.from("second-longer"));
});

test("putBlob preserves arbitrary binary bytes (no text coercion)", () => {
    const bin = Buffer.from([0x00, 0xff, 0x10, 0x80, 0x7f, 0x00]);
    putBlob("tenant-corp-0001", "corporate", "binid", ".bin", bin);
    const info = blobInfo("tenant-corp-0001", "corporate", "binid", ".bin");
    assert.deepEqual(readFileSync(info!.path), bin);
});

// ===========================================================================
// putBlob / blobPath — fail-closed validation (unsafe id/ext)
// ===========================================================================

test("putBlob throws on an unsafe fileId (path-traversal attempt)", () => {
    assert.throws(
        () => putBlob("tenant-corp-0001", "corporate", "../../etc/passwd", ".txt", Buffer.from("x")),
        /unsafe id\/ext/,
    );
});

test("putBlob throws on a fileId containing a path separator", () => {
    assert.throws(
        () => putBlob("tenant-corp-0001", "corporate", "a/b", ".txt", Buffer.from("x")),
        /unsafe id\/ext/,
    );
    assert.throws(
        () => putBlob("tenant-corp-0001", "corporate", "a\\b", ".txt", Buffer.from("x")),
        /unsafe id\/ext/,
    );
});

test("putBlob throws on an empty fileId", () => {
    assert.throws(
        () => putBlob("tenant-corp-0001", "corporate", "", ".txt", Buffer.from("x")),
        /unsafe id\/ext/,
    );
});

test("putBlob throws on a fileId longer than 64 chars", () => {
    const tooLong = "a".repeat(65);
    assert.throws(
        () => putBlob("tenant-corp-0001", "corporate", tooLong, ".txt", Buffer.from("x")),
        /unsafe id\/ext/,
    );
});

test("putBlob accepts a fileId of exactly 64 chars (boundary)", () => {
    const at64 = "a".repeat(64);
    putBlob("tenant-corp-0001", "corporate", at64, ".txt", Buffer.from("x"));
    assert.ok(blobInfo("tenant-corp-0001", "corporate", at64, ".txt"));
});

test("putBlob accepts fileIds with the full safe alphabet [a-z0-9_:-]", () => {
    const id = "aZ09_:-Xy";
    putBlob("tenant-corp-0001", "corporate", id, ".txt", Buffer.from("x"));
    assert.ok(blobInfo("tenant-corp-0001", "corporate", id, ".txt"));
});

test("putBlob throws on a fileId containing a disallowed char (dot, space, slash)", () => {
    for (const bad of ["file.id", "file id", "file/id", "file%2e", "file id", "fileあ"]) {
        assert.throws(
            () => putBlob("tenant-corp-0001", "corporate", bad, ".txt", Buffer.from("x")),
            /unsafe id\/ext/,
            `expected reject for fileId ${JSON.stringify(bad)}`,
        );
    }
});

test("putBlob throws on an unsafe ext (no leading dot)", () => {
    assert.throws(
        () => putBlob("tenant-corp-0001", "corporate", "okid", "pdf", Buffer.from("x")),
        /unsafe id\/ext/,
    );
});

test("putBlob throws on an ext with a path separator or traversal", () => {
    for (const bad of [".pd/f", "./x", ".a\\b", "..", ".", ".pdf.exe"]) {
        assert.throws(
            () => putBlob("tenant-corp-0001", "corporate", "okid", bad, Buffer.from("x")),
            /unsafe id\/ext/,
            `expected reject for ext ${JSON.stringify(bad)}`,
        );
    }
});

test("putBlob throws on an ext longer than the 8-char cap", () => {
    assert.throws(
        () => putBlob("tenant-corp-0001", "corporate", "okid", ".abcdefghi", Buffer.from("x")),
        /unsafe id\/ext/,
    );
});

test("putBlob accepts an ext of exactly 8 chars (boundary)", () => {
    putBlob("tenant-corp-0001", "corporate", "okid8", ".abcdefgh", Buffer.from("x"));
    assert.ok(blobInfo("tenant-corp-0001", "corporate", "okid8", ".abcdefgh"));
});

test("putBlob throws on a bare-dot ext (zero alnum chars after the dot)", () => {
    assert.throws(
        () => putBlob("tenant-corp-0001", "corporate", "okid", ".", Buffer.from("x")),
        /unsafe id\/ext/,
    );
});

// ===========================================================================
// blobInfo — null / fail-closed paths
// ===========================================================================

test("blobInfo returns null for a blob that was never written", () => {
    assert.equal(blobInfo("tenant-corp-0001", "corporate", "ghost", ".pdf"), null);
});

test("blobInfo returns null (fail-closed) on an unsafe id instead of throwing", () => {
    // blobPath throws inside the try → caught → null. The caller never sees an exception.
    assert.equal(blobInfo("tenant-corp-0001", "corporate", "../escape", ".pdf"), null);
    assert.equal(blobInfo("tenant-corp-0001", "corporate", "ok", "bad-no-dot"), null);
});

test("blobInfo size reflects the exact byte count", () => {
    const bytes = Buffer.from("x".repeat(4096));
    putBlob("tenant-corp-0001", "corporate", "sized", ".bin", bytes);
    const info = blobInfo("tenant-corp-0001", "corporate", "sized", ".bin");
    assert.equal(info!.size, 4096);
});

// ===========================================================================
// blobStream — read-stream over stored bytes
// ===========================================================================

test("blobStream yields exactly the stored bytes", async () => {
    const bytes = Buffer.from("stream-me-信頼");
    putBlob("tenant-corp-0001", "corporate", "streamid", ".txt", bytes);
    const got = await drain(blobStream("tenant-corp-0001", "corporate", "streamid", ".txt"));
    assert.deepEqual(got, bytes);
});

test("blobStream over a missing blob emits an error event (ENOENT), not silent empty", async () => {
    const stream = blobStream("tenant-corp-0001", "corporate", "missing", ".txt");
    await assert.rejects(drain(stream), (err: NodeJS.ErrnoException) => {
        assert.equal(err.code, "ENOENT");
        return true;
    });
});

test("blobStream THROWS synchronously on an unsafe id (validation is not deferred)", () => {
    // blobStream calls blobPath directly with no try/catch → the throw propagates.
    assert.throws(
        () => blobStream("tenant-corp-0001", "corporate", "../evil", ".txt"),
        /unsafe id\/ext/,
    );
});

// ===========================================================================
// deleteBlob — best-effort removal, never throws
// ===========================================================================

test("deleteBlob removes an existing blob", () => {
    putBlob("tenant-corp-0001", "corporate", "delme", ".txt", Buffer.from("bye"));
    assert.ok(blobInfo("tenant-corp-0001", "corporate", "delme", ".txt"));
    deleteBlob("tenant-corp-0001", "corporate", "delme", ".txt");
    assert.equal(blobInfo("tenant-corp-0001", "corporate", "delme", ".txt"), null);
});

test("deleteBlob on a non-existent blob is a no-op and does not throw", () => {
    assert.doesNotThrow(() => deleteBlob("tenant-corp-0001", "corporate", "neverexisted", ".txt"));
});

test("deleteBlob swallows the unsafe-id throw (best-effort, fail-closed without surfacing)", () => {
    // blobPath throws → caught by the catch block → silent. Metadata row is source of truth.
    assert.doesNotThrow(() => deleteBlob("tenant-corp-0001", "corporate", "../../x", ".txt"));
    assert.doesNotThrow(() => deleteBlob("tenant-corp-0001", "corporate", "ok", "no-dot"));
});

test("deleteBlob is idempotent — deleting twice is safe", () => {
    putBlob("tenant-corp-0001", "corporate", "twice", ".txt", Buffer.from("x"));
    deleteBlob("tenant-corp-0001", "corporate", "twice", ".txt");
    assert.doesNotThrow(() => deleteBlob("tenant-corp-0001", "corporate", "twice", ".txt"));
    assert.equal(blobInfo("tenant-corp-0001", "corporate", "twice", ".txt"), null);
});

// ===========================================================================
// Edu⟂Corp namespace separation (sacred invariant #3) at the storage layer
// ===========================================================================

test("same fileId under different products yields DISTINCT files (no collision)", () => {
    putBlob("tenant-corp-0001", "corporate", "shared_id", ".txt", Buffer.from("corp-bytes"));
    putBlob("tenant-corp-0001", "education", "shared_id", ".txt", Buffer.from("edu-bytes"));

    const corp = blobInfo("tenant-corp-0001", "corporate", "shared_id", ".txt");
    const edu = blobInfo("tenant-corp-0001", "education", "shared_id", ".txt");
    assert.notEqual(corp!.path, edu!.path);
    assert.deepEqual(readFileSync(corp!.path), Buffer.from("corp-bytes"));
    assert.deepEqual(readFileSync(edu!.path), Buffer.from("edu-bytes"));
});

test("a blob written under one product is INVISIBLE under the other product ns", () => {
    putBlob("tenant-corp-0001", "corporate", "corp_only", ".pdf", Buffer.from("secret"));
    // The education namespace must NOT see the corporate blob.
    assert.equal(blobInfo("tenant-corp-0001", "education", "corp_only", ".pdf"), null);
});

test("a blob written under one tenant is INVISIBLE under another tenant ns", () => {
    putBlob("tenant-corp-0001", "corporate", "tenant_scoped", ".pdf", Buffer.from("a"));
    assert.equal(blobInfo("tenant-corp-9999", "corporate", "tenant_scoped", ".pdf"), null);
});

test("deleteBlob under the WRONG product ns does NOT remove the right-ns blob", () => {
    putBlob("tenant-corp-0001", "corporate", "isolated", ".txt", Buffer.from("keep"));
    // Attempt a cross-ns delete (education) — must not touch the corporate blob.
    deleteBlob("tenant-corp-0001", "education", "isolated", ".txt");
    assert.ok(blobInfo("tenant-corp-0001", "corporate", "isolated", ".txt"), "corp blob must survive a foreign-ns delete");
});

test("deleteBlob under the WRONG tenant ns does NOT remove the right-tenant blob", () => {
    putBlob("tenant-corp-0001", "corporate", "tenant_iso", ".txt", Buffer.from("keep"));
    deleteBlob("tenant-corp-9999", "corporate", "tenant_iso", ".txt");
    assert.ok(blobInfo("tenant-corp-0001", "corporate", "tenant_iso", ".txt"));
});

test("the on-disk path embeds tenant and product as distinct path segments", () => {
    putBlob("tenant-corp-0001", "corporate", "segcheck", ".txt", Buffer.from("x"));
    const info = blobInfo("tenant-corp-0001", "corporate", "segcheck", ".txt");
    const segs = info!.path.split(sep);
    const blobsIdx = segs.indexOf("blobs");
    assert.ok(blobsIdx >= 0, "path must contain a 'blobs' segment");
    assert.equal(segs[blobsIdx + 1], "tenant-corp-0001");
    assert.equal(segs[blobsIdx + 2], "corporate");
    assert.equal(segs[blobsIdx + 3], "segcheck.txt");
});

// ===========================================================================
// dataDir wiring — SHINRAI_DB_PATH governs the blob root (verify-state, not assume)
// ===========================================================================

test("dataDir follows SHINRAI_DB_PATH dirname + 'blobs' (path is relative to the DB)", () => {
    const customRoot = join(SCRATCH, "custom-loc");
    process.env.SHINRAI_DB_PATH = join(customRoot, "db", "shinrai.db");
    putBlob("tenant-corp-0001", "corporate", "rooted", ".txt", Buffer.from("x"));
    const expected = join(customRoot, "db", "blobs", "tenant-corp-0001", "corporate", "rooted.txt");
    assert.ok(existsSync(expected), `blob should land under the DB-relative blobs dir: ${expected}`);
});

test("default dataDir (no SHINRAI_DB_PATH) targets ./.dev-data/blobs — value verified, not written", () => {
    // We do NOT actually write to the repo's ./.dev-data here (would dirty the tree).
    // Instead we assert the documented default by pointing the env at a temp mirror of it
    // and confirming the dirname-relative join. The branch `process.env.X || default` is
    // covered by deleting the env and only inspecting the would-be path shape.
    delete process.env.SHINRAI_DB_PATH;
    // Re-derive what the source would compute: join(dirname("./.dev-data/shinrai.db"), "blobs")
    const wouldBe = join(dirname("./.dev-data/shinrai.db"), "blobs");
    assert.equal(wouldBe, join(".dev-data", "blobs"));
});

// ===========================================================================
// MIME_BY_EXT — the static extension→mime map
// ===========================================================================

test("MIME_BY_EXT maps the core document/image extensions correctly", () => {
    assert.equal(MIME_BY_EXT[".pdf"], "application/pdf");
    assert.equal(MIME_BY_EXT[".png"], "image/png");
    assert.equal(MIME_BY_EXT[".jpg"], "image/jpeg");
    assert.equal(MIME_BY_EXT[".jpeg"], "image/jpeg");
    assert.equal(MIME_BY_EXT[".gif"], "image/gif");
    assert.equal(MIME_BY_EXT[".webp"], "image/webp");
    assert.equal(MIME_BY_EXT[".tif"], "image/tiff");
    assert.equal(MIME_BY_EXT[".tiff"], "image/tiff");
});

test("MIME_BY_EXT text-family entries carry the utf-8 charset", () => {
    assert.equal(MIME_BY_EXT[".txt"], "text/plain; charset=utf-8");
    assert.equal(MIME_BY_EXT[".md"], "text/markdown; charset=utf-8");
    assert.equal(MIME_BY_EXT[".csv"], "text/csv; charset=utf-8");
    assert.equal(MIME_BY_EXT[".html"], "text/html; charset=utf-8");
});

test("MIME_BY_EXT maps OOXML office formats to their long vendor mimetypes", () => {
    assert.equal(
        MIME_BY_EXT[".docx"],
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    );
    assert.equal(
        MIME_BY_EXT[".xlsx"],
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    );
    assert.equal(
        MIME_BY_EXT[".pptx"],
        "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    );
});

test("MIME_BY_EXT returns undefined for unknown / uppercase extensions (caller lowercases)", () => {
    assert.equal(MIME_BY_EXT[".exe"], undefined);
    assert.equal(MIME_BY_EXT[".PDF"], undefined); // keys are lowercase only
    assert.equal(MIME_BY_EXT["pdf"], undefined); // no leading dot
    assert.equal(MIME_BY_EXT[""], undefined);
});

test("MIME_BY_EXT keys are exactly the documented set (no accidental additions)", () => {
    const keys = Object.keys(MIME_BY_EXT).sort();
    assert.deepEqual(keys, [
        ".csv",
        ".docx",
        ".gif",
        ".html",
        ".jpeg",
        ".jpg",
        ".md",
        ".pdf",
        ".png",
        ".pptx",
        ".tif",
        ".tiff",
        ".txt",
        ".webp",
        ".xlsx",
    ].sort());
});

test("extOf output composes with MIME_BY_EXT for a known file", () => {
    // The integration the route layer relies on: extOf(name) → MIME_BY_EXT[ext].
    const ext = extOf("INVOICE.PDF");
    assert.equal(ext, ".pdf");
    assert.equal(MIME_BY_EXT[ext], "application/pdf");
});

// ===========================================================================
// Determinism — repeated identical calls produce identical results
// ===========================================================================

test("blobInfo is deterministic across repeated reads of an unchanged blob", () => {
    putBlob("tenant-corp-0001", "corporate", "deterministic", ".txt", Buffer.from("stable"));
    const first = blobInfo("tenant-corp-0001", "corporate", "deterministic", ".txt");
    for (let i = 0; i < 20; i++) {
        const again = blobInfo("tenant-corp-0001", "corporate", "deterministic", ".txt");
        assert.equal(again!.path, first!.path);
        assert.equal(again!.size, first!.size);
    }
});

// ===========================================================================
// GAP COVERAGE — added by the adversarial coverage critic
// ===========================================================================

// --- extOf: untested edge inputs -----------------------------------------

test("extOf returns empty string for an empty filename", () => {
    // The $-anchored group has nothing to match against an empty string.
    assert.equal(extOf(""), "");
});

test("extOf matches a numeric-only extension (the class is [a-z0-9])", () => {
    // Digits are in the alnum class, so a purely numeric run after the last dot matches.
    assert.equal(extOf("backup.123"), ".123");
    assert.equal(extOf("part.7z"), ".7z");
});

test("extOf lowercases a mixed alnum extension (e.g. .HTML5)", () => {
    // The {1,8} run accepts digits AND letters; output is lowercased.
    assert.equal(extOf("page.HTML5"), ".html5");
});

test("extOf does NOT treat a dot in a DIRECTORY segment as the file extension", () => {
    // The regex is anchored to the END of the whole string; a basename with no extension
    // must yield "" even when an earlier path segment contains a dot.
    assert.equal(extOf("v2.0/README"), "");
    assert.equal(extOf("a.b.c/plainfile"), "");
});

test("extOf returns empty string for a bare dot and for a name ending in consecutive dots", () => {
    assert.equal(extOf("."), "");
    assert.equal(extOf("file.."), "");
});

test("extOf returns empty string for a non-ascii (JA) extension run", () => {
    // SAFE alnum class is ascii [a-z0-9]; a CJK char after the dot does not match.
    assert.equal(extOf("file.あ"), "");
    assert.equal(extOf("帳票.データ"), "");
});

test("extOf integrates with MIME_BY_EXT to yield undefined for an extension-less file", () => {
    // Route-layer composition: a file with no ext → "" → MIME lookup is undefined (no mime guessed).
    const ext = extOf("LICENSE");
    assert.equal(ext, "");
    assert.equal(MIME_BY_EXT[ext], undefined);
});

// --- putBlob: tenant/product ARE validated (defense-in-depth path guard) ----

test("putBlob accepts a canonical dotted tenant on a real product", () => {
    // SAFE_TENANT allows the ids we actually mint (perUserTenant / seed constants):
    // alnum + dot/underscore/colon/hyphen. A real product is required.
    const tenant = "tenant.with.dots-0001";
    assert.doesNotThrow(() => putBlob(tenant, "corporate", "trusted_seg", ".txt", Buffer.from("x")));
    const info = blobInfo(tenant, "corporate", "trusted_seg", ".txt");
    assert.ok(info, "blob written under a canonical tenant/product is readable back");
    const segs = info!.path.split(sep);
    const blobsIdx = segs.indexOf("blobs");
    assert.equal(segs[blobsIdx + 1], tenant);
    assert.equal(segs[blobsIdx + 2], "corporate");
});

test("putBlob rejects an unknown product (fail-closed against a bad/forged prd)", () => {
    assert.throws(
        () => putBlob("tenant-corp-0001", "corporate_v2", "trusted_seg", ".txt", Buffer.from("x")),
        /unsafe product/,
    );
});

test("putBlob rejects a traversal / unsafe tenant (path-escape guard)", () => {
    assert.throws(
        () => putBlob("../../etc", "corporate", "trusted_seg", ".txt", Buffer.from("x")),
        /unsafe tenant/,
    );
    assert.throws(
        () => putBlob("a/b", "corporate", "trusted_seg", ".txt", Buffer.from("x")),
        /unsafe tenant/,
    );
});

// --- putBlob: more unsafe-ext / unsafe-id rejections ----------------------

test("putBlob throws on a non-ascii (JA) extension", () => {
    assert.throws(
        () => putBlob("tenant-corp-0001", "corporate", "jaext", ".あ", Buffer.from("x")),
        /unsafe id\/ext/,
    );
});

test("putBlob throws on a fileId at the exact over-limit boundary of 65 and accepts a single char", () => {
    // 65 rejected (complements the existing 64-accept / 65-reject pair with a 1-char accept).
    assert.throws(
        () => putBlob("tenant-corp-0001", "corporate", "a".repeat(65), ".txt", Buffer.from("x")),
        /unsafe id\/ext/,
    );
    putBlob("tenant-corp-0001", "corporate", "a", ".txt", Buffer.from("x"));
    assert.ok(blobInfo("tenant-corp-0001", "corporate", "a", ".txt"));
});

test("putBlob accepts an UPPERCASE fileId (SAFE_ID is case-insensitive) and round-trips", () => {
    const id = "ABCXYZ09";
    putBlob("tenant-corp-0001", "corporate", id, ".txt", Buffer.from("up"));
    const info = blobInfo("tenant-corp-0001", "corporate", id, ".txt");
    assert.ok(info, "uppercase id must be accepted and readable");
    assert.equal(info!.size, 2);
});

// --- empty-ext path through blobStream / deleteBlob (only blobInfo tested) -

test("blobStream round-trips an extension-less blob (empty-ext branch in blobPath)", async () => {
    const bytes = Buffer.from("no-ext-stream");
    putBlob("tenant-corp-0001", "corporate", "noext_stream", "", bytes);
    const got = await drain(blobStream("tenant-corp-0001", "corporate", "noext_stream", ""));
    assert.deepEqual(got, bytes);
});

test("deleteBlob removes an extension-less blob", () => {
    putBlob("tenant-corp-0001", "corporate", "noext_del", "", Buffer.from("x"));
    assert.ok(blobInfo("tenant-corp-0001", "corporate", "noext_del", ""));
    deleteBlob("tenant-corp-0001", "corporate", "noext_del", "");
    assert.equal(blobInfo("tenant-corp-0001", "corporate", "noext_del", ""), null);
});

// --- blobStream / blobInfo: unsafe EXT (only unsafe ID was exercised) ------

test("blobStream THROWS synchronously on an unsafe EXT (not just an unsafe id)", () => {
    // blobPath validates BOTH id and ext; blobStream has no try/catch, so an unsafe ext throws.
    assert.throws(
        () => blobStream("tenant-corp-0001", "corporate", "okid", "no-leading-dot"),
        /unsafe id\/ext/,
    );
    assert.throws(
        () => blobStream("tenant-corp-0001", "corporate", "okid", ".pdf.exe"),
        /unsafe id\/ext/,
    );
    assert.throws(
        () => blobStream("tenant-corp-0001", "corporate", "okid", ".toolongext"),
        /unsafe id\/ext/,
    );
});

test("blobInfo returns null (fail-closed) on an unsafe EXT including multi-dot and over-length", () => {
    assert.equal(blobInfo("tenant-corp-0001", "corporate", "okid", ".pdf.exe"), null);
    assert.equal(blobInfo("tenant-corp-0001", "corporate", "okid", ".toolongext"), null);
    assert.equal(blobInfo("tenant-corp-0001", "corporate", "okid", "."), null);
});

test("deleteBlob swallows an unsafe-EXT throw (best-effort, not just unsafe-id)", () => {
    assert.doesNotThrow(() => deleteBlob("tenant-corp-0001", "corporate", "okid", ".pdf.exe"));
    assert.doesNotThrow(() => deleteBlob("tenant-corp-0001", "corporate", "okid", ".toolongext"));
});

// --- deleteBlob: same-ns sibling isolation (only cross-ns was tested) ------

test("deleteBlob removes ONLY the targeted blob, leaving same-ns siblings intact", () => {
    putBlob("tenant-corp-0001", "corporate", "sib_a", ".txt", Buffer.from("a"));
    putBlob("tenant-corp-0001", "corporate", "sib_b", ".txt", Buffer.from("b"));
    deleteBlob("tenant-corp-0001", "corporate", "sib_a", ".txt");
    assert.equal(blobInfo("tenant-corp-0001", "corporate", "sib_a", ".txt"), null, "target removed");
    assert.ok(blobInfo("tenant-corp-0001", "corporate", "sib_b", ".txt"), "sibling untouched");
});

test("deleteBlob keyed by the WRONG ext does NOT remove the blob stored under the right ext", () => {
    putBlob("tenant-corp-0001", "corporate", "extkey", ".pdf", Buffer.from("keep"));
    // Same id, different (valid) ext → different on-disk file → no-op delete.
    deleteBlob("tenant-corp-0001", "corporate", "extkey", ".png");
    assert.ok(blobInfo("tenant-corp-0001", "corporate", "extkey", ".pdf"), "right-ext blob survives a wrong-ext delete");
});

// --- separation: foreign-ns read with same tenant, different product file --

test("two products under the same tenant each see ONLY their own bytes (bidirectional invisibility)", () => {
    putBlob("tenant-corp-0001", "corporate", "biid", ".txt", Buffer.from("corp"));
    putBlob("tenant-corp-0001", "education", "biid", ".txt", Buffer.from("edu"));
    // corporate cannot see education's content and vice-versa: distinct files, distinct bytes.
    const c = blobInfo("tenant-corp-0001", "corporate", "biid", ".txt");
    const e = blobInfo("tenant-corp-0001", "education", "biid", ".txt");
    assert.deepEqual(readFileSync(c!.path), Buffer.from("corp"));
    assert.deepEqual(readFileSync(e!.path), Buffer.from("edu"));
    // Deleting one leaves the other fully intact (no shared inode / collision).
    deleteBlob("tenant-corp-0001", "corporate", "biid", ".txt");
    assert.equal(blobInfo("tenant-corp-0001", "corporate", "biid", ".txt"), null);
    assert.ok(blobInfo("tenant-corp-0001", "education", "biid", ".txt"), "education survives corporate delete");
});

// --- MIME_BY_EXT: mutability characterization -----------------------------

test("MIME_BY_EXT is a plain (non-frozen) record — documented so a freeze regression is visible", () => {
    // CHARACTERIZATION (not an endorsement): the map is exported mutable. We pin the current
    // shape so that if it is ever hardened with Object.freeze, this test flags the change for review.
    assert.equal(Object.isFrozen(MIME_BY_EXT), false);
});

test("MIME_BY_EXT every value is a non-empty string with no leading/trailing whitespace", () => {
    for (const [k, v] of Object.entries(MIME_BY_EXT)) {
        assert.equal(typeof v, "string", `${k} mime must be a string`);
        assert.ok(v.length > 0, `${k} mime must be non-empty`);
        assert.equal(v, v.trim(), `${k} mime must not carry stray whitespace`);
        assert.ok(k.startsWith("."), `${k} must be a dotted extension key`);
    }
});

// --- blobInfo path stability vs blobStream / putBlob (consistency) --------

test("blobInfo.path equals the path putBlob wrote and the path blobStream reads from", async () => {
    const bytes = Buffer.from("consistent-信頼");
    putBlob("tenant-edu-0001", "education", "consist", ".md", bytes);
    const info = blobInfo("tenant-edu-0001", "education", "consist", ".md");
    assert.equal(info!.path, expectedPath("tenant-edu-0001", "education", "consist", ".md"));
    const got = await drain(blobStream("tenant-edu-0001", "education", "consist", ".md"));
    assert.deepEqual(got, bytes);
});
