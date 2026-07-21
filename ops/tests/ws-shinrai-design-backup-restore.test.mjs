import assert from "node:assert/strict";
import { execFileSync, spawnSync } from "node:child_process";
import { createHash, randomBytes } from "node:crypto";
import { existsSync } from "node:fs";
import { access, chmod, link, lstat, mkdir, mkdtemp, readFile, rename, rm, symlink, writeFile } from "node:fs/promises";
import { join, resolve } from "node:path";
import test from "node:test";

const root = resolve(new URL("../..", import.meta.url).pathname);
const backup = join(root, "ops", "ws-shinrai-design-candidate-backup.sh");
const restore = join(root, "ops", "ws-shinrai-design-candidate-restore-drill.sh");
const contract = join(root, "ops", "lib", "shinrai-design-candidate-backup-contract.sh");
const bootstrap = join(root, "ops", "ws-bootstrap.sh");
const backupTmpRoot = existsSync("/private/tmp") ? "/private/tmp" : "/tmp";
const restoreGenerationTmpRoot = backupTmpRoot;
const rows = execFileSync("bash", [backup, "--print-contract"], {
  encoding: "utf8",
  env: { ...process.env, SHINRAI_WS_ROOT: root },
}).trim().split("\n").map((line) => {
  const [role, volume, project, kind] = line.split("|");
  return { role, volume, project, kind };
});
const protectedRows = execFileSync("bash", [backup, "--print-protected-contract"], {
  encoding: "utf8",
  env: { ...process.env, SHINRAI_WS_ROOT: root },
}).trim().split("\n").map((line) => {
  const [role, envKey, mode, ownerPolicy = "operator"] = line.split("|");
  return { role, envKey, mode, ownerPolicy };
});
const factorySecretNames = new Map([
  ["factory-operator-password", "operator-password"],
  ["factory-session-signing-key", "session-signing-key"],
  ["factory-cad-approval-signing-key", "cad-approval-signing-key"],
  ["factory-cad-bridge-token", "platform-cad-bridge-token"],
]);

function protectedSourcePath(row) {
  if (row.ownerPolicy === "factory-service") return `/approved/factory-auth-secrets/${factorySecretNames.get(row.role)}`;
  return `/approved/${row.role}`;
}

async function counters(directory) {
  const output = execFileSync("bash", [
    "-lc",
    `if stat -c %s "$1" >/dev/null 2>&1; then
      find "$1" -type f -exec stat -c '%s' {} + | awk '{bytes += $1; files += 1} END {print files + 0, bytes + 0}'
    else
      find "$1" -type f -exec stat -f '%z' {} + | awk '{bytes += $1; files += 1} END {print files + 0, bytes + 0}'
    fi`,
    "counter",
    directory,
  ], { encoding: "utf8" }).trim();
  const [files, bytes] = output.split(/\s+/u).map(Number);
  return { files, bytes };
}

