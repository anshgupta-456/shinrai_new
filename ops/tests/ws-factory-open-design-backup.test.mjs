import assert from "node:assert/strict";
import { execFileSync, spawnSync } from "node:child_process";
import { createHash, createHmac, randomBytes } from "node:crypto";
import { existsSync } from "node:fs";
import { chmod, lstat, mkdir, mkdtemp, readFile, rm, writeFile } from "node:fs/promises";
import { join, resolve } from "node:path";
import test from "node:test";

const root = resolve(new URL("../..", import.meta.url).pathname);
const backup = join(root, "ops", "ws-factory-open-design-backup.sh");
const restore = join(root, "ops", "ws-factory-open-design-restore-drill.sh");
const deploy = join(root, "ops", "ws-factory-open-design-deploy.sh");
const orphanMaintenance = join(root, "ops", "ws-factory-mail-orphans.sh");
const verifier = join(root, "ops", "lib", "verify-factory-cad-backup.mjs");
const tempRoot = existsSync("/private/tmp") ? "/private/tmp" : "/tmp";
const AUTH_CONTEXT = "shinrai-factory-cad-verification-v1\0";
const CANONICAL_CAD_HMAC_HOST_PATH = "/var/lib/shinrai/secrets/factory/cad-artifact-hmac-key";

function canonical(value) {
  if (Array.isArray(value)) return `[${value.map(canonical).join(",")}]`;
  if (value && typeof value === "object") {
    return `{${Object.keys(value).sort().map((key) => `${JSON.stringify(key)}:${canonical(value[key])}`).join(",")}}`;
  }
  return JSON.stringify(value);
}

function sha256(value) {
  return createHash("sha256").update(value).digest("hex");
}

