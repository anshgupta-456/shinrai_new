import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { readFileSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import test from "node:test";

import {
  executeBoundedReview,
  loadProductAgentProfiles,
  planAgentTask,
  planBoundedReview,
  validateAgenticChatProfile,
  validateSkillPackage,
} from "../agentic-chat-profiles.mjs";

const root = resolve(dirname(fileURLToPath(import.meta.url)), "..", "..");
const profileTool = join(root, "ops", "agentic-chat-profiles.mjs");
const profiles = loadProductAgentProfiles(root);
const corporate = profiles.find((entry) => entry.product === "corporate");
const education = profiles.find((entry) => entry.product === "education");
const factory = profiles.find((entry) => entry.product === "factory");

function deferred() {
  let resolvePromise;
  const promise = new Promise((resolve) => {
    resolvePromise = resolve;
  });
  return { promise, resolve: resolvePromise };
}

test("every product declares one valid local-only agentic chat profile", () => {
  assert.deepEqual(profiles.map((entry) => entry.product), ["corporate", "education", "factory"]);
  for (const entry of profiles) {
    assert.equal(validateAgenticChatProfile(entry.profile, entry.product).length, 0);
    assert.equal(entry.profile.runtime.model, "shinrai-genius");
    assert.equal(entry.profile.runtime.local_only, true);
    assert.equal(entry.profile.runtime.adapter, "grok-build");
    assert.equal(entry.profile.runtime.transport, "acp");
    assert.equal(entry.profile.orchestration.topology, "bounded_review");
    assert.equal(entry.profile.boundaries.external_mcp, false);
  }
});

test("Corporate and Education define product-specific bounded reviewers", () => {
  assert.ok(corporate);
  assert.ok(education);
  assert.deepEqual(corporate.profile.orchestration.reviewers.map((reviewer) => reviewer.id), [
    "knowledge-grounding-auditor",
    "action-risk-reviewer",
  ]);
  assert.deepEqual(education.profile.orchestration.reviewers.map((reviewer) => reviewer.id), [
    "rubric-grounding-auditor",
    "learner-data-guardian",
  ]);
  assert.deepEqual(
    planBoundedReview(corporate.profile, { proposed_action: true }).reviewers.map((reviewer) => reviewer.id),
    ["action-risk-reviewer"],
  );
  assert.deepEqual(
    planBoundedReview(education.profile, { assessment: true }).reviewers.map((reviewer) => reviewer.id),
    ["rubric-grounding-auditor"],
  );
});

test("every declared agent task resolves to one valid skill package", () => {
  assert.deepEqual(
    Object.fromEntries(profiles.map(({ product, profile }) => [product, profile.skills.task_routes.length])),
    { corporate: 3, education: 3, factory: 4 },
  );
  for (const { profile } of profiles) {
    for (const route of profile.skills.task_routes) {
      const plan = planAgentTask(profile, { task_id: route.task });
      assert.equal(plan.task_id, route.task);
      assert.equal(plan.skill_path, route.skill);
      assert.deepEqual(plan.capabilities, route.capabilities);
      assert.deepEqual(validateSkillPackage(join(root, route.skill)), []);
    }
    assert.equal(planAgentTask(profile, {}).task_id, profile.skills.default_task);
    assert.throws(() => planAgentTask(profile, { task_id: "undeclared-task" }), /unsupported task_id/u);
  }
});

test("Factory's profile matches the installed Grok ACP reviewer contract", () => {
  assert.ok(factory);
  assert.equal(factory.profile.runtime.adapter, "grok-build");
  assert.equal(factory.profile.runtime.transport, "acp");
  assert.equal(factory.profile.orchestration.primary_is_sole_writer, true);
  assert.deepEqual(factory.profile.orchestration.reviewers.map((reviewer) => reviewer.id), [
    "evidence-auditor",
    "geometry-skeptic",
  ]);
  const config = readFileSync(join(root, "deploy", "factory-open-design", "grok", "config.toml"), "utf8");
  assert.match(config, /Product contract: products\/factory\/AI\/agentic-chat\.json/u);
  assert.match(config, /\[subagents\.roles\.evidence-auditor\]/u);
  assert.match(config, /\[subagents\.roles\.geometry-skeptic\]/u);
  assert.match(config, /default_capability_mode = "read-only"/u);
});

test("complex Factory evidence executes two read-only reviewers in parallel, then one primary reconciliation", async () => {
  const reviewersStarted = deferred();
  const allowReports = deferred();
  const calls = [];
  let started = 0;
  const resultPromise = executeBoundedReview({
    profile: factory.profile,
    input: { source_pages: 3, evidence_conflict: true, proposed_geometry: true },
    runAgent: async (invocation) => {
      calls.push(invocation);
      if (invocation.phase === "review") {
        started += 1;
        if (started === 2) reviewersStarted.resolve();
        await allowReports.promise;
        return { report: `${invocation.agent_id}: source-backed review` };
      }
      assert.equal(invocation.phase, "reconcile");
      assert.equal(invocation.agent_id, "factory-orchestrator");
      assert.equal(invocation.task_id, "coordinate-work");
      assert.equal(invocation.skill_id, "shinrai-coordinate-factory-work");
      assert.match(invocation.skill_digest, /^sha256:[a-f0-9]{64}$/u);
      assert.match(invocation.skill_instructions, /# Coordinate Factory Work/u);
      assert.equal(invocation.can_write, true);
      assert.equal(invocation.review_reports.length, 2);
      return { report: "factory-orchestrator: reconciled review artifact" };
    },
  });

  await reviewersStarted.promise;
  assert.equal(calls.filter((call) => call.phase === "review").length, 2);
  assert.deepEqual(calls.filter((call) => call.phase === "review").map((call) => call.agent_id).sort(), [
    "evidence-auditor",
    "geometry-skeptic",
  ]);
  assert.ok(calls.filter((call) => call.phase === "review").every((call) => call.read_only && !call.can_write));
  assert.ok(calls.every((call) => call.skill_path.endsWith("/shinrai-coordinate-factory-work/SKILL.md")));
  assert.equal(new Set(calls.map((call) => call.skill_digest)).size, 1);
  assert.equal(calls.some((call) => call.phase === "reconcile"), false);

  allowReports.resolve();
  const result = await resultPromise;
  assert.equal(result.reviewers.length, 2);
  assert.match(result.reconciliation, /reconciled review artifact/u);
  assert.equal(calls.filter((call) => call.can_write).length, 1);
});

test("simple Factory evidence avoids artificial fan-out", async () => {
  const plan = planBoundedReview(factory.profile, { source_pages: 1 });
  assert.deepEqual(plan.reviewers, []);
  const calls = [];
  await executeBoundedReview({
    profile: factory.profile,
    input: { source_pages: 1 },
    runAgent: async (invocation) => {
      calls.push(invocation);
      return { report: "single-agent reconciliation" };
    },
  });
  assert.deepEqual(calls.map((call) => call.phase), ["reconcile"]);
  assert.equal(calls[0].can_write, true);
});

test("profile admission rejects external MCP and a writable reviewer", () => {
  const unsafe = structuredClone(factory.profile);
  unsafe.boundaries.external_mcp = true;
  unsafe.orchestration.reviewers[0].read_only = false;
  const errors = validateAgenticChatProfile(unsafe, "factory");
  assert.ok(errors.includes("boundaries.external_mcp must be false"));
  assert.ok(errors.some((error) => error.includes("must be read_only")));
});

test("the CLI validates the registry and exposes a future-product template", () => {
  const validation = execFileSync(process.execPath, [profileTool, "validate", "--root", root], { encoding: "utf8" });
  assert.match(validation, /PASS: corporate, education, factory/u);
  const template = execFileSync(process.execPath, [profileTool, "template", "--root", root], { encoding: "utf8" });
  assert.match(template, /replace-with-product-id/u);
  assert.match(template, /"adapter": "grok-build"/u);
  assert.match(template, /"task_routes"/u);
  assert.match(template, /replace-with-skill-name\/SKILL\.md/u);
});
