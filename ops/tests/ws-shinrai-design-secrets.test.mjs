import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { createPrivateKey, createPublicKey } from "node:crypto";
import { chmod, mkdtemp, readFile, stat, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import { dirname, join, resolve } from "node:path";
import test from "node:test";

const root = resolve(import.meta.dirname, "../..");
const script = join(root, "ops/ws-shinrai-design-secrets.sh");

test("secret bootstrap creates stable isolated credentials and directional Ed25519 pairs", async (t) => {
  const temporary = await mkdtemp(join(tmpdir(), "shinrai-design-secrets-"));
  const secretRoot = join(temporary, "secrets");
  const identityRoot = join(temporary, "identity");
  const envFile = join(temporary, "candidate.env");
  const values = {
    SHINRAI_OPERATOR_PASSWORD_FILE: join(secretRoot, "operator-password"),
    SHINRAI_IDENTITY_SIGNING_PRIVATE_KEY_FILE: join(identityRoot, "private.pem"),
    SHINRAI_GATEWAY_ASSERTION_PUBLIC_KEY_FILE: join(identityRoot, "public.pem"),
    SHINRAI_CORPORATE_MODEL_PROXY_TOKEN_FILE: join(secretRoot, "corporate/model-token"),
    SHINRAI_EDUCATION_MODEL_PROXY_TOKEN_FILE: join(secretRoot, "education/model-token"),
    SHINRAI_CORPORATE_GENIUS_UPSTREAM_TOKEN_FILE: join(secretRoot, "corporate/upstream-token"),
    SHINRAI_EDUCATION_GENIUS_UPSTREAM_TOKEN_FILE: join(secretRoot, "education/upstream-token"),
    SHINRAI_CONNECTOR_CREDENTIAL_KEY_FILE: join(secretRoot, "corporate/connector-key"),
    SHINRAI_CORPORATE_APPROVAL_KEY_FILE: join(secretRoot, "corporate/approval-key"),
    SHINRAI_MEETING_DRAFT_SIGNING_PRIVATE_KEY_FILE: join(secretRoot, "corporate/meeting-private.pem"),
    SHINRAI_MEETING_DRAFT_SIGNING_PUBLIC_KEY_FILE: join(secretRoot, "corporate/meeting-public.pem"),
    SHINRAI_APPROVAL_EXECUTION_PRIVATE_KEY_FILE: join(secretRoot, "corporate/execution-private.pem"),
    SHINRAI_APPROVAL_EXECUTION_PUBLIC_KEY_FILE: join(secretRoot, "corporate/execution-public.pem"),
    SHINRAI_EDUCATION_APPROVAL_KEY_FILE: join(secretRoot, "education/approval-key.base64"),
    SHINRAI_EDUCATION_APPROVAL_EXECUTION_TOKEN_FILE: join(secretRoot, "education/execution-token"),
  };
  await writeFile(envFile, `${Object.entries(values).map(([key, value]) => `${key}=${value}`).join("\n")}\n`, { mode: 0o600 });
  await chmod(envFile, 0o600);
  const path = `${dirname(process.execPath)}:${process.env.PATH}`;
  const env = {
    ...process.env,
    PATH: path,
    SHINRAI_NODE_BIN: process.execPath,
    SHINRAI_WS_ROOT: root,
    SHINRAI_DESIGN_CANDIDATE_ENV: envFile,
    SHINRAI_DESIGN_SECRET_ROOT: secretRoot,
  };
  const run = () => execFileSync("bash", [script], { cwd: root, env, encoding: "utf8" });
  run();
  const before = Object.fromEntries(await Promise.all(Object.entries(values).map(async ([key, pathValue]) => [key, await readFile(pathValue)])));
  run();
  const after = Object.fromEntries(await Promise.all(Object.entries(values).map(async ([key, pathValue]) => [key, await readFile(pathValue)])));
  assert.deepEqual(after, before, "rerunning bootstrap must never rotate credentials");
  assert.notDeepEqual(before.SHINRAI_CORPORATE_MODEL_PROXY_TOKEN_FILE, before.SHINRAI_EDUCATION_MODEL_PROXY_TOKEN_FILE);
  assert.equal(before.SHINRAI_CONNECTOR_CREDENTIAL_KEY_FILE.length, 32);
  assert.equal(before.SHINRAI_CORPORATE_APPROVAL_KEY_FILE.length, 32);
  assert.equal(Buffer.from(before.SHINRAI_EDUCATION_APPROVAL_KEY_FILE.toString().trim(), "base64").length, 32);
  for (const [key, pathValue] of Object.entries(values)) {
    const mode = (await stat(pathValue)).mode & 0o777;
    assert.equal(mode, key.endsWith("PUBLIC_KEY_FILE") ? 0o644 : 0o600, key);
  }
  const meetingDerived = createPublicKey(createPrivateKey(before.SHINRAI_MEETING_DRAFT_SIGNING_PRIVATE_KEY_FILE)).export({ format: "der", type: "spki" });
  const meetingActual = createPublicKey(before.SHINRAI_MEETING_DRAFT_SIGNING_PUBLIC_KEY_FILE).export({ format: "der", type: "spki" });
  assert.deepEqual(meetingDerived, meetingActual);
  t.after(async () => {
    const { rm } = await import("node:fs/promises");
    await rm(temporary, { recursive: true, force: true });
  });
});