async function fixture() {
  const temporary = await mkdtemp(join(tempRoot, "shinrai-factory-recovery-"));
  const stage = join(temporary, "stage");
  const scratch = join(temporary, "scratch");
  const payload = join(temporary, "payload");
  await mkdir(stage, { mode: 0o700 });
  const generationId = "20260721T000000Z-1234";
  const generationRoot = join(stage, "generations", generationId);
  await mkdir(generationRoot, { recursive: true, mode: 0o700 });
  await chmod(join(stage, "generations"), 0o700);
  await chmod(generationRoot, 0o700);
  await mkdir(scratch, { mode: 0o700 });
  const openDesign = join(payload, "open-design");
  const store = join(openDesign, "factory-cad-artifacts");
  await mkdir(store, { recursive: true, mode: 0o700 });
  const database = join(openDesign, "app.sqlite");
  execFileSync("sqlite3", [database, "CREATE TABLE recovery(id INTEGER PRIMARY KEY, value TEXT); INSERT INTO recovery(value) VALUES('do-not-print');"]);
  for (const serviceRoot of ["mail-intake", "auth", "gbrain"])
    await mkdir(join(payload, serviceRoot), { recursive: true, mode: 0o700 });

  for (const support of ["locks", "tombstones", "deleted-buckets"]) await mkdir(join(store, support), { mode: 0o700 });
  const deletedProjectKey = sha256("deleted-project");
  await writeFile(join(store, "tombstones", `${deletedProjectKey}.json`), `${JSON.stringify({
    schemaVersion: 1,
    status: "factory_cad_project_deleted",
    projectKey: deletedProjectKey,
    deletedAt: "2026-07-21T00:00:00.000Z",
  })}\n`);

  const quarantineProjectKey = sha256("legacy-project");
  const quarantineId = `${quarantineProjectKey}-1784592000000-0123456789abcdef0123456789abcdef`;
  const quarantine = join(store, "legacy-quarantine", quarantineId);
  await mkdir(quarantine, { recursive: true, mode: 0o700 });
  await writeFile(join(quarantine, "legacy-model.stl"), "legacy non-serving bytes\n");
  await writeFile(join(store, "legacy-quarantine", "latest.json"), `${JSON.stringify({
    schemaVersion: 1,
    status: "legacy_project_cad_quarantined_non_serving",
    movedAt: "2026-07-21T00:00:00.000Z",
    count: 1,
    records: [{ projectKey: quarantineProjectKey, quarantineId }],
  }, null, 2)}\n`);

  const authority = randomBytes(32);
  const authorityPath = join(payload, "authority", "cad-artifact-hmac-key");
  await mkdir(join(payload, "authority"), { recursive: true, mode: 0o700 });
  await writeFile(authorityPath, authority, { mode: 0o400 });
  await chmod(authorityPath, 0o400);
  const projectId = "factory-project-recovery";
  const projectKey = sha256(projectId);
  const generation = "0123456789abcdef0123456789abcdef";
  const generationPath = join(store, projectKey, "generations", generation);
  await mkdir(generationPath, { recursive: true, mode: 0o700 });
  const artifacts = {
    "model.step": Buffer.from("ISO-10303-21;\nEND-ISO-10303-21;\n"),
    "model.stl": Buffer.from("solid recovery\nendsolid recovery\n"),
    "model-preview.svg": Buffer.from("<svg xmlns=\"http://www.w3.org/2000/svg\"></svg>\n"),
  };
  for (const [name, value] of Object.entries(artifacts)) await writeFile(join(generationPath, name), value, { mode: 0o600 });
  const authenticated = {
    schemaVersion: 2,
    status: "draft_non_manufacturing",
    projectId,
    artifactSha256: {
      step: sha256(artifacts["model.step"]),
      stl: sha256(artifacts["model.stl"]),
      staticPreview: sha256(artifacts["model-preview.svg"]),
    },
  };
  const verification = {
    ...authenticated,
    integrityAuthenticatorSha256: createHmac("sha256", authority)
      .update(AUTH_CONTEXT, "utf8").update(canonical(authenticated), "utf8").digest("hex"),
  };
  await writeFile(join(generationPath, "verification.json"), `${JSON.stringify(verification)}\n`, { mode: 0o600 });
  await writeFile(join(store, projectKey, "current.json"), `${JSON.stringify({ generation })}\n`, { mode: 0o600 });
  authority.fill(0);

  const environmentValue = Buffer.from(
    `FACTORY_AUTH_SECRETS_DIR=/home/dev/.shinrai/factory-open-design-auth\n` +
    `FACTORY_CAD_ARTIFACT_HMAC_KEY_HOST_FILE=${CANONICAL_CAD_HMAC_HOST_PATH}\n`,
  );
  const environmentPath = join(payload, "protected", "factory-environment", "value");
  await mkdir(join(payload, "protected", "factory-environment"), { recursive: true, mode: 0o700 });
  await writeFile(environmentPath, environmentValue, { mode: 0o600 });
  const authSecrets = {
    "operator-password": Buffer.from("password123\n"),
    "session-signing-key": randomBytes(32),
    "cad-approval-signing-key": randomBytes(32),
    "platform-cad-bridge-token": randomBytes(32),
  };
  const authSecretsPath = join(payload, "protected", "factory-auth-secrets");
  await mkdir(authSecretsPath, { recursive: true, mode: 0o700 });
  await chmod(authSecretsPath, 0o700);
  for (const [name, bytes] of Object.entries(authSecrets)) await writeFile(join(authSecretsPath, name), bytes, { mode: 0o600 });

  const artifactBytes = Object.values(artifacts).reduce((total, value) => total + value.length, 0);
  const archive = join(generationRoot, "data.tar.gz");
  const manifest = join(generationRoot, "manifest.txt");
  async function repack() {
    if (existsSync(archive)) await chmod(archive, 0o600);
    if (existsSync(manifest)) await chmod(manifest, 0o600);
    execFileSync("tar", ["-C", payload, "-czf", archive, "."]);
    const digest = execFileSync("sha256sum", [archive], { encoding: "utf8" }).split(/\s+/u)[0];
    const uid = process.getuid();
    const gid = (await lstat(openDesign)).gid;
    const lines = [
      "schema_version=3", `generation_id=${generationId}`, "archive_file=data.tar.gz", "created_at=2026-07-21T00:00:00Z", "container=test", "image=test", "volume=test",
      "mail_container=test", "mail_image=test", "mail_volume=test", "auth_container=test", "auth_volume=test",
      "gbrain_container=test", "gbrain_volume=test",
      `open_design_uid=${uid}`, `open_design_gid=${gid}`, `mail_uid=${uid}`, `mail_gid=${gid}`,
      `auth_uid=${uid}`, `auth_gid=${gid}`, `gbrain_uid=${uid}`, `gbrain_gid=${gid}`,
      `archive_sha256=${digest}`, "open_design_sqlite_integrity=ok", "mail_sqlite_integrity=not_created",
      "auth_sqlite_integrity=not_created", "gbrain_sqlite_integrity=not_created", "mail_orphan_report_sha256=not_created",
      "cad_store_relative_path=open-design/factory-cad-artifacts",
      "cad_authority_relative_path=authority/cad-artifact-hmac-key", "cad_authority_mode=400",
      "cad_authority_bytes=32", "cad_authority_links=1", "cad_projects=1", "cad_generations=1",
      `cad_artifact_bytes=${artifactBytes}`, "cad_authentication=pass", "cad_nonmutation=pass",
      "environment_relative_path=protected/factory-environment/value", `environment_uid=${uid}`,
      `environment_gid=${gid}`, "environment_mode=600", `environment_bytes=${(await lstat(environmentPath)).size}`, "environment_links=1",
      "auth_secrets_relative_path=protected/factory-auth-secrets", `auth_secrets_uid=${uid}`,
      `auth_secrets_gid=${gid}`, "auth_secrets_mode=700",
    ];
    for (const [name, bytes] of Object.entries(authSecrets)) {
      const field = name.replaceAll("-", "_");
      lines.push(
        `${field}_relative_path=protected/factory-auth-secrets/${name}`,
        `${field}_uid=${uid}`,
        `${field}_gid=${gid}`,
        `${field}_mode=600`,
        `${field}_bytes=${bytes.length}`,
        `${field}_links=1`,
      );
    }
    assert.equal(lines.length, 72);
    await writeFile(manifest, `${lines.join("\n")}\n`, { mode: 0o600 });
    await chmod(archive, 0o400);
    await chmod(manifest, 0o400);
  }
  await repack();
  await writeFile(join(stage, "LATEST"), `${generationId}\n`, { mode: 0o400 });
  await chmod(join(stage, "LATEST"), 0o400);
  return { temporary, stage, scratch, payload, generationPath, authorityPath, environmentPath, authSecretsPath, repack };
}