async function createGeneration({
  corruptSqlite = false,
  omitRole = "",
  omitProtectedRole = "",
  unsafeLink = false,
  invalidIntegrityKeySize = false,
  invalidFactoryHmacBinding = false,
  duplicateFactoryHmacBinding = false,
  invalidCandidateOperatorBinding = false,
} = {}) {
  await mkdir(restoreGenerationTmpRoot, { recursive: true });
  const temporary = await mkdtemp(join(restoreGenerationTmpRoot, "shinrai-design-backup-test-"));
  const stage = join(temporary, "stage");
  const generationId = "20260717T000000Z-4242";
  const generation = join(stage, "generations", generationId);
  const payload = join(temporary, "payload");
  await mkdir(generation, { recursive: true, mode: 0o700 });
  await chmod(stage, 0o700);
  await chmod(join(stage, "generations"), 0o700);
  await chmod(generation, 0o700);
  const fixtureGid = (await lstat(stage)).gid;
  for (const row of rows) {
    if (row.role === omitRole) continue;
    const directory = join(payload, "volumes", row.role);
    await mkdir(directory, { recursive: true });
    if (row.kind === "sqlite") {
      const database = join(directory, `${row.role}.db`);
      execFileSync("sqlite3", [database, "CREATE TABLE proof(id INTEGER PRIMARY KEY, value TEXT); INSERT INTO proof(value) VALUES('secret-db-payload-do-not-print');"]);
      if (corruptSqlite && row.role === "identity") {
        await writeFile(database, Buffer.concat([Buffer.from("SQLite format 3\0", "binary"), Buffer.from("broken")]));
      }
    } else {
      await writeFile(join(directory, "inventory.txt"), `${row.role}\n`);
    }
  }
  const protectedSourcePaths = new Map(protectedRows.map((row) => [row.role, protectedSourcePath(row)]));
  const candidateEnvironment = Buffer.from(`${protectedRows
    .filter((row) => row.role !== "candidate-env")
    .map((row) => `${row.envKey}=${invalidCandidateOperatorBinding && row.role === "operator-password"
      ? "/approved/unbound-operator-password"
      : protectedSourcePaths.get(row.role)}`)
    .join("\n")}\n`);
  const factoryHmacPath = invalidFactoryHmacBinding
    ? "/approved/another-cad-artifact-hmac-key"
    : protectedSourcePaths.get("factory-cad-artifact-hmac-key");
  const factoryEnvironment = Buffer.from(
    `FACTORY_AUTH_SECRETS_DIR=/approved/factory-auth-secrets\n` +
      `FACTORY_CAD_ARTIFACT_HMAC_KEY_HOST_FILE=${factoryHmacPath}\n` +
      (duplicateFactoryHmacBinding
        ? `FACTORY_CAD_ARTIFACT_HMAC_KEY_HOST_FILE=${protectedSourcePaths.get("factory-cad-artifact-hmac-key")}\n`
        : ""),
  );
  for (const row of protectedRows) {
    if (row.role === omitProtectedRole) continue;
    const directory = join(payload, "protected", row.role);
    await mkdir(directory, { recursive: true });
    const value = row.ownerPolicy === "root-service"
      ? randomBytes(invalidIntegrityKeySize ? 31 : 32)
      : row.role === "candidate-env"
        ? candidateEnvironment
        : row.role === "factory-environment"
          ? factoryEnvironment
          : Buffer.from(`protected-${row.role}\n`);
    await writeFile(join(directory, "value"), value, { mode: Number.parseInt(row.mode, 8) });
  }
  if (unsafeLink) await symlink("/etc/passwd", join(payload, "volumes", "corporate-blobs", "unsafe-link"));
  const archive = join(generation, "data.tar.gz");
  execFileSync("tar", ["-C", payload, "-czf", archive, "volumes", "protected"]);
  const digest = execFileSync("sha256sum", [archive], { encoding: "utf8" }).split(/\s+/u)[0];
  const manifest = [
    "schema_version=5",
    `generation_id=${generationId}`,
    "created_at=2026-07-17T00:00:00Z",
    "archive_file=data.tar.gz",
    `archive_sha256=${digest}`,
    `volume_count=${rows.length}`,
    `protected_count=${protectedRows.length}`,
    `sqlite_count=${rows.filter((row) => row.kind === "sqlite").length}`,
  ];
  for (const row of rows) {
    const directory = join(payload, "volumes", row.role);
    const { files, bytes } = row.role === omitRole ? { files: 0, bytes: 0 } : await counters(directory);
    manifest.push(`volume.${row.role}.name=${row.volume}`);
    manifest.push(`volume.${row.role}.file_count=${files}`);
    manifest.push(`volume.${row.role}.logical_bytes=${bytes}`);
  }
  for (const row of protectedRows) {
    const value = join(payload, "protected", row.role, "value");
    const bytes = row.role === omitProtectedRole ? 0 : (await lstat(value)).size;
    const content = row.role === omitProtectedRole ? Buffer.alloc(0) : await readFile(value);
    manifest.push(`protected.${row.role}.env_key=${row.envKey}`);
    manifest.push(`protected.${row.role}.path_sha256=${createHash("sha256").update(protectedSourcePaths.get(row.role)).digest("hex")}`);
    manifest.push(`protected.${row.role}.content_sha256=${createHash("sha256").update(content).digest("hex")}`);
    manifest.push(`protected.${row.role}.logical_bytes=${bytes}`);
    manifest.push(`protected.${row.role}.mode=${Number.parseInt(row.mode, 8).toString(8)}`);
    manifest.push(`protected.${row.role}.uid=${process.getuid()}`);
    manifest.push(`protected.${row.role}.gid=${fixtureGid}`);
    manifest.push(`protected.${row.role}.links=1`);
    manifest.push(`protected.${row.role}.owner_policy=${row.ownerPolicy}`);
  }
  await writeFile(join(generation, "manifest.txt"), `${manifest.join("\n")}\n`, { mode: 0o600 });
  await writeFile(join(stage, "LATEST"), `${generationId}\n`, { mode: 0o600 });
  await chmod(archive, 0o400);
  await chmod(join(generation, "manifest.txt"), 0o400);
  await chmod(join(stage, "LATEST"), 0o400);
  return { temporary, stage, generation, archive };
}

