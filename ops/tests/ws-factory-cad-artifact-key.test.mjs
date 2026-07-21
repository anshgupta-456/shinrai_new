import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { randomBytes } from "node:crypto";
import { existsSync } from "node:fs";
import { chmod, lstat, mkdir, mkdtemp, readFile, rm, writeFile } from "node:fs/promises";
import { join } from "node:path";
import test from "node:test";

const script = new URL("../ws-factory-cad-artifact-key.sh", import.meta.url).pathname;
const testRoot = existsSync("/private/tmp") ? "/private/tmp" : "/tmp";

function run(root, command) {
  return spawnSync("bash", [script, command], {
    encoding: "utf8",
    env: {
      ...process.env,
      SHINRAI_FACTORY_CAD_ARTIFACT_KEY_TEST_MODE: "1",
      SHINRAI_FACTORY_CAD_ARTIFACT_KEY_TEST_ROOT: root,
    },
  });
}

test("first-run provisioning creates one exact binary key and never rotates it", async (t) => {
  const root = await mkdtemp(join(testRoot, "shinrai-cad-integrity-"));
  t.after(() => rm(root, { recursive: true, force: true }));
  const key = join(root, "shinrai", "secrets", "factory", "cad-artifact-hmac-key");

  const first = run(root, "provision");
  assert.equal(first.status, 0, first.stderr);
  const before = await readFile(key);
  assert.equal(before.byteLength, 32);
  assert.equal((await lstat(key)).mode & 0o777, 0o400);

  const second = run(root, "provision");
  assert.equal(second.status, 0, second.stderr);
  assert.deepEqual(await readFile(key), before);
  assert.match(second.stdout, /left unchanged/u);
  assert.doesNotMatch(`${first.stdout}${first.stderr}${second.stdout}${second.stderr}`, /content|digest|sha256/iu);
});

test("provisioning refuses an existing wrong-size key instead of replacing it", async (t) => {
  const root = await mkdtemp(join(testRoot, "shinrai-cad-integrity-bad-"));
  t.after(() => rm(root, { recursive: true, force: true }));
  const directory = join(root, "shinrai", "secrets", "factory");
  const key = join(directory, "cad-artifact-hmac-key");
  await mkdir(directory, { recursive: true, mode: 0o700 });
  for (const component of [join(root, "shinrai"), join(root, "shinrai", "secrets"), directory]) {
    await chmod(component, 0o700);
  }
  const original = randomBytes(31);
  await writeFile(key, original, { mode: 0o400 });

  const result = run(root, "provision");
  assert.notEqual(result.status, 0);
  assert.match(result.stderr, /exactly 32 bytes/u);
  assert.deepEqual(await readFile(key), original);
});

test("source contract fixes production custody to the canonical root-only path", async () => {
  const source = await readFile(script, "utf8");
  assert.match(source, /CANONICAL_KEY_PATH="\/var\/lib\/shinrai\/secrets\/factory\/cad-artifact-hmac-key"/u);
  assert.match(source, /for directory in "\$custody_root" "\$custody_root\/secrets" "\$custody_root\/secrets\/factory"/u);
  assert.match(source, /O_EXCL/u);
  assert.match(source, /findmnt -n -o FSTYPE -T "\$key_path"/u);
  assert.match(source, /must remain on WSL ext4/u);
  assert.doesNotMatch(source, /\brotate\b|--force|overwrite/iu);
});

test("verification rejects an unsafe mode on every managed custody ancestor", async (t) => {
  const root = await mkdtemp(join(testRoot, "shinrai-cad-integrity-ancestor-"));
  t.after(() => rm(root, { recursive: true, force: true }));
  const provisioned = run(root, "provision");
  assert.equal(provisioned.status, 0, provisioned.stderr);
  await chmod(join(root, "shinrai", "secrets"), 0o755);

  const result = run(root, "verify");
  assert.notEqual(result.status, 0);
  assert.match(result.stderr, /custody directory.*0700/u);
});
