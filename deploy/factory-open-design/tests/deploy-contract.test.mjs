import assert from "node:assert/strict";
import { readdirSync, readFileSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import test from "node:test";

const testDir = dirname(fileURLToPath(import.meta.url));
const repoRoot = resolve(testDir, "../../..");
const deployScript = readFileSync(join(repoRoot, "ops", "ws-factory-open-design-deploy.sh"), "utf8");
const supportedSkills = [
  "shinrai-drawing-reconstruction",
  "shinrai-engineering-review",
  "shinrai-factory-orchestrator",
];

test("Factory deploy preflight accepts only the three Issue #22-supported skills", () => {
  const expectedSkills = supportedSkills.join(",");
  const sourceSkills = readdirSync(join(repoRoot, "deploy", "factory-open-design", "skills"), {
    withFileTypes: true,
  })
    .filter((entry) => entry.isDirectory())
    .map((entry) => entry.name)
    .sort()
    .join(",");

  assert.match(deployScript, new RegExp(`^EXPECTED_SKILLS="${expectedSkills}"$`, "m"));
  assert.match(deployScript, /unexpected Factory skill source catalogue/u);
  assert.equal(sourceSkills, expectedSkills);
});

test("Factory deploy attests active bundled skill source and exact content", () => {
  assert.match(deployScript, /FACTORY_EXPECTED_SKILL_ATTESTATION/u);
  assert.match(deployScript, /contentHash/u);
  assert.match(deployScript, /skill\.source !== expectedSkill\.source/u);
  assert.match(deployScript, /skill\.contentHash !== expectedSkill\.contentHash/u);
  assert.match(deployScript, /This intentionally omits Authorization/u);
});

test("Factory deploy contract excludes retired 3D activation", () => {
  assert.doesNotMatch(deployScript, /shinrai-3d-concept-review/u);
  assert.doesNotMatch(deployScript, /the only Phase 1 geometry action you may offer is `3D concept review`/u);
});

test("Factory deploy requires the mail evidence service to report ready", () => {
  assert.match(deployScript, /http:\/\/127\.0\.0\.1:7460\/ready/u);
  assert.match(deployScript, /payload\.ready !== true/u);
  assert.match(deployScript, /mail intake readiness check timed out/u);
});