function runRestore(stage, extra = []) {
  const scratch = join(stage, "..", "restore-scratch");
  execFileSync("mkdir", ["-p", scratch]);
  execFileSync("chmod", ["700", scratch]);
  return spawnSync("bash", [restore, ...extra], {
    encoding: "utf8",
    env: {
      ...process.env,
      SHINRAI_WS_ROOT: root,
      SHINRAI_BACKUP_TEST_MODE: "1",
      SHINRAI_DESIGN_BACKUP_ROOT: stage,
      SHINRAI_DESIGN_RESTORE_SCRATCH_ROOT: scratch,
    },
  });
}

async function createProtectedFixture() {
  const temporary = await mkdtemp(join(backupTmpRoot, "shinrai-protected-paths-"));
  const approved = join(temporary, "approved");
  const bin = join(temporary, "bin");
  const candidateEnv = join(approved, "candidate.env");
  const poisonPath = join(temporary, "shinrai-backup-must-not-source");
  await mkdir(approved);
  await mkdir(bin);
  await writeFile(join(bin, "docker"), "#!/bin/sh\n[ \"$1\" = volume ] && [ \"$2\" = ls ]\n", { mode: 0o755 });
  const envLines = [`UNUSED_SHELL_PAYLOAD=$(touch ${poisonPath})`];
  const expected = [candidateEnv];
  const factoryAuthDirectory = join(approved, "factory-auth-secrets");
  await mkdir(factoryAuthDirectory, { recursive: true, mode: 0o700 });
  await chmod(factoryAuthDirectory, 0o700);
  let factoryEnvironmentPath = "";
  let factoryHmacPath = "";
  for (const row of protectedRows.slice(1)) {
    const directory = row.ownerPolicy === "factory-service"
      ? factoryAuthDirectory
      : row.ownerPolicy === "root-service"
        ? join(approved, "shinrai", "secrets", "factory")
        : approved;
    if (row.ownerPolicy === "factory-service" || row.ownerPolicy === "root-service") {
      await mkdir(directory, { recursive: true });
      await chmod(directory, 0o700);
      if (row.ownerPolicy === "root-service") {
        await chmod(join(approved, "shinrai"), 0o700);
        await chmod(join(approved, "shinrai", "secrets"), 0o700);
      }
    }
    const path = row.ownerPolicy === "root-service"
      ? join(directory, "cad-artifact-hmac-key")
      : row.ownerPolicy === "factory-service"
        ? join(directory, factorySecretNames.get(row.role))
        : join(directory, `${row.role}.value`);
    await writeFile(path, row.ownerPolicy === "root-service" ? randomBytes(32) : Buffer.from(`super-secret-${row.role}\n`));
    await chmod(path, Number.parseInt(row.mode, 8));
    if (row.role === "factory-environment") factoryEnvironmentPath = path;
    if (row.role === "factory-cad-artifact-hmac-key") factoryHmacPath = path;
    envLines.push(`${row.envKey}=${path}`);
    expected.push(path);
  }
  assert.ok(factoryEnvironmentPath);
  assert.ok(factoryHmacPath);
  await writeFile(
    factoryEnvironmentPath,
    `FACTORY_AUTH_SECRETS_DIR=${factoryAuthDirectory}\n` +
      `FACTORY_CAD_ARTIFACT_HMAC_KEY_HOST_FILE=${factoryHmacPath}\n`,
  );
  await chmod(factoryEnvironmentPath, 0o600);
  await writeFile(candidateEnv, `${envLines.join("\n")}\n`);
  await chmod(candidateEnv, 0o600);
  return { temporary, approved, bin, candidateEnv, expected, poisonPath, factoryEnvironmentPath, factoryHmacPath };
}

function runProtectedPaths(fixture) {
  return spawnSync("bash", [backup, "--print-protected-paths"], {
    encoding: "utf8",
    env: {
      ...process.env,
      PATH: `${fixture.bin}:${process.env.PATH}`,
      SHINRAI_WS_ROOT: root,
      SHINRAI_BACKUP_TEST_MODE: "1",
      SHINRAI_DESIGN_BACKUP_ROOT: join(fixture.temporary, "stage"),
      SHINRAI_DOCKER_VOLUME_ROOT: join(fixture.temporary, "volumes"),
      SHINRAI_DESIGN_BACKUP_LOCK: join(fixture.temporary, "lock", "candidate.lock"),
      SHINRAI_DESIGN_CANDIDATE_ENV: fixture.candidateEnv,
      SHINRAI_DESIGN_BACKUP_TEST_APPROVED_ROOT: fixture.approved,
    },
  });
}

