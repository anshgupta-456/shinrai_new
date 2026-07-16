import assert from "node:assert/strict";
import { mkdtemp, readFile, rm, stat } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join, resolve } from "node:path";
import { spawnSync } from "node:child_process";
import test from "node:test";

const root = resolve(import.meta.dirname, "../..");
const script = join(root, "ops/ws-shinrai-identity-keys.sh");

test("identity bootstrap creates one stable Ed25519 signer/public-verifier pair", async () => {
  const directory = await mkdtemp(join(tmpdir(), "shinrai-identity-keys-"));
  const privateKey = join(directory, "private.pem");
  const publicKey = join(directory, "public.pem");
  const env = {
    ...process.env,
    SHINRAI_NODE_BIN: process.execPath,
    SHINRAI_IDENTITY_SIGNING_PRIVATE_KEY_FILE: privateKey,
    SHINRAI_GATEWAY_ASSERTION_PUBLIC_KEY_FILE: publicKey,
  };
  try {
    const first = spawnSync("bash", [script], { cwd: root, env, encoding: "utf8" });
    assert.equal(first.status, 0, first.stderr);
    const before = await Promise.all([readFile(privateKey), readFile(publicKey)]);
    assert.match(before[0].toString(), /BEGIN PRIVATE KEY/);
    assert.match(before[1].toString(), /BEGIN PUBLIC KEY/);
    assert.equal((await stat(privateKey)).mode & 0o777, 0o600);
    assert.equal((await stat(publicKey)).mode & 0o777, 0o644);

    const second = spawnSync("bash", [script], { cwd: root, env, encoding: "utf8" });
    assert.equal(second.status, 0, second.stderr);
    const after = await Promise.all([readFile(privateKey), readFile(publicKey)]);
    assert.deepEqual(after, before, "rerunning bootstrap must not rotate the identity keypair");
  } finally {
    await rm(directory, { recursive: true, force: true });
  }
});
