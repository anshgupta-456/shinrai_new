/**
 * Desktop Settings — no secrets. Feature flags are UI toggles only.
 */

import { loadJson, saveJson, MemoryStorage, scrubSecrets } from "../store/persistence.js";

const KEY = "shinrai.desktop.experience.settings.v1";

/**
 * @typedef {{
 *   version: 1,
 *   appearance: { theme: 'system' | 'light' | 'dark', density: 'comfortable' | 'compact', locale: 'en' | 'ja' },
 *   workspace: { remember_last: boolean, auto_expand_explorer: boolean, default_product: string | null },
 *   developer_runtime: { show_activity: boolean, show_tool_invocations: boolean },
 *   notifications: { enabled: boolean, pipeline: boolean, build: boolean, tests: boolean, meeting_future: boolean, factory_future: boolean },
 *   feature_flags: Record<string, boolean>,
 *   keyboard_shortcuts: Record<string, string>,
 *   window_layout: { sidebar_width: number, activity_height: number, explorer_visible: boolean, activity_visible: boolean },
 * }} DesktopSettings
 */

/** @returns {DesktopSettings} */
export function defaultSettings() {
  return {
    version: 1,
    appearance: { theme: "system", density: "comfortable", locale: "en" },
    workspace: { remember_last: true, auto_expand_explorer: true, default_product: null },
    developer_runtime: { show_activity: true, show_tool_invocations: true },
    notifications: {
      enabled: true,
      pipeline: true,
      build: true,
      tests: true,
      meeting_future: false,
      factory_future: false,
    },
    feature_flags: {
      desktop_experience: true,
      explorer: true,
      activity_panel: true,
      notification_center: true,
    },
    keyboard_shortcuts: {
      "workspace.switcher": "Ctrl+K",
      "explorer.search": "Ctrl+Shift+F",
      "tabs.close": "Ctrl+W",
    },
    window_layout: {
      sidebar_width: 280,
      activity_height: 220,
      explorer_visible: true,
      activity_visible: true,
    },
  };
}

export class SettingsStore {
  /**
   * @param {{ storage?: MemoryStorage | Storage }} [opts]
   */
  constructor(opts = {}) {
    this.storage = opts.storage || new MemoryStorage();
    /** @type {DesktopSettings} */
    this.state = mergeSettings(loadJson(this.storage, KEY, defaultSettings()));
  }

  persist() {
    this.state = /** @type {DesktopSettings} */ (
      saveJson(this.storage, KEY, scrubSecrets(this.state))
    );
    return this.state;
  }

  /** @param {Partial<DesktopSettings>} patch */
  update(patch) {
    const clean = /** @type {Partial<DesktopSettings>} */ (scrubSecrets(patch));
    this.state = mergeSettings({ ...this.state, ...clean });
    // deep-merge known sections
    for (const section of [
      "appearance",
      "workspace",
      "developer_runtime",
      "notifications",
      "feature_flags",
      "keyboard_shortcuts",
      "window_layout",
    ]) {
      if (clean[section] && typeof clean[section] === "object") {
        this.state[section] = { ...this.state[section], ...clean[section] };
      }
    }
    return this.persist();
  }

  /** @param {string} flag */
  isFeatureEnabled(flag) {
    return !!this.state.feature_flags[flag];
  }

  /** Reject any attempt to store secrets via settings. */
  assertNoSecrets() {
    const json = JSON.stringify(this.state).toLowerCase();
    for (const bad of ["api_key", "access_token", "refresh_token", "authorization", "moat_secret"]) {
      if (json.includes(`"${bad}"`)) throw new Error(`settings_secret_forbidden:${bad}`);
    }
    return true;
  }
}

/** @param {any} raw @returns {DesktopSettings} */
function mergeSettings(raw) {
  const d = defaultSettings();
  if (!raw || typeof raw !== "object") return d;
  return {
    version: 1,
    appearance: { ...d.appearance, ...(raw.appearance || {}) },
    workspace: { ...d.workspace, ...(raw.workspace || {}) },
    developer_runtime: { ...d.developer_runtime, ...(raw.developer_runtime || {}) },
    notifications: { ...d.notifications, ...(raw.notifications || {}) },
    feature_flags: { ...d.feature_flags, ...(raw.feature_flags || {}) },
    keyboard_shortcuts: { ...d.keyboard_shortcuts, ...(raw.keyboard_shortcuts || {}) },
    window_layout: { ...d.window_layout, ...(raw.window_layout || {}) },
  };
}