test("contract enumerates the complete exact 21-volume candidate boundary", () => {
  assert.equal(rows.length, 21);
  assert.deepEqual(rows.map(({ role }) => role), [
    "identity", "corporate-auth", "education-auth", "factory-auth",
    "corporate-data", "corporate-memory", "corporate-blobs", "corporate-sessions", "corporate-grok-home",
    "corporate-communications", "corporate-approvals", "corporate-meeting", "corporate-gbrain",
    "education-data", "education-memory", "education-blobs", "education-sessions", "education-grok-home",
    "education-assessment", "education-approvals", "education-gbrain",
  ]);
  assert.equal(new Set(rows.map(({ volume }) => volume)).size, 21);
});

test("contract enumerates the exact 22-file recovery inventory", () => {
  assert.equal(protectedRows.length, 22);
  assert.equal(protectedRows[0].role, "candidate-env");
  assert.equal(protectedRows.at(-1).role, "factory-environment");
  assert.equal(new Set(protectedRows.map(({ role }) => role)).size, protectedRows.length);
  assert.ok(protectedRows.every(({ mode }) => mode === "400" || mode === "600" || mode === "644"));
  assert.deepEqual(
    protectedRows.filter(({ ownerPolicy }) => ownerPolicy === "factory-service").map(({ role }) => role),
    ["factory-operator-password", "factory-session-signing-key", "factory-cad-approval-signing-key", "factory-cad-bridge-token"],
  );
  assert.deepEqual(
    protectedRows.filter(({ ownerPolicy }) => ownerPolicy === "root-service").map(({ role, mode }) => ({ role, mode })),
    [{ role: "factory-cad-artifact-hmac-key", mode: "400" }],
  );
});

test("protected-path inventory rejects a wrong-size CAD artifact-integrity key", async (t) => {
  const fixture = await createProtectedFixture();
  t.after(() => rm(fixture.temporary, { recursive: true, force: true }));
  const row = protectedRows.find(({ role }) => role === "factory-cad-artifact-hmac-key");
  assert.ok(row);
  const env = await readFile(fixture.candidateEnv, "utf8");
  const path = env.split("\n").find((line) => line.startsWith(`${row.envKey}=`))?.split("=", 2)[1];
  assert.ok(path);
  await chmod(path, 0o600);
  await writeFile(path, randomBytes(31));
  await chmod(path, 0o400);
  const result = runProtectedPaths(fixture);
  assert.notEqual(result.status, 0);
  assert.match(result.stderr, /exactly 32 bytes/u);
});

test("protected-path inventory rejects a Factory environment bound to another CAD authority", async (t) => {
  const fixture = await createProtectedFixture();
  t.after(() => rm(fixture.temporary, { recursive: true, force: true }));
  const source = await readFile(fixture.factoryEnvironmentPath, "utf8");
  await writeFile(
    fixture.factoryEnvironmentPath,
    source.replace(
      /^FACTORY_CAD_ARTIFACT_HMAC_KEY_HOST_FILE=.*$/mu,
      `FACTORY_CAD_ARTIFACT_HMAC_KEY_HOST_FILE=${fixture.factoryHmacPath}.other`,
    ),
  );
  await chmod(fixture.factoryEnvironmentPath, 0o600);
  const result = runProtectedPaths(fixture);
  assert.notEqual(result.status, 0);
  assert.match(result.stderr, /must bind the exact captured CAD artifact-integrity authority/u);
});

test("protected-path inventory rejects duplicate Factory CAD authority bindings", async (t) => {
  const fixture = await createProtectedFixture();
  t.after(() => rm(fixture.temporary, { recursive: true, force: true }));
  const source = await readFile(fixture.factoryEnvironmentPath, "utf8");
  await writeFile(
    fixture.factoryEnvironmentPath,
    `${source}FACTORY_CAD_ARTIFACT_HMAC_KEY_HOST_FILE=${fixture.factoryHmacPath}\n`,
  );
  await chmod(fixture.factoryEnvironmentPath, 0o600);
  const result = runProtectedPaths(fixture);
  assert.notEqual(result.status, 0);
  assert.match(result.stderr, /must declare FACTORY_CAD_ARTIFACT_HMAC_KEY_HOST_FILE exactly once/u);
});

test("protected-path inventory rejects a multiply linked operator secret", async (t) => {
  const fixture = await createProtectedFixture();
  t.after(() => rm(fixture.temporary, { recursive: true, force: true }));
  const env = await readFile(fixture.candidateEnv, "utf8");
  const path = env.split("\n").find((line) => line.startsWith("SHINRAI_OPERATOR_PASSWORD_FILE="))?.split("=", 2)[1];
  assert.ok(path);
  await link(path, join(fixture.approved, "operator-password-hardlink"));
  const result = runProtectedPaths(fixture);
  assert.notEqual(result.status, 0);
  assert.match(result.stderr, /one hard link/u);
});

