import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { describe, it } from "node:test";
import { fileURLToPath } from "node:url";
import { DESKTOP_LAW } from "../src/architecture.js";

const here = path.dirname(fileURLToPath(import.meta.url));
const srcRoot = path.join(here, "../src");

/** Import / require forms that would violate presentation-only law. */
const BANNED_IMPORTS = [
  /from\s+['"]node:child_process['"]/,
  /from\s+['"]child_process['"]/,
  /require\s*\(\s*['"]node:child_process['"]/,
  /from\s+['"]node:fs['"]/,
  /from\s+['"]node:fs\/promises['"]/,
  /from\s+['"]fs['"]/,
  /from\s+['"]fs\/promises['"]/,
  /silClient/,
  /sparkClient/,
  /lib\/devRuntime/,
  /lib\/spark/,
  /better-sqlite3/,
  /simple-git/,
];

function walk(dir, out = []) {
  for (const name of fs.readdirSync(dir)) {
    const p = path.join(dir, name);
    if (fs.statSync(p).isDirectory()) walk(p, out);
    else if (name.endsWith(".js")) out.push(p);
  }
  return out;
}

describe("Architecture fence", () => {
  it("declares presentation-only law", () => {
    assert.equal(DESKTOP_LAW.role, "presentation");
    assert.ok(DESKTOP_LAW.never.includes("spark"));
    assert.ok(DESKTOP_LAW.never.includes("sil"));
    assert.ok(DESKTOP_LAW.never.includes("git"));
    assert.ok(DESKTOP_LAW.consumeEvents.every((p) => p.endsWith("_*")));
  });

  it("src must not import Spark/SIL/spawn/fs/devRuntime", () => {
    const files = walk(srcRoot);
    assert.ok(files.length > 5);
    /** @type {string[]} */
    const offenders = [];
    for (const file of files) {
      const text = fs.readFileSync(file, "utf8");
      for (const re of BANNED_IMPORTS) {
        if (re.test(text)) offenders.push(`${path.relative(srcRoot, file)} ~ ${re}`);
      }
      // Ban live process spawn API usage (string form in comments is ok if not call-shaped with import)
      if (/child_process/.test(text) && /import\s|require\s*\(/.test(text)) {
        offenders.push(`${path.relative(srcRoot, file)} ~ child_process import`);
      }
    }
    assert.deepEqual(offenders, []);
  });
});
