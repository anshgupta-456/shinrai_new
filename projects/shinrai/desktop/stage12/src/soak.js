/**
 * Workspace open/close soak harness (§25 / §29 Stage 12).
 */
import { createWorkspace, openWorkspace } from "../../stage1/src/workspace.js";

export async function runOpenCloseSoak({
  cycles = 200,
  poolSize = 5,
  onCycle = null,
} = {}) {
  const pool = [];
  for (let i = 0; i < poolSize; i += 1) {
    const created = createWorkspace({ name: `Soak-${i}`, product: "corporate" });
    pool.push(created.id);
  }

  const stats = { cycles: 0, opens: 0, closes: 0, errors: 0 };
  for (let c = 0; c < cycles; c += 1) {
    const id = pool[c % pool.length];
    let ws;
    try {
      ws = openWorkspace(id);
      stats.opens += 1;
      // Touch catalog so the cycle is real work
      ws.catalog.prepare(`SELECT COUNT(*) AS n FROM sqlite_master`).get();
      if (typeof onCycle === "function") onCycle(c, ws);
      ws.catalog.close();
      stats.closes += 1;
      // Drop refs for GC
      ws = null;
    } catch (err) {
      stats.errors += 1;
      try {
        ws?.catalog?.close();
      } catch {
        /* */
      }
      throw err;
    }
    stats.cycles += 1;
  }
  return { pool, stats };
}