test("boundary helper fails closed on any partial 1-of-21 candidate state", async (t) => {
  const temporary = await mkdtemp(join(backupTmpRoot, "shinrai-boundary-partial-"));
  t.after(() => rm(temporary, { recursive: true, force: true }));
  const docker = join(temporary, "docker");
  await writeFile(
    docker,
    `#!/bin/sh\n[ "$1" = volume ] && [ "$2" = ls ] || exit 1\nprintf '%s\\n' '${rows[0].volume}'\n`,
    { mode: 0o755 },
  );
  const result = spawnSync("bash", [backup, "--check-boundary"], {
    encoding: "utf8",
    env: { ...process.env, PATH: `${temporary}:${process.env.PATH}`, SHINRAI_WS_ROOT: root },
  });
  assert.notEqual(result.status, 0);
  assert.match(result.stderr, /found 1 of 21 exact volumes/u);
});

test("boundary helper never mistakes Docker access failure for an absent candidate", async (t) => {
  const temporary = await mkdtemp(join(backupTmpRoot, "shinrai-boundary-error-"));
  t.after(() => rm(temporary, { recursive: true, force: true }));
  await writeFile(join(temporary, "docker"), "#!/bin/sh\nexit 1\n", { mode: 0o755 });
  const result = spawnSync("bash", [backup, "--check-boundary"], {
    encoding: "utf8",
    env: { ...process.env, PATH: `${temporary}:${process.env.PATH}`, SHINRAI_WS_ROOT: root },
  });
  assert.notEqual(result.status, 0);
  assert.match(result.stderr, /cannot enumerate Docker volumes/u);
  assert.doesNotMatch(result.stdout, /^absent$/mu);
});

test("protected-path inventory accepts exact custom paths without sourcing or printing secret values", async (t) => {
  const fixture = await createProtectedFixture();
  t.after(async () => {
    await rm(fixture.temporary, { recursive: true, force: true });
    await rm(fixture.poisonPath, { force: true });
  });
  const result = runProtectedPaths(fixture);
  assert.equal(result.status, 0, `${result.stdout}\n${result.stderr}`);
  assert.deepEqual(result.stdout.trim().split("\n"), fixture.expected);
  assert.doesNotMatch(result.stdout + result.stderr, /super-secret/u);
  await assert.rejects(access(fixture.poisonPath));
});

test("protected-path inventory rejects a custom credential outside approved roots", async (t) => {
  const fixture = await createProtectedFixture();
  t.after(() => rm(fixture.temporary, { recursive: true, force: true }));
  const outside = join(fixture.temporary, "outside-secret");
  await writeFile(outside, "secret\n");
  await chmod(outside, 0o600);
  const env = await readFile(fixture.candidateEnv, "utf8");
  await writeFile(
    fixture.candidateEnv,
    env.replace(/^SHINRAI_OPERATOR_PASSWORD_FILE=.*$/mu, `SHINRAI_OPERATOR_PASSWORD_FILE=${outside}`),
  );
  await chmod(fixture.candidateEnv, 0o600);
  const result = runProtectedPaths(fixture);
  assert.notEqual(result.status, 0);
  assert.match(result.stderr, /resolves outside approved recovery roots/u);
});

test("literal backup contract exactly matches every Compose named-volume declaration in both directions", async () => {
  const sources = new Map([
    ["shinrai-design-candidate", await readFile(join(root, "deploy", "shinrai-design", "docker-compose.candidate.yml"), "utf8")],
    ["shinrai-corporate", await readFile(join(root, "projects", "Shinrai-Corporate", "deploy", "docker-compose.yml"), "utf8")],
    ["shinrai-education", await readFile(join(root, "projects", "Shinrai-Education", "deploy", "docker-compose.yml"), "utf8")],
  ]);
  for (const [project, source] of sources) {
    const lines = source.split("\n");
    const start = lines.findIndex((line) => line === "volumes:");
    assert.ok(start >= 0, `${project} has a top-level volumes section`);
    const declared = [];
    for (const line of lines.slice(start + 1)) {
      if (line !== "" && !/^\s/u.test(line)) break;
      const match = line.match(/^  ([A-Za-z0-9_-]+):[ \t]*$/u);
      if (match) declared.push(match[1]);
    }
    declared.sort();
    const contracted = rows.filter((row) => row.project === project).map(({ volume }) => {
      assert.ok(volume.startsWith(`${project}_`), volume);
      return volume.slice(project.length + 1);
    }).sort();
    assert.deepEqual(declared, contracted, project);
  }
});

