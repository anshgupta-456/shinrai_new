import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { scrubSecrets } from "../src/store/persistence.js";
import { SettingsStore } from "../src/settings/prefs.js";
import { MemoryStorage } from "../src/store/persistence.js";
import { DESKTOP_LAW } from "../src/architecture.js";
import { sliceWindow } from "../src/perf/virtualList.js";

describe("Regression", () => {
  it("scrubSecrets strips token-like keys", () => {
    const clean = scrubSecrets({
      theme: "dark",
      access_token: "x",
      nested: { refresh_token: "y", ok: 1 },
    });
    assert.deepEqual(clean, { theme: "dark", nested: { ok: 1 } });
  });

  it("settings assertNoSecrets passes on defaults", () => {
    const s = new SettingsStore({ storage: new MemoryStorage() });
    assert.equal(s.assertNoSecrets(), true);
  });

  it("virtual list windows large arrays", () => {
    const items = Array.from({ length: 1000 }, (_, i) => i);
    const w = sliceWindow(items, { start: 100, count: 25 });
    assert.equal(w.total, 1000);
    assert.equal(w.items.length, 25);
    assert.equal(w.items[0], 100);
  });

  it("law path unchanged", () => {
    assert.match(DESKTOP_LAW.path, /Desktop → Core REST\/SSE → Workspace Runtime/);
  });
});
