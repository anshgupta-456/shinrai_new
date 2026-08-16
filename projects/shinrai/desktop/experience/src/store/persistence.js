/**
 * Desktop-local chrome persistence — NEVER stores secrets or tokens.
 * Injectable so renderer stays untrusted (host may use MessagePort + main FS).
 */

const SECRET_KEYS = new Set([
  "token",
  "access_token",
  "refresh_token",
  "api_key",
  "apikey",
  "authorization",
  "password",
  "secret",
  "moat_secret",
  "jwt",
  "bearer",
]);

/**
 * Strip forbidden secret-shaped keys recursively.
 * @param {unknown} value
 * @returns {unknown}
 */
export function scrubSecrets(value) {
  if (Array.isArray(value)) return value.map(scrubSecrets);
  if (!value || typeof value !== "object") return value;
  /** @type {Record<string, unknown>} */
  const out = {};
  for (const [k, v] of Object.entries(/** @type {Record<string, unknown>} */ (value))) {
    const lk = k.toLowerCase();
    if (SECRET_KEYS.has(lk) || lk.endsWith("_token") || lk.endsWith("_secret") || lk.endsWith("_key")) {
      continue;
    }
    out[k] = scrubSecrets(v);
  }
  return out;
}

export class MemoryStorage {
  constructor() {
    /** @type {Map<string, string>} */
    this.map = new Map();
  }
  /** @param {string} key */
  getItem(key) {
    return this.map.has(key) ? this.map.get(key) : null;
  }
  /** @param {string} key @param {string} value */
  setItem(key, value) {
    this.map.set(key, value);
  }
  /** @param {string} key */
  removeItem(key) {
    this.map.delete(key);
  }
}

/**
 * @param {import('./persistence.js').MemoryStorage | Storage} storage
 * @param {string} key
 * @param {unknown} fallback
 */
export function loadJson(storage, key, fallback) {
  try {
    const raw = storage.getItem(key);
    if (!raw) return structuredClone(fallback);
    const parsed = JSON.parse(raw);
    return scrubSecrets(parsed);
  } catch {
    return structuredClone(fallback);
  }
}

/**
 * @param {import('./persistence.js').MemoryStorage | Storage} storage
 * @param {string} key
 * @param {unknown} value
 */
export function saveJson(storage, key, value) {
  const clean = scrubSecrets(value);
  storage.setItem(key, JSON.stringify(clean));
  return clean;
}