function runRestore(value) {
  return spawnSync("bash", [restore], {
    encoding: "utf8",
    env: {
      ...process.env,
      SHINRAI_REPO: root,
      SHINRAI_FACTORY_BACKUP_TEST_MODE: "1",
      FACTORY_OPEN_DESIGN_BACKUP_DIR: value.stage,
      FACTORY_OPEN_DESIGN_RESTORE_SCRATCH_ROOT: value.scratch,
    },
  });
}

test("standalone recovery contract captures authority and CAD store without mutating live data or flattening owners", async () => {
  const source = `${await readFile(backup, "utf8")}\n${await readFile(restore, "utf8")}`;
  const deploySource = await readFile(deploy, "utf8");
  assert.match(source, /\/var\/lib\/shinrai-backups\/factory-open-design/u);
  assert.match(source, /authority\/cad-artifact-hmac-key/u);
  assert.match(source, /cad_hash_before[\s\S]*cad_hash_snapshot[\s\S]*cad_hash_after/u);
  assert.match(source, /cad_nonmutation=pass/u);
  assert.match(source, /GENERATIONS_DIR="\$STAGE_DIR\/generations"/u);
  assert.match(source, /mv -T "\$generation_work" "\$final_generation"/u);
  assert.match(source, /mv -T "\$latest_tmp" "\$latest"/u);
  assert.match(source, /schema_version=3/u);
  for (const name of ["operator-password", "session-signing-key", "cad-approval-signing-key", "platform-cad-bridge-token"])
    assert.match(source, new RegExp(name, "u"));
  assert.doesNotMatch(source, /mv[^\n]*factory-cad-artifacts/u);
  assert.doesNotMatch(source, /--owner=0|--group=0/u);
  assert.match(source, /--same-owner --same-permissions --numeric-owner/u);
  assert.match(source, /open_design_uid=1001/u);
  assert.match(source, /gbrain_uid=10001/u);
  assert.match(source, /! -uid "\$service_uid"/u);
  assert.match(source, /! -gid "\$service_gid"/u);
  assert.doesNotMatch(source, /cad_authority_(?:sha|digest)|key_sha/u);
  assert.doesNotMatch(source, /STAGE_READER_GROUP|chmod 0644/u);
  assert.match(source, /legacy_review_backup_root="\$copy_dir\/open-design\/review-repair-backups"/u);
  assert.ok(source.includes("! \\( -type d -uid 0 -gid 0 -perm 0755 \\)"));
  assert.match(source, /legacy review-backup tree contains unsupported custody drift/u);
  assert.match(source, /find "\$legacy_review_backup_root" -xdev -type d -uid 0 -gid 0 -perm 0755 -print0/u);
  assert.match(source, /chmod 0700 "\$legacy_review_directory"/u);
  assert.match(source, /restored \$role tree contains a file the service cannot read/u);
  assert.match(source, /e2e-inbox\/\*\.pdf/u);
  assert.match(source, /agent-home\/\\\.local\/share\/opencode\/snapshot\/global\//u);
  assert.match(source, /\/00-mail\/\[a-f0-9\]\{8\}/u);
  assert.match(source, /\(original\\\.eml\|message\\\.json\|attachments\/\[\^\/\]\+\)/u);
  assert.match(source, /\(client\\\.json\|projects\/\[\^\/\]\+\/project\\\.json\)/u);
  assert.match(source, /raw\/\[a-f0-9\]\{8\}[\s\S]*attachments\/\[a-f0-9\]\{8\}/u);
  assert.equal((source.match(/contains an unsupported read-only directory/gu) || []).length, 2);
  assert.equal((source.match(/contains an unsupported read-only file/gu) || []).length, 2);
  assert.doesNotMatch(source, /python3 "\$ORPHAN_TOOL" inspect/u);
  assert.match(source, /mail_snapshot_image="\$\(docker inspect -f '\{\{\.Image\}\}' "\$MAIL_CONTAINER"\)"/u);
  assert.match(source, /docker run --rm[\s\S]*--user "\$mail_uid:\$mail_gid"[\s\S]*--network none[\s\S]*--read-only[\s\S]*--cap-drop ALL[\s\S]*--security-opt no-new-privileges:true[\s\S]*--volume "\$copy_dir\/mail-intake:\/data"[\s\S]*"\$mail_snapshot_image"[\s\S]*--snapshot-copy/u);
  assert.match(deploySource, /"\$BACKUP_SCRIPT"\s+"\$RESTORE_DRILL_SCRIPT"/u);
  assert.match(source, /standalone Factory recovery boundary is partial: found \$present_volume_count of/u);
  assert.match(source, /api\/runs\?status=active/u);
  assert.match(source, /active Factory runs did not drain within/u);
  assert.match(source, /cannot verify the active Factory run boundary; refusing to stop the service/u);
  assert.ok(
    source.indexOf("wait_for_active_factory_runs") < source.indexOf('stop_if_running "$CONTAINER"'),
    "active runs must drain before the Factory application is stopped",
  );
});

test("standalone backup no-ops only for an all-absent four-volume boundary and fails on partial state", async (t) => {
  const temporary = await mkdtemp(join(tempRoot, "shinrai-factory-boundary-"));
  t.after(() => rm(temporary, { recursive: true, force: true }));
  const bin = join(temporary, "bin");
  await mkdir(bin);
  const docker = join(bin, "docker");
  await writeFile(
    docker,
    "#!/bin/sh\n[ \"$1\" = volume ] && [ \"$2\" = ls ] || exit 64\n[ -z \"${FAKE_FACTORY_VOLUME:-}\" ] || printf '%s\\n' \"$FAKE_FACTORY_VOLUME\"\n",
    { mode: 0o755 },
  );
  await writeFile(join(bin, "flock"), "#!/bin/sh\nexit 0\n", { mode: 0o755 });
  const baseEnv = {
    ...process.env,
    PATH: `${bin}:${process.env.PATH}`,
    SHINRAI_REPO: root,
    SHINRAI_FACTORY_BACKUP_TEST_MODE: "1",
  };
  const absent = spawnSync("bash", [backup], { encoding: "utf8", env: baseEnv });
  assert.equal(absent.status, 0, `${absent.stdout}\n${absent.stderr}`);
  assert.match(absent.stdout, /boundary is absent; nothing to back up/u);
  const partial = spawnSync("bash", [backup], {
    encoding: "utf8",
    env: { ...baseEnv, FAKE_FACTORY_VOLUME: "shinrai-factory-open-design_factory-open-design-data" },
  });
  assert.notEqual(partial.status, 0);
  assert.match(partial.stderr, /boundary is partial: found 1 of 4 exact volumes/u);
});

test("mail orphan reconciliation consumes only a short-lived projected inventory lease", async () => {
  const source = await readFile(orphanMaintenance, "utf8");
  assert.match(source, /ws-factory-open-design-restore-drill\.sh/u);
  assert.match(source, /\$STAGE_DIR\/LATEST/u);
  assert.match(source, /mail-recovery-lease\.tar\.gz/u);
  assert.match(source, /--user 1001:1001/u);
  assert.match(source, /--cap-drop ALL/u);
  assert.match(source, /--security-opt no-new-privileges:true/u);
  assert.match(source, /tar -xOzf "\$archive" \.\/mail-orphans\.json/u);
  assert.match(source, /LOCK_FILE="\$LOCK_DIR\/mail-orphans\.lock"/u);
  assert.match(source, /flock -n 9 \|\| die "another Factory mail maintenance operation is active"/u);
  assert.ok(
    source.indexOf("flock -n 9") < source.indexOf("was_running="),
    "host lock must cover the original running-state observation and all stop/restart actions",
  );
  assert.match(source, /docker inspect -f '\{\{\.Image\}\}'/u);
  assert.doesNotMatch(source, /\.Config\.Image/u);
  assert.match(source, /stat -c %h "\$latest"[\s\S]*== "1"/u);
  assert.match(source, /"\$RESTORE_SCRIPT" --generation "\$generation_id"/u);
  assert.ok(
    source.indexOf('IFS= read -r generation_id <"$latest"') < source.indexOf('"$RESTORE_SCRIPT" --generation "$generation_id"'),
    "the immutable generation must be selected before its exact restore drill",
  );
  assert.doesNotMatch(source, /chmod 0644|--volume "\$STAGE_DIR:\/backup:ro"/u);
});

test("fresh scratch restore authenticates a realistic store, support roots, CAD bytes, and service ownership", async (t) => {
  const value = await fixture();
  t.after(() => rm(value.temporary, { recursive: true, force: true }));
  const direct = spawnSync("node", [verifier, join(value.payload, "open-design", "factory-cad-artifacts"), value.authorityPath], { encoding: "utf8" });
  assert.equal(direct.status, 0, direct.stderr);
  assert.match(direct.stdout, /^1\|1\|[0-9]+\n$/u);
  const result = runRestore(value);
  assert.equal(result.status, 0, `${result.stdout}\n${result.stderr}`);
  assert.match(result.stdout, /PASS: fresh scratch restored 1 authenticated CAD projects, 1 generations/u);
  assert.doesNotMatch(result.stdout + result.stderr, /do-not-print/u);
});

test("self-consistent archive tampering cannot authenticate old CAD bytes", async (t) => {
  const value = await fixture();
  t.after(() => rm(value.temporary, { recursive: true, force: true }));
  await writeFile(join(value.generationPath, "model.stl"), "forged replacement bytes\n", { mode: 0o600 });
  await value.repack();
  const result = runRestore(value);
  assert.notEqual(result.status, 0);
  assert.match(result.stderr, /cannot authenticate old Factory CAD bytes/u);
});

test("a self-consistent archive with the wrong 32-byte authority fails closed", async (t) => {
  const value = await fixture();
  t.after(() => rm(value.temporary, { recursive: true, force: true }));
  await chmod(value.authorityPath, 0o600);
  await writeFile(value.authorityPath, randomBytes(32));
  await chmod(value.authorityPath, 0o400);
  await value.repack();
  const result = runRestore(value);
  assert.notEqual(result.status, 0);
  assert.match(result.stderr, /cannot authenticate old Factory CAD bytes/u);
});

test("restore refuses a missing Factory auth secret even when the archive digest is self-consistent", async (t) => {
  const value = await fixture();
  t.after(() => rm(value.temporary, { recursive: true, force: true }));
  await rm(join(value.authSecretsPath, "session-signing-key"));
  await value.repack();
  const result = runRestore(value);
  assert.notEqual(result.status, 0);
  assert.match(result.stderr, /auth-secret directory custody|auth secret custody/u);
});

test("restore refuses weakened Factory auth-secret permissions", async (t) => {
  const value = await fixture();
  t.after(() => rm(value.temporary, { recursive: true, force: true }));
  await chmod(join(value.authSecretsPath, "operator-password"), 0o644);
  await value.repack();
  const result = runRestore(value);
  assert.notEqual(result.status, 0);
  assert.match(result.stderr, /auth secret custody/u);
});

test("restore rejects a self-consistent Factory environment bound to another CAD authority path", async (t) => {
  const value = await fixture();
  t.after(() => rm(value.temporary, { recursive: true, force: true }));
  await writeFile(
    value.environmentPath,
    "FACTORY_AUTH_SECRETS_DIR=/home/dev/.shinrai/factory-open-design-auth\n" +
      "FACTORY_CAD_ARTIFACT_HMAC_KEY_HOST_FILE=/var/lib/shinrai/secrets/factory/other-key\n",
    { mode: 0o600 },
  );
  await value.repack();
  const result = runRestore(value);
  assert.notEqual(result.status, 0);
  assert.match(result.stderr, /not bound to the canonical CAD artifact-integrity authority/u);
});

test("restore rejects duplicate CAD authority bindings in a self-consistent Factory environment", async (t) => {
  const value = await fixture();
  t.after(() => rm(value.temporary, { recursive: true, force: true }));
  await writeFile(
    value.environmentPath,
    `FACTORY_AUTH_SECRETS_DIR=/home/dev/.shinrai/factory-open-design-auth\n` +
      `FACTORY_CAD_ARTIFACT_HMAC_KEY_HOST_FILE=${CANONICAL_CAD_HMAC_HOST_PATH}\n` +
      `FACTORY_CAD_ARTIFACT_HMAC_KEY_HOST_FILE=${CANONICAL_CAD_HMAC_HOST_PATH}\n`,
    { mode: 0o600 },
  );
  await value.repack();
  const result = runRestore(value);
  assert.notEqual(result.status, 0);
  assert.match(result.stderr, /must declare FACTORY_CAD_ARTIFACT_HMAC_KEY_HOST_FILE exactly once/u);
});
