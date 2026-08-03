/**
 * Filesystem watcher (§7.3) — events are hints; reconcile is truth.
 * Native FSEvents/ReadDirectoryChangesW deferred; Node fs.watch + debounce for Stage 4.
 */
import fs from "node:fs";
import path from "node:path";

const DEFAULT_IGNORE = [
  /(^|[\\/])node_modules([\\/]|$)/,
  /(^|[\\/])\.git([\\/]|$)/,
  /(^|[\\/])\.DS_Store$/,
  /(^|[\\/])Thumbs\.db$/i,
];

export class FolderWatcher {
  /**
   * @param {object} opts
   * @param {string} opts.root watched folder
   * @param {(ev: {path: string, hint: string}) => void} opts.onHint
   * @param {number} [opts.debounceMs]
   * @param {number} [opts.maxQueue]
   */
  constructor({ root, onHint, debounceMs = 400, maxQueue = 10_000 }) {
    this.root = path.resolve(root);
    this.onHint = onHint;
    this.debounceMs = debounceMs;
    this.maxQueue = maxQueue;
    this._timers = new Map();
    this._pending = 0;
    this._overflow = false;
    this._watcher = null;
    this._closed = false;
  }

  start() {
    fs.mkdirSync(this.root, { recursive: true, mode: 0o700 });
    this._watcher = fs.watch(this.root, { recursive: true }, (eventType, filename) => {
      if (this._closed || !filename) return;
      const full = path.join(this.root, filename);
      if (DEFAULT_IGNORE.some((re) => re.test(full))) return;
      if (this._overflow) return;
      if (this._pending >= this.maxQueue) {
        this._overflow = true;
        this.onHint({ path: this.root, hint: "overflow_reconcile" });
        return;
      }
      this._pending += 1;
      const prev = this._timers.get(full);
      if (prev) clearTimeout(prev);
      this._timers.set(
        full,
        setTimeout(() => {
          this._timers.delete(full);
          this._pending = Math.max(0, this._pending - 1);
          this.onHint({ path: full, hint: eventType || "change" });
        }, this.debounceMs)
      );
    });
  }

  stop() {
    this._closed = true;
    for (const t of this._timers.values()) clearTimeout(t);
    this._timers.clear();
    if (this._watcher) {
      this._watcher.close();
      this._watcher = null;
    }
  }

  /**
   * Full reconcile — compare (path, mtime, size) to recorded map. Never opens file bodies.
   * @returns {{ added: string[], changed: string[], removed: string[] }}
   */
  reconcile(recorded) {
    /** @type {Map<string, {mtimeMs: number, size: number}>} */
    const rec = recorded instanceof Map ? recorded : new Map(Object.entries(recorded || {}));
    const seen = new Set();
    const added = [];
    const changed = [];

    const walk = (dir) => {
      if (!fs.existsSync(dir)) return;
      for (const name of fs.readdirSync(dir)) {
        const full = path.resolve(path.join(dir, name));
        if (DEFAULT_IGNORE.some((re) => re.test(full))) continue;
        const st = fs.statSync(full);
        if (st.isDirectory()) {
          walk(full);
          continue;
        }
        if (st.size > 500 * 1024 * 1024) continue; // ignore >500MB
        seen.add(full);
        const prev = rec.get(full);
        if (!prev) added.push(full);
        else if (prev.mtimeMs !== st.mtimeMs || prev.size !== st.size) changed.push(full);
      }
    };
    walk(this.root);

    const removed = [...rec.keys()].filter((p) => !seen.has(p));
    this._overflow = false;
    this._pending = 0;
    return { added, changed, removed };
  }

  static statPair(filePath) {
    const st = fs.statSync(filePath);
    return { mtimeMs: st.mtimeMs, size: st.size };
  }
}
