/**
 * Wave 3 regression — Desktop Experience must not couple into frozen WR / Dev Runtime.
 * Lives in BE so `npm run test:workspace` covers the fence.
 */
import assert from "node:assert/strict";
import { describe, it } from "node:test";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const here = path.dirname(fileURLToPath(import.meta.url));
const beSrc = path.resolve(here, "../../src");
const expSrc = path.resolve(here, "../../../desktop/experience/src");

describe("desktop-experience-wave3 fence", () => {
  it("experience package exists and is presentation-shaped", () => {
    assert.ok(fs.existsSync(path.join(expSrc, "index.js")));
    assert.ok(fs.existsSync(path.join(expSrc, "architecture.js")));
    const law = fs.readFileSync(path.join(expSrc, "architecture.js"), "utf8");
    assert.match(law, /presentation/);
    assert.match(law, /Core REST/);
  });

  it("experience does not import BE workspace or devRuntime modules", () => {
    function walk(dir: string, out: string[] = []): string[] {
      for (const name of fs.readdirSync(dir)) {
        const p = path.join(dir, name);
        if (fs.statSync(p).isDirectory()) walk(p, out);
        else if (name.endsWith(".js")) out.push(p);
      }
      return out;
    }
    const offenders: string[] = [];
    for (const file of walk(expSrc)) {
      const text = fs.readFileSync(file, "utf8");
      if (/from\s+['"].*BE\/src/.test(text)) offenders.push(file);
      if (/lib\/workspace\//.test(text) && /import\s/.test(text)) offenders.push(file);
      if (/lib\/devRuntime\//.test(text)) offenders.push(file);
    }
    assert.deepEqual(offenders, []);
  });

  it("WR and Dev Runtime source trees still present (frozen backends)", () => {
    assert.ok(fs.existsSync(path.join(beSrc, "lib/workspace")));
    assert.ok(fs.existsSync(path.join(beSrc, "lib/devRuntime")));
    assert.ok(fs.existsSync(path.join(beSrc, "routes/workspace.ts")));
    assert.ok(fs.existsSync(path.join(beSrc, "routes/devRuntime.ts")));
  });
});
