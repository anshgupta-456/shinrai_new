/**
 * Simulated index worker — bound to exactly one workspace path set at spawn (§4.4 layer 3).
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
