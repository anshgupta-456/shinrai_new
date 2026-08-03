/**
 * Single-instance lock (§24.1).
 * Exclusive create of a lock file under the data root.
 * Second launch must not open write handles to the same SQLite files.
 */
import fs from "node:fs";
import path from "node:path";

export function lockPath(dataRoot) {
  return path.join(dataRoot, "runtime", "single-instance.lock");
}

export function tryAcquireSingleInstance(dataRoot, { pid = process.pid } = {}) {
  const file = lockPath(dataRoot);
  fs.mkdirSync(path.dirname(file), { recursive: true, mode: 0o700 });
  try {
    const fd = fs.openSync(file, "wx");
    fs.writeFileSync(file, `${pid}\n${new Date().toISOString()}\n`, { encoding: "utf8" });
    return {
      file,
      fd,
      release() {
        try {
          fs.closeSync(fd);
        } catch {
          /* ignore */
        }
        try {
          if (fs.existsSync(file)) fs.unlinkSync(file);
        } catch {
          /* ignore */
        }
      },
    };
  } catch (err) {
    if (err && err.code === "EEXIST") {
      let holder = null;
      try {
        holder = fs.readFileSync(file, "utf8").trim().split("\n")[0] || null;
      } catch {
        /* ignore */
      }
      return { denied: true, holder, file };
    }
    throw err;
  }
}

/** Stale lock recovery for tests / crashed holders (gate only). */
export function forceClearLock(dataRoot) {
  const file = lockPath(dataRoot);
  try {
    if (fs.existsSync(file)) fs.unlinkSync(file);
  } catch {
    /* ignore */
  }
}
