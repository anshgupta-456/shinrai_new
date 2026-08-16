/**
 * Flag + dual-path arm (desktop §16.1 / P5-C7 carry).
 * Default OFF → Hermes oracle path. DESKTOP_AGENT_ORCHESTRATOR=1 → desktop.
 * One turn must not start both.
 */
export class DualOrchestratorError extends Error {
  constructor(message = "one turn must not start both hermes and desktop") {
    super(message);
    this.name = "DualOrchestratorError";
    this.code = "desktop.dual_orchestrator";
  }
}

export function desktopOrchestratorEnabled(env = process.env) {
  return (env.DESKTOP_AGENT_ORCHESTRATOR || "").trim() === "1";
}

/** Owner for agent.tool_loop_v1 on desktop: hermes until flag, else desktop. */
export function ownerForToolLoop(env = process.env) {
  return desktopOrchestratorEnabled(env) ? "desktop" : "hermes";
}

export function armTurn(owner) {
  let started = null;
  function start(which) {
    if (started !== null) {
      throw new DualOrchestratorError(
        `orchestrator already started (${started}); refused ${which}`
      );
    }
    if (which !== owner) {
      throw new DualOrchestratorError(
        `turn owner is ${owner}; refused to start ${which}`
      );
    }
    started = which;
  }
  return {
    owner,
    startHermes: () => start("hermes"),
    startDesktop: () => start("desktop"),
    started: () => started,
  };
}
