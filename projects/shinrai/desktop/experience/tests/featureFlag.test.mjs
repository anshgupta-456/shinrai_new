import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { isDesktopExperienceEnabled } from "../src/featureFlag.js";
import { SettingsStore } from "../src/settings/prefs.js";
import { MemoryStorage } from "../src/store/persistence.js";

describe("Feature flags", () => {
  it("reads SHINRAI_DESKTOP_EXPERIENCE", () => {
    assert.equal(isDesktopExperienceEnabled({ SHINRAI_DESKTOP_EXPERIENCE: "1" }), true);
    assert.equal(isDesktopExperienceEnabled({ SHINRAI_DESKTOP_EXPERIENCE: "0" }), false);
    assert.equal(isDesktopExperienceEnabled({}), false);
  });

  it("settings feature_flags toggle surfaces", () => {
    const s = new SettingsStore({ storage: new MemoryStorage() });
    assert.equal(s.isFeatureEnabled("explorer"), true);
    s.update({ feature_flags: { explorer: false } });
    assert.equal(s.isFeatureEnabled("explorer"), false);
    s.assertNoSecrets();
  });

  it("rejects secret-shaped settings keys via scrub", () => {
    const s = new SettingsStore({ storage: new MemoryStorage() });
    s.update(/** @type {any} */ ({ api_key: "secret", feature_flags: { x: true } }));
    const json = JSON.stringify(s.state);
    assert.equal(json.includes("api_key"), false);
  });
});
