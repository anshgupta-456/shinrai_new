/**
 * sync-pdf-worker.mjs — put pdf.js's worker where the browser can fetch it.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * pdf.js runs its parser in a Web Worker and needs a real URL to load it from.
 * `new URL("pdfjs-dist/build/pdf.worker.min.mjs", import.meta.url)` does not
 * survive the Next build — the bare specifier resolves to a path nothing serves,
 * so every getDocument() failed with "Failed to load PDF" and no viewer ever
 * rendered a page.
 *
 * Copying the worker into public/ gives it a stable, served URL. It runs before
 * dev and build so the worker can never drift from the installed pdfjs-dist:
 * pdf.js refuses to run a worker whose version differs from the API's, which
 * would turn a routine dependency bump into the same blank viewer.
 */
import { copyFileSync, mkdirSync, readFileSync, readdirSync, existsSync } from "node:fs";
import { createRequire } from "node:module";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const require = createRequire(import.meta.url);
const here = dirname(fileURLToPath(import.meta.url));
const publicDir = join(here, "..", "public", "pdfjs");

let pkgPath;
try {
    pkgPath = require.resolve("pdfjs-dist/package.json");
} catch {
    console.error("[pdf-worker] pdfjs-dist is not installed — skipping");
    process.exit(0);
}

const version = JSON.parse(readFileSync(pkgPath, "utf8")).version;
const src = join(dirname(pkgPath), "build", "pdf.worker.min.mjs");
if (!existsSync(src)) {
    console.error(`[pdf-worker] missing ${src} — skipping`);
    process.exit(0);
}

mkdirSync(publicDir, { recursive: true });
const dest = join(publicDir, "pdf.worker.min.mjs");
copyFileSync(src, dest);
console.log(`[pdf-worker] pdfjs-dist ${version} → public/pdfjs/pdf.worker.min.mjs`);

// CMaps and standard font data. Without these, pdf.js cannot map a CJK PDF's
// glyphs: a Japanese document parses (1 page, 65 showText ops) and then renders
// BLANK, with getTextContent() returning zero items. They are data files pdf.js
// fetches by URL at render time, so they have to be served like the worker.
for (const dir of ["cmaps", "standard_fonts"]) {
    const from = join(dirname(pkgPath), dir);
    if (!existsSync(from)) {
        console.error(`[pdf-worker] missing ${from} — CJK documents may render blank`);
        continue;
    }
    const to = join(publicDir, dir);
    mkdirSync(to, { recursive: true });
    let n = 0;
    for (const f of readdirSync(from)) {
        copyFileSync(join(from, f), join(to, f));
        n += 1;
    }
    console.log(`[pdf-worker] ${n} ${dir} → public/pdfjs/${dir}/`);
}