test("backup freezes every writer, verifies SQLite, stages atomically, and never mutates volumes", async () => {
  const source = `${await readFile(backup, "utf8")}\n${await readFile(restore, "utf8")}\n${await readFile(contract, "utf8")}`;
  assert.match(source, /docker pause/u);
  assert.match(source, /docker unpause/u);
  assert.match(source, /PRAGMA integrity_check/u);
  assert.match(source, /sqlite3 -readonly/u);
  assert.match(source, /archive_sha256/u);
  assert.match(source, /mv -T "\$work_dir" "\$final_dir"/u);
  assert.match(source, /chown -R root:root "\$work_dir"/u);
  assert.match(source, /find "\$work_dir" -type d -exec chmod 0700/u);
  assert.match(source, /find "\$work_dir" -type f -exec chmod 0400/u);
  assert.doesNotMatch(source, /STAGE_READER_GROUP|BACKUP_READER_GROUP|chmod 0440|chmod 0550/u);
  assert.match(source, /Close the historical group-readable custody shape/u);
  assert.match(source, /SHINRAI_DESIGN_BACKUP_SCHEMA_VERSION=5/u);
  assert.match(source, /-type s -o -type l/u);
  assert.match(source, /-type f -links \+1/u);
  assert.match(source, /--preserve=mode,ownership,timestamps/u);
  assert.match(source, /tar --acls --xattrs --numeric-owner -C "\$payload" -czf/u);
  assert.match(source, /--same-owner --same-permissions --numeric-owner --acls --xattrs/u);
  assert.match(source, /root-service owner policy is allowed only for the Factory CAD artifact-integrity key/u);
  assert.match(source, /findmnt -n -o FSTYPE -T "\$real"/u);
  assert.match(source, /must remain on WSL ext4/u);
  assert.match(source, /factory-service owner policy is allowed only for the four Factory auth secrets/u);
  assert.match(source, /FACTORY_AUTH_SECRETS_DIR must be Factory-service owned mode 0700/u);
  assert.match(source, /Factory CAD artifact-integrity key recovery inventory is invalid/u);
  assert.match(source, /custody mismatch for protected file \$role/u);
  assert.match(source, /--same-owner --same-permissions --numeric-owner/u);
  assert.match(source, /sudo -n env[\s\S]*SHINRAI_DESIGN_BACKUP_ROOT="\$STAGE_ROOT"/u);
  assert.doesNotMatch(source, /docker\s+(?:volume\s+rm|system\s+prune)|docker\s+compose[^\n]*(?:down\s+-v|rm)|\/var\/lib\/docker\/volumes[^\n]*(?:rm|delete)/iu);
  assert.doesNotMatch(source, /restic\s+(?:restore|forget|prune)/iu);
  assert.match(source, /archive member escapes scratch/u);
});

