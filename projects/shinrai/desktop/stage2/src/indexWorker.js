/**
 * Simulated index worker — bound to exactly one workspace path set at spawn (§4.4 layer 3).
 * May own a DenseIndex + run DT-2 compact only after Stage 3 arbiter admission.
 */
import fs from "node:fs";
import { openPlain } from "../../stage1/src/stores.js";

export class IndexWorker {
  constructor(capability) {
    if (!capability || capability.kind !== "index.paths") {
      throw new Error("index worker requires index.paths capability");
    }
    if (capability.revoked) {
      throw new Error("capability revoked");
    }
    this.capability = capability;
    this.workspaceId = capability.workspaceId;
    this.indexDb = capability.indexDb;
    this.alive = true;
    /** @type {import('../../stage5/src/dense.js').DenseIndex|null} */
    this.dense = null;
  }

  /** Bind the workspace DenseIndex (vectors under capability.vectorsDir). */
  attachDenseIndex(denseIndex) {
    this.#assertAlive();
    if (!denseIndex) throw new Error("dense index required");
    this.dense = denseIndex;
  }

  /**
   * Run CoW compact via Stage 5 IndexCompactJob (arbiter-gated).
   * @param {import('../../stage3/src/arbiter.js').LocalArbiter} arbiter
   * @param {object} [opts]
   */
  async runCompact(arbiter, opts = {}) {
    this.#assertAlive();
    if (!this.dense) throw new Error("no dense index attached");
    const { IndexCompactJob } = await import("../../stage5/src/indexMaintenance.js");
    const job = new IndexCompactJob({ index: this.dense, arbiter });
    return job.run(opts);
  }

  openOwnIndex() {
    this.#assertAlive();
    if (this.capability.revoked) throw new Error("capability revoked");
    return openPlain(this.indexDb);
  }

  /** Mutation probe: worker must refuse paths outside its capability. */
  openPath(path) {
    this.#assertAlive();
    if (this.capability.revoked) {
      const err = new Error("capability revoked");
      err.code = "CAP_REVOKED";
      throw err;
    }
    if (path !== this.indexDb && !path.startsWith(this.capability.vectorsDir)) {
      const err = new Error("index worker cannot name another workspace path");
      err.code = "PATH_ESCAPE";
      throw err;
    }
    if (!fs.existsSync(path)) {
      throw new Error("path missing");
    }
    return openPlain(path);
  }

  shutdown() {
    this.alive = false;
    this.dense = null;
    if (this.capability) this.capability.revoke();
  }

  #assertAlive() {
    if (!this.alive) {
      const err = new Error("index worker stopped");
      err.code = "WORKER_DEAD";
      throw err;
    }
  }
}
