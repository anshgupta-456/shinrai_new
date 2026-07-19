import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { cpSync, mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import test from "node:test";

import {
  executeBoundedReview,
  exactSkillSha256,
  inspectSkillPackageSync,
  loadProductAgentProfiles,
  planAgentTask,
  planBoundedReview,
  validateAgenticChatProfile,
  validateEditionTaskSkillParity,
  validateSkillPackage,
  verifyPinnedEditionTaskSkillParity,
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
    assert.match(entry.profile.boundaries.approval_authority, new RegExp(`^${entry.product}(?:-approval-(?:executor|signer))$`, "u"));
  }
});

test("every declared agent definition carries Shinrai attribution", () => {
  for (const entry of profiles) {
    const definitions = [
      entry.profile.runtime.agent_definition,
      ...entry.profile.orchestration.reviewers.map((reviewer) => reviewer.definition),
    ];
    for (const definition of definitions) {
      const body = readFileSync(join(root, definition), "utf8");
      assert.match(body, /built by Shinrai|Built by Shinrai/u, `${entry.product}:${definition}`);
      assert.doesNotMatch(body, /\bOpen Design\b/u, `${entry.product}:${definition}`);
    }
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
    { corporate: 5, education: 5, factory: 6 },
  );
  for (const { profile } of profiles) {
    for (const route of profile.skills.task_routes) {
      const plan = planAgentTask(profile, { task_id: route.task });
      assert.equal(plan.task_id, route.task);
      assert.equal(plan.skill_path, route.skill);
      assert.equal(plan.skill_sha256, route.skill_sha256);
      assert.deepEqual(plan.edition_tasks, route.edition_tasks);
      assert.deepEqual(plan.capabilities, route.capabilities);
      assert.deepEqual(validateSkillPackage(join(root, route.skill)), []);
      assert.equal(exactSkillSha256(readFileSync(join(root, route.skill))), route.skill_sha256);
    }
    assert.equal(planAgentTask(profile, {}).task_id, profile.skills.default_task);
    assert.throws(() => planAgentTask(profile, { task_id: "undeclared-task" }), /unsupported task_id/u);
  }
});

test("root task granularity maps every pinned edition task to the same exact skill", () => {
  const summaries = verifyPinnedEditionTaskSkillParity(root, profiles);
  assert.deepEqual(
    summaries.map(({ product, task_count, skill_count }) => ({ product, task_count, skill_count })),
    [
      { product: "corporate", task_count: 9, skill_count: 5 },
      { product: "education", task_count: 7, skill_count: 5 },
      { product: "factory", task_count: 6, skill_count: 6 },
    ],
  );
});

test("root and edition package bytes match the separately declared package digest", () => {
  const editionDirectories = {
    corporate: "Shinrai-Corporate",
    education: "Shinrai-Education",
    factory: "Shinrai-Factory-Edition",
  };
  for (const entry of profiles) {
    const editionRoot = join(root, "projects", editionDirectories[entry.product]);
    const edition = JSON.parse(readFileSync(join(editionRoot, "edition.json"), "utf8"));
    for (const route of entry.profile.skills.task_routes) {
      const skillId = route.skill.split("/").at(-2);
      const expected = edition.task_skills[route.edition_tasks[0]].skill_package_sha256;
      assert.equal(inspectSkillPackageSync(dirname(join(root, route.skill))).skill_package_sha256, expected);
      assert.equal(inspectSkillPackageSync(join(editionRoot, "skills", skillId)).skill_package_sha256, expected);
    }
  }
});