test("campus backup fail-closes before restic and covers protected candidate paths", async () => {
  const source = await readFile(bootstrap, "utf8");
  const snapshot = source.indexOf("DESIGN_SNAP=/home/dev/projects/shinrai-ws/ops/ws-shinrai-design-candidate-backup.sh");
  const restic = source.indexOf("for REPO in /mnt/e/shristyverse/backup-repo /mnt/f/restic-snapshots-v2");
  assert.ok(snapshot > 0 && restic > snapshot);
  const generationRoot = source.indexOf("PATHS+=(/var/lib/shinrai-backups)", snapshot);
  assert.ok(generationRoot > snapshot && generationRoot < restic, "verified generation root must be added after snapshot and before restic");
  assert.match(source, /\[ -x "\$DESIGN_SNAP" \] \|\| \{ echo "\[campus-backup\] ERROR:/u);
  assert.doesNotMatch(source.slice(snapshot, restic), /WARN|\|\|\s*(?:true|echo)/u);
  for (const path of ["/home/dev/.shinrai/db-snapshots", "/var/lib/shinrai-backups", "/home/dev/.shinrai/model-attestation"])
    assert.match(source, new RegExp(path.replaceAll("/", "\\/"), "u"), path);
  assert.match(source, /--print-protected-paths/u);
  assert.match(source, /\[ ! -L "\$PROTECTED" \]/u);
  assert.match(source, /candidate_restore_gate/u);
  assert.match(source, /factory_restore_gate/u);
  assert.match(source, /ws-factory-open-design-restore-drill\.sh/u);
  assert.match(source, /ExecStartPre=\/usr\/local\/bin\/factory-open-design-backup\.sh/u);
  assert.doesNotMatch(source, /ExecStartPre=-\/usr\/local\/bin\/factory-open-design-backup\.sh/u);
  assert.match(source, /install -o root -g root -m 0755 "\$FACTORY_BACKUP_SOURCE" \/usr\/local\/bin\/factory-open-design-backup\.sh/u);
  assert.match(source, /install -o root -g root -m 0755 "\$FACTORY_RESTORE_SOURCE" \/usr\/local\/bin\/factory-open-design-restore-drill\.sh/u);
  assert.match(source, /--check-boundary/u);
});

test("all-absent no-op never creates or chmods the shared lock parent", async (t) => {
  const temporary = await mkdtemp(join(backupTmpRoot, "shinrai-backup-noop-"));
  t.after(() => rm(temporary, { recursive: true, force: true }));
  const bin = join(temporary, "bin");
  const lockParent = join(temporary, "shared-lock");
  await mkdir(bin);
  await mkdir(lockParent, { mode: 0o755 });
  await writeFile(join(bin, "docker"), "#!/bin/sh\n[ \"$1\" = volume ] && [ \"$2\" = ls ]\n", { mode: 0o755 });
  const stage = join(temporary, "stage");
  const result = spawnSync("bash", [backup], {
    encoding: "utf8",
    env: {
      ...process.env,
      PATH: `${bin}:${process.env.PATH}`,
      SHINRAI_WS_ROOT: root,
      SHINRAI_BACKUP_TEST_MODE: "1",
      SHINRAI_DESIGN_BACKUP_ROOT: stage,
      SHINRAI_DOCKER_VOLUME_ROOT: join(temporary, "volumes"),
      SHINRAI_DESIGN_BACKUP_LOCK: join(lockParent, "shinrai", "candidate.lock"),
    },
  });
  assert.equal(result.status, 0, `${result.stdout}\n${result.stderr}`);
  assert.equal((await lstat(lockParent)).mode & 0o777, 0o755);
  await assert.rejects(access(stage));
  await assert.rejects(access(join(lockParent, "shinrai")));
});

test("backup rejects a symlinked stage before reading candidate secrets or volumes", async (t) => {
  const temporary = await mkdtemp(join(backupTmpRoot, "shinrai-backup-link-"));
  t.after(() => rm(temporary, { recursive: true, force: true }));
  const bin = join(temporary, "bin");
  const target = join(temporary, "target");
  const stage = join(temporary, "stage-link");
  await mkdir(bin);
  await mkdir(target);
  await symlink(target, stage);
  await writeFile(
    join(bin, "docker"),
    `#!/bin/sh\n[ "$1" = volume ] && [ "$2" = ls ] || exit 1\nprintf '%s\\n' ${rows.map(({ volume }) => `'${volume}'`).join(" ")}\n`,
    { mode: 0o755 },
  );
  await writeFile(join(bin, "flock"), "#!/bin/sh\nexit 0\n", { mode: 0o755 });
  const result = spawnSync("bash", [backup], {
    encoding: "utf8",
    env: {
      ...process.env,
      PATH: `${bin}:${process.env.PATH}`,
      SHINRAI_WS_ROOT: root,
      SHINRAI_BACKUP_TEST_MODE: "1",
      SHINRAI_DESIGN_BACKUP_ROOT: stage,
      SHINRAI_DOCKER_VOLUME_ROOT: join(temporary, "volumes"),
      SHINRAI_DESIGN_BACKUP_LOCK: join(temporary, "lock", "candidate.lock"),
    },
  });
  assert.notEqual(result.status, 0);
  assert.match(result.stderr, /non-symlink directory/u);
});

test("restore drill succeeds only in a fresh scratch directory", async (t) => {
  const fixture = await createGeneration();
  t.after(() => rm(fixture.temporary, { recursive: true, force: true }));
  const result = runRestore(fixture.stage);
  assert.equal(result.status, 0, `${result.stdout}\n${result.stderr}`);
  assert.match(result.stdout, /PASS: generation/u);
  assert.doesNotMatch(result.stdout + result.stderr, /secret-db-payload-do-not-print/u, "database contents must never be printed");
  assert.equal((await lstat(fixture.stage)).mode & 0o777, 0o700);
  assert.equal((await lstat(fixture.generation)).mode & 0o777, 0o700);
  assert.equal((await lstat(fixture.archive)).mode & 0o777, 0o400);
  assert.equal((await lstat(join(fixture.generation, "manifest.txt"))).mode & 0o777, 0o400);
  assert.equal((await lstat(join(fixture.stage, "LATEST"))).mode & 0o777, 0o400);
});

test("restore drill fails closed on archive digest tampering", async (t) => {
  const fixture = await createGeneration();
  t.after(() => rm(fixture.temporary, { recursive: true, force: true }));
  await chmod(fixture.archive, 0o600);
  await writeFile(fixture.archive, "tampered");
  await chmod(fixture.archive, 0o400);
  const result = runRestore(fixture.stage);
  assert.notEqual(result.status, 0);
  assert.match(result.stderr, /archive digest mismatch/u);
});

test("restore drill fails closed on a missing protected volume", async (t) => {
  const fixture = await createGeneration({ omitRole: "education-gbrain" });
  t.after(() => rm(fixture.temporary, { recursive: true, force: true }));
  const result = runRestore(fixture.stage);
  assert.notEqual(result.status, 0);
  assert.match(result.stderr, /volume directory count mismatch|education-gbrain is missing/u);
});

test("restore drill fails closed on a missing protected credential", async (t) => {
  const fixture = await createGeneration({ omitProtectedRole: "factory-environment" });
  t.after(() => rm(fixture.temporary, { recursive: true, force: true }));
  const result = runRestore(fixture.stage);
  assert.notEqual(result.status, 0);
  assert.match(result.stderr, /protected-file directory count mismatch|factory-environment is missing/u);
});

test("restore drill rejects a self-consistent wrong-size CAD integrity-key archive", async (t) => {
  const fixture = await createGeneration({ invalidIntegrityKeySize: true });
  t.after(() => rm(fixture.temporary, { recursive: true, force: true }));
  const result = runRestore(fixture.stage);
  assert.notEqual(result.status, 0);
  assert.match(result.stderr, /artifact-integrity key recovery inventory is invalid/u);
});

test("restore drill rejects a self-consistent Factory environment bound to another CAD authority", async (t) => {
  const fixture = await createGeneration({ invalidFactoryHmacBinding: true });
  t.after(() => rm(fixture.temporary, { recursive: true, force: true }));
  const result = runRestore(fixture.stage);
  assert.notEqual(result.status, 0);
  assert.match(result.stderr, /does not bind protected role factory-cad-artifact-hmac-key/u);
});

test("restore drill rejects duplicate CAD authority bindings in a self-consistent Factory environment", async (t) => {
  const fixture = await createGeneration({ duplicateFactoryHmacBinding: true });
  t.after(() => rm(fixture.temporary, { recursive: true, force: true }));
  const result = runRestore(fixture.stage);
  assert.notEqual(result.status, 0);
  assert.match(result.stderr, /must declare FACTORY_CAD_ARTIFACT_HMAC_KEY_HOST_FILE exactly once/u);
});

test("restore drill rejects a self-consistent candidate environment with any unbound protected path", async (t) => {
  const fixture = await createGeneration({ invalidCandidateOperatorBinding: true });
  t.after(() => rm(fixture.temporary, { recursive: true, force: true }));
  const result = runRestore(fixture.stage);
  assert.notEqual(result.status, 0);
  assert.match(result.stderr, /does not bind protected role operator-password/u);
});

test("restore drill fails closed on corrupt SQLite", async (t) => {
  const fixture = await createGeneration({ corruptSqlite: true });
  t.after(() => rm(fixture.temporary, { recursive: true, force: true }));
  const result = runRestore(fixture.stage);
  assert.notEqual(result.status, 0);
  assert.match(result.stderr, /SQLite/u);
});

test("restore drill rejects link members before scratch extraction", async (t) => {
  const fixture = await createGeneration({ unsafeLink: true });
  t.after(() => rm(fixture.temporary, { recursive: true, force: true }));
  const result = runRestore(fixture.stage);
  assert.notEqual(result.status, 0);
  assert.match(result.stderr, /link or special-file member/u);
});

test("restore drill rejects symlinked generation control files", async (t) => {
  const fixture = await createGeneration();
  t.after(() => rm(fixture.temporary, { recursive: true, force: true }));
  const manifest = join(fixture.generation, "manifest.txt");
  const realManifest = join(fixture.generation, "manifest.real");
  await rename(manifest, realManifest);
  await symlink("manifest.real", manifest);
  const result = runRestore(fixture.stage);
  assert.notEqual(result.status, 0);
  assert.match(result.stderr, /missing or unsafe/u);
});

test("restore drill rejects a scratch parent outside tmp", async (t) => {
  const fixture = await createGeneration();
  t.after(() => rm(fixture.temporary, { recursive: true, force: true }));
  const result = spawnSync("bash", [restore], {
    encoding: "utf8",
    env: {
      ...process.env,
      SHINRAI_WS_ROOT: root,
      SHINRAI_BACKUP_TEST_MODE: "1",
      SHINRAI_DESIGN_BACKUP_ROOT: fixture.stage,
      SHINRAI_DESIGN_RESTORE_SCRATCH_ROOT: root,
    },
  });
  assert.notEqual(result.status, 0);
  assert.match(result.stderr, /scratch parent must resolve under \/tmp/u);
});
