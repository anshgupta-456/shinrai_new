import assert from "node:assert/strict";
import { mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join, resolve } from "node:path";
import test from "node:test";

import { validateCapabilityRegistry } from "../verify-shinrai-capability-packs.mjs";

const root = resolve(import.meta.dirname, "../..");
const registryPath = join(root, "deploy/shinrai-design/capability-packs.json");

function cloneRegistry() {
  return JSON.parse(readFileSync(registryPath, "utf8"));
}

function withRegistry(registry, fn) {
  const directory = mkdtempSync(join(tmpdir(), "shinrai-capability-packs-"));
  const path = join(directory, "capability-packs.json");
  writeFileSync(path, JSON.stringify(registry, null, 2));
  try {
    return fn(path);
  } finally {
    rmSync(directory, { recursive: true, force: true });
  }
}

test("capability pack registry validates the three Shinrai product bundles", () => {
  const summary = validateCapabilityRegistry(registryPath);
  assert.equal(summary.pack_count, 12);
  assert.deepEqual(
    summary.products.map(({ product, pack_count, task_count, module_count }) => ({ product, pack_count, task_count, module_count })),
    [
      { product: "corporate", pack_count: 7, task_count: 9, module_count: 9 },
      { product: "education", pack_count: 6, task_count: 7, module_count: 8 },
      { product: "factory", pack_count: 7, task_count: 6, module_count: 9 },
    ],
  );
});

test("Education cannot silently admit communication packs", () => {
  const registry = cloneRegistry();
  const mail = registry.product_bundles.corporate.packs.find((pack) => pack.pack_id === "mail");
  registry.product_bundles.education.packs.push(mail);
  withRegistry(registry, (path) => {
    assert.throws(() => validateCapabilityRegistry(path), /education is not admitted by mail/u);
  });
});

test("product bundles admit packs by immutable digest", () => {
  const registry = cloneRegistry();
  registry.product_bundles.corporate.packs.find((pack) => pack.pack_id === "mail").pack_digest = `sha256:${"0".repeat(64)}`;
  withRegistry(registry, (path) => {
    assert.throws(() => validateCapabilityRegistry(path), /corporate pack mail digest does not match registry/u);
  });
});

test("pack source boundaries must point at real repository-owned source", () => {
  const registry = cloneRegistry();
  registry.packs.find((pack) => pack.pack_id === "files").source_boundary = "projects/Shinrai-Design/platform-core";
  withRegistry(registry, (path) => {
    assert.throws(() => validateCapabilityRegistry(path), /files source_boundary does not exist/u);
  });
});

test("external-effect MCPs must stay draft-only and approval-gated", () => {
  const registry = cloneRegistry();
  const mail = registry.packs.find((pack) => pack.pack_id === "mail");
  mail.mcp.draft_only = false;
  withRegistry(registry, (path) => {
    assert.throws(() => validateCapabilityRegistry(path), /mail external-effect MCP must be draft-only/u);
  });
});

test("Factory CAD keeps fresh reauthentication and one-use approval", () => {
  const registry = cloneRegistry();
  const cad = registry.packs.find((pack) => pack.pack_id === "factory-cad");
  cad.fresh_reauthentication = false;
  withRegistry(registry, (path) => {
    assert.throws(() => validateCapabilityRegistry(path), /factory-cad requires fresh reauthentication/u);
  });
});

test("Factory CAD fails closed without semantic source coverage", () => {
  const registry = cloneRegistry();
  const cad = registry.packs.find((pack) => pack.pack_id === "factory-cad");
  cad.semantic_gate.complete_requirement_coverage = false;
  withRegistry(registry, (path) => {
    assert.throws(() => validateCapabilityRegistry(path), /factory-cad requires complete requirement coverage/u);
  });
});

test("Factory CAD blocks legacy requests and binds exact source artifacts", () => {
  const registry = cloneRegistry();
  const cad = registry.packs.find((pack) => pack.pack_id === "factory-cad");
  cad.semantic_gate.legacy_artifacts = "viewable";
  withRegistry(registry, (path) => {
    assert.throws(() => validateCapabilityRegistry(path), /factory-cad must block legacy CAD artifacts/u);
  });

  cad.semantic_gate.legacy_artifacts = "blocked";
  cad.semantic_gate.source_binding = [".factory/review-data.json"];
  withRegistry(registry, (path) => {
    assert.throws(() => validateCapabilityRegistry(path), /factory-cad must bind the intake and review artifacts/u);
  });
});

test("Factory CAD binds ownership, typed review grammar, safe source reads, and artifact access", () => {
  const registry = cloneRegistry();
  const cad = registry.packs.find((pack) => pack.pack_id === "factory-cad");
  for (const [field, value, message] of [
    ["coverage_ownership", "ambiguous", /unambiguous source-feature ownership/u],
    ["normalized_grammar", "free_form", /typed normalized review grammar/u],
    ["source_reads", "pathname_only", /handle-bound nofollow source reads/u],
    ["artifact_access", "file_exists", /current source and kernel verification/u],
    ["artifact_integrity", "unsigned", /daemon-only authenticated integrity/u],
    ["artifact_namespace", "ordinary_project_files", /reserved artifact namespace/u],
    ["artifact_storage", "project_files", /outside the generic project filesystem/u],
    ["artifact_serving", "reopen_after_check", /one validated snapshot/u],
    ["generic_mutations", "allowed", /block generic artifact mutations/u],
    ["search_exposure", "included", /excluded from generic search/u],
  ]) {
    const previous = cad.semantic_gate[field];
    cad.semantic_gate[field] = value;
    withRegistry(registry, (path) => {
      assert.throws(() => validateCapabilityRegistry(path), message);
    });
    cad.semantic_gate[field] = previous;
  }
});

test("Factory CAD admits only the independent root-to-FD3 integrity-key custody", () => {
  for (const mutate of [
    (cad) => { cad.credential_classes = cad.credential_classes.filter((value) => value !== "factory_cad_artifact_integrity_key"); },
    (cad) => { cad.semantic_gate.artifact_integrity = "server_hmac_sha256"; },
    (cad) => { cad.integrity_key_custody.host_authority = "operator"; },
    (cad) => { cad.integrity_key_custody.host_file_bytes = 64; },
    (cad) => { cad.integrity_key_custody.mount_scope = "factory_services"; },
    (cad) => { cad.integrity_key_custody.runtime_handoff = "environment"; },
    (cad) => { cad.integrity_key_custody.daemon_capabilities = "setuid"; },
    (cad) => { cad.integrity_key_custody.no_new_privileges = false; },
    (cad) => { cad.integrity_key_custody.node_options = "inherited"; },
    (cad) => { cad.integrity_key_custody.backup_publication = "mutable"; },
    (cad) => { cad.integrity_key_custody.agent_environment = "inherited"; },
    (cad) => { cad.integrity_key_custody.token_reuse = "allowed"; },
  ]) {
    const registry = cloneRegistry();
    const cad = registry.packs.find((pack) => pack.pack_id === "factory-cad");
    mutate(cad);
    withRegistry(registry, (path) => {
      assert.throws(() => validateCapabilityRegistry(path), /artifact-integrity|daemon-only|root-to-FD3/u);
    });
  }
});

test("normal UI branding remains Shinrai-only", () => {
  const registry = cloneRegistry();
  registry.platform_contract.normal_ui_forbidden_terms = [];
  withRegistry(registry, (path) => {
    assert.throws(() => validateCapabilityRegistry(path), /normal UI must forbid Open Design branding/u);
  });
});
