import assert from "node:assert/strict";
import test from "node:test";
import { sha256 } from "../lib/legacy-core-retirement.mjs";
import {
  SOAK_EVIDENCE_SCHEMA,
  buildSoakEvidence,
  validateSoakEvidence,
  validateReleaseContract,
} from "../lib/shinrai-design-soak.mjs";

const release = Object.freeze({
  root_sha: "1".repeat(40),
  platform_sha: "2".repeat(40),
  model_alias: "shinrai-genius",
  model_artifact_digest: `sha256:${"3".repeat(64)}`,
});

test("soak evidence binds the exact release, public acceptance, and legacy stop", () => {
  const evidence = buildSoakEvidence({
    release,
    acceptanceTestsHash: sha256("route+agent+journey+browser acceptance"),
    legacyStoppedAt: 2_000_000_000,
    startedAt: 2_000_000_100,
  });
  const verified = validateSoakEvidence(evidence, {
    release,
    legacyStoppedAt: 2_000_000_000,
    now: 2_000_000_101,
  });
  assert.equal(verified.schema, SOAK_EVIDENCE_SCHEMA);
  assert.equal(verified.root_sha, release.root_sha);
  assert.equal(verified.started_at, 2_000_000_100);
  assert.match(verified.evidence_hash, /^sha256:[a-f0-9]{64}$/u);
});

test("soak evidence fails closed on release drift, shortened stop history, future time, or tampering", () => {
  const evidence = buildSoakEvidence({
    release,
    acceptanceTestsHash: sha256("accepted"),
    legacyStoppedAt: 2_000_000_000,
    startedAt: 2_000_000_100,
  });
  assert.throws(() => validateSoakEvidence(evidence, {
    release: { ...release, platform_sha: "4".repeat(40) },
    legacyStoppedAt: 2_000_000_000,
    now: 2_000_000_101,
  }), /does not bind the current release contract/u);
  assert.throws(() => validateSoakEvidence(evidence, {
    release,
    legacyStoppedAt: 2_000_000_001,
    now: 2_000_000_101,
  }), /current legacy stop evidence/u);
  assert.throws(() => validateSoakEvidence(evidence, {
    release,
    legacyStoppedAt: 2_000_000_000,
    now: 2_000_000_099,
  }), /future/u);
  const tampered = structuredClone(evidence);
  tampered.acceptance_tests_hash = sha256("not accepted");
  assert.throws(() => validateSoakEvidence(tampered, {
    release,
    legacyStoppedAt: 2_000_000_000,
    now: 2_000_000_101,
  }), /hash mismatch/u);
});

test("release contract rejects remote aliases and malformed identities", () => {
  assert.deepEqual(validateReleaseContract(release), release);
  assert.throws(() => validateReleaseContract({ ...release, model_alias: "remote-model" }), /shinrai-genius/u);
  assert.throws(() => validateReleaseContract({ ...release, root_sha: "short" }), /root SHA/u);
  assert.throws(() => validateReleaseContract({ ...release, model_artifact_digest: "sha256:abcd" }), /artifact digest/u);
});
