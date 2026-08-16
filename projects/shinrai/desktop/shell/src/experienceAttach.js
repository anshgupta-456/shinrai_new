/**
 * Optional attach of Phase 6 Wave 3 Desktop Experience into the shell host.
 * Presentation only — does not open Spark/SIL/git/fs or mutate Workspace Runtime.
 *
 * Usage (main / preload host):
 *   import { planExperienceAttach } from "./experienceAttach.js";
 *   const plan = planExperienceAttach(process.env);
 *   if (plan.enabled) { /* load ../experience/renderer or façade */ }
 */

import { isDesktopExperienceEnabled } from "../../experience/src/featureFlag.js";

/**
 * @param {NodeJS.ProcessEnv | Record<string, string | undefined>} [env]
 */
export function planExperienceAttach(env = process.env) {
  const enabled = isDesktopExperienceEnabled(env);
  return {
    enabled,
    role: "presentation",
    package: "@shinrai/desktop-experience",
    renderer: "../experience/renderer/experience.html",
    façade: "../experience/src/index.js",
    consume: Object.freeze(["REST /agent/workspace*", "REST /agent/dev/*", "SSE workspace events"]),
    never: Object.freeze([
      "inference",
      "git",
      "filesystem",
      "spawn",
      "spark",
      "sil",
      "scheduler",
      "execution_engine",
    ]),
  };
}