test("edition parity rejects missing tasks, digest drift, and ambiguous legacy fields", () => {
  const profile = corporate.profile;
  const taskSkills = {};
  for (const route of profile.skills.task_routes) {
    const id = route.skill.split("/").at(-2);
    for (const task of route.edition_tasks) {
      taskSkills[task] = {
        id,
        skill_sha256: route.skill_sha256,
        skill_package_sha256: `sha256:${"a".repeat(64)}`,
      };
    }
  }
  const edition = {
    manifest_version: 2,
    edition_id: "corporate",
    approval_authority: "corporate-approval-executor",
    task_skills: taskSkills,
  };
  assert.deepEqual(validateEditionTaskSkillParity(profile, edition), []);

  const unsafe = structuredClone(edition);
  delete unsafe.task_skills.mail_draft;
  unsafe.task_skills.knowledge_query.skill_sha256 = `sha256:${"b".repeat(64)}`;
  unsafe.task_skills.mail_triage.sha256 = unsafe.task_skills.mail_triage.skill_sha256;
  unsafe.approval_authority = "education-approval-executor";
  const errors = validateEditionTaskSkillParity(profile, unsafe);
  assert.ok(errors.some((error) => error.includes("missing edition task \"mail_draft\"")));
  assert.ok(errors.some((error) => error.includes("knowledge_query") && error.includes("!= root")));
  assert.ok(errors.some((error) => error.includes("ambiguous legacy digest field")));
  assert.ok(errors.some((error) => error.includes("approval_authority")));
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
  const orchestratorRoute = factory.profile.skills.task_routes.find((route) => route.task === "coordinate-work");
  assert.ok(orchestratorRoute);
  const reviewersStarted = deferred();
  const allowReports = deferred();
  const calls = [];
  let started = 0;
  const resultPromise = executeBoundedReview({
    profile: factory.profile,
    input: { task_id: "coordinate-work", source_pages: 3, evidence_conflict: true, proposed_geometry: true },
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
      assert.equal(invocation.skill_id, "shinrai-factory-orchestrator");
      assert.equal(invocation.skill_sha256, orchestratorRoute.skill_sha256);
      assert.match(invocation.skill_instructions, /# SHINRAI Factory Orchestrator/u);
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
  assert.ok(calls.every((call) => call.skill_path.endsWith("/shinrai-factory-orchestrator/SKILL.md")));
  assert.equal(new Set(calls.map((call) => call.skill_sha256)).size, 1);
  assert.equal(calls.some((call) => call.phase === "reconcile"), false);

  allowReports.resolve();
  const result = await resultPromise;
  assert.equal(result.reviewers.length, 2);
  assert.match(result.reconciliation, /reconciled review artifact/u);
  assert.equal(calls.filter((call) => call.can_write).length, 1);
});

test("an exact SKILL.md mismatch fails before any agent starts", async () => {
  const workspace = mkdtempSync(join(tmpdir(), "shinrai-agent-skill-"));
  const route = factory.profile.skills.task_routes[0];
  const sourceDirectory = dirname(join(root, route.skill));
  const targetDirectory = dirname(join(workspace, route.skill));
  mkdirSync(dirname(targetDirectory), { recursive: true });
  cpSync(sourceDirectory, targetDirectory, { recursive: true });
  const targetSkill = join(workspace, route.skill);
  writeFileSync(targetSkill, `${readFileSync(targetSkill, "utf8")}\nUnattested instruction.\n`);
  let calls = 0;
  try {
    await assert.rejects(
      executeBoundedReview({
        profile: factory.profile,
        input: { task_id: route.task, source_pages: 3, evidence_conflict: true },
        root: workspace,
        runAgent: async () => {
          calls += 1;
          return { report: "must not run" };
        },
      }),
      /selected skill digest mismatch/u,
    );
    assert.equal(calls, 0);
  } finally {
    rmSync(workspace, { recursive: true, force: true });
  }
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

test("reviewers cannot mutate shared nested evidence before primary reconciliation", async () => {
  const input = { task_id: "coordinate-work", source_pages: 2, evidence: { title: "source truth" } };
  const observed = [];
  await executeBoundedReview({
    profile: factory.profile,
    input,
    root,
    runAgent: async (invocation) => {
      observed.push(invocation.input.evidence.title);
      assert.equal(Object.isFrozen(invocation.input), true);
      assert.equal(Object.isFrozen(invocation.input.evidence), true);
      assert.throws(() => { invocation.input.evidence.title = "tampered"; }, TypeError);
      return { report: "grounded" };
    },
  });
  assert.ok(observed.every((value) => value === "source truth"));
  assert.equal(input.evidence.title, "source truth");
});

test("profile admission rejects external MCP and a writable reviewer", () => {
  const unsafe = structuredClone(factory.profile);
  unsafe.boundaries.external_mcp = true;
  unsafe.orchestration.reviewers[0].read_only = false;
  const errors = validateAgenticChatProfile(unsafe, "factory");
  assert.ok(errors.includes("boundaries.external_mcp must be false"));
  assert.ok(errors.some((error) => error.includes("must be read_only")));
});

test("profile admission requires exact skill attestation and explicit edition mappings", () => {
  const unsafe = structuredClone(factory.profile);
  delete unsafe.skills.task_routes[0].skill_sha256;
  unsafe.skills.task_routes[1].edition_tasks = unsafe.skills.task_routes[0].edition_tasks;
  const errors = validateAgenticChatProfile(unsafe, "factory");
  assert.ok(errors.some((error) => error.includes("exact skill_sha256")));
  assert.ok(errors.some((error) => error.includes("mapped by more than one root task route")));
});

test("the CLI validates the registry and exposes a future-product template", () => {
  const validation = execFileSync(process.execPath, [profileTool, "validate", "--root", root], { encoding: "utf8" });
  assert.match(validation, /PASS: corporate, education, factory/u);
  const template = execFileSync(process.execPath, [profileTool, "template", "--root", root], { encoding: "utf8" });
  assert.match(template, /replace-with-product-id/u);
  assert.match(template, /"adapter": "grok-build"/u);
  assert.match(template, /"task_routes"/u);
  assert.match(template, /replace-with-skill-name\/SKILL\.md/u);
  assert.match(template, /"skill_sha256": "sha256:[a-f0-9]{64}"/u);
  assert.match(template, /"edition_tasks"/u);
});
