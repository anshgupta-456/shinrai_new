import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import test from "node:test";

import {
  loadShinraiDesignEditions,
  validateEdition,
  validatePublicBranding,
} from "../shinrai-design-editions.mjs";

const root = resolve(dirname(fileURLToPath(import.meta.url)), "..", "..");
const entries = loadShinraiDesignEditions(root);

test("Corporate, Education, and Factory are Shinrai Design editions", () => {
  assert.deepEqual(entries.map((entry) => entry.product), ["corporate", "education", "factory"]);
  for (const entry of entries) {
    assert.equal(entry.edition.platform, "shinrai-design");
    assert.equal(entry.profile.runtime.adapter, "grok-build");
    assert.equal(entry.profile.runtime.transport, "acp");
    assert.equal(entry.profile.runtime.model, "shinrai-genius");
    assert.equal(entry.edition.compatibility_runtime, "none");
    assert.equal(entry.edition.approval_authority, entry.profile.boundaries.approval_authority);
    assert.equal(validateEdition(entry.edition, {
      product: entry.product,
      display_name: entry.edition.display_name,
      agentic_chat_profile: entry.edition.agentic_chat_profile,
    }, entry.profile).length, 0);
  }
});

test("only Factory is active before Corporate and Education live migration proof", () => {
  assert.deepEqual(
    Object.fromEntries(entries.map((entry) => [entry.product, entry.edition.activation])),
    { corporate: "candidate", education: "candidate", factory: "active" },
  );
});

test("edition routes and namespaces are unique and product-bound", () => {
  assert.equal(new Set(entries.map((entry) => entry.edition.route_base)).size, entries.length);
  assert.equal(new Set(entries.map((entry) => entry.edition.data_namespace)).size, entries.length);
  for (const entry of entries) {
    assert.equal(entry.edition.route_base, `/${entry.product}`);
    assert.equal(entry.edition.data_namespace, entry.product);
  }
});

test("agent task skills cover every declared edition capability", () => {
  for (const entry of entries) {
    const covered = new Set(entry.profile.skills.task_routes.flatMap((route) => route.capabilities));
    assert.deepEqual([...covered].sort(), [...entry.edition.capabilities].sort());
  }
});

test("public product contracts reject the retired upstream label", () => {
  const errors = validatePublicBranding(root, ["Open Design", "open-design", "open_design"]);
  assert.deepEqual(errors, []);
});

test("the CLI validates all editions", () => {
  const output = execFileSync(process.execPath, [
    join(root, "ops", "shinrai-design-editions.mjs"),
    "validate",
    "--root",
    root,
  ], { encoding: "utf8" });
  assert.match(output, /PASS: corporate, education, factory/u);
  const template = execFileSync(process.execPath, [
    join(root, "ops", "shinrai-design-editions.mjs"),
    "template",
    "--root",
    root,
  ], { encoding: "utf8" });
  assert.match(template, /replace-with-product-id/u);
  assert.match(template, /"platform": "shinrai-design"/u);
});
