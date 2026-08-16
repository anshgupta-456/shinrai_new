/**
 * RSS / heap sampling for soak CI (§25).
 * Uses process.memoryUsage(); on win32 optionally cross-checks OS RSS.
 */
import { spawnSync } from "node:child_process";

export function sampleMemory() {
  const mu = process.memoryUsage();
  const sample = {
    at: new Date().toISOString(),
    rss: mu.rss,
    heapTotal: mu.heapTotal,
    heapUsed: mu.heapUsed,
    external: mu.external,
    arrayBuffers: mu.arrayBuffers || 0,
  };
  if (process.platform === "win32") {
    try {
      const r = spawnSync(
        "powershell.exe",
        [
          "-NoProfile",
          "-NonInteractive",
          "-Command",
          `(Get-Process -Id ${process.pid}).WorkingSet64`,
        ],
        { encoding: "utf8", timeout: 5000 }
      );
      if (r.status === 0) {
        const n = Number(String(r.stdout).trim());
        if (Number.isFinite(n) && n > 0) sample.os_rss = n;
      }
    } catch {
      /* optional */
    }
  }
  return sample;
}

export function forceGc() {
  if (typeof global.gc === "function") {
    global.gc();
    global.gc();
  }
}

/**
 * Assert soak returned to baseline.
 * Primary signal: rss. Allow absolute slack (native addons / allocator arenas).
 */
export function returnedToBaseline(baseline, after, {
  rssSlackBytes = 64 * 1024 * 1024, // 64 MB absolute
  rssRatio = 1.35,
} = {}) {
  const base = baseline.os_rss || baseline.rss;
  const now = after.os_rss || after.rss;
  const okRatio = now <= base * rssRatio;
  const okSlack = now <= base + rssSlackBytes;
  return {
    ok: okRatio || okSlack,
    baseline_rss: base,
    after_rss: now,
    delta: now - base,
    rssSlackBytes,
    rssRatio,
  };
}
