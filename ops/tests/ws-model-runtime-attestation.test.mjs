import test from "node:test";
import assert from "node:assert/strict";
import { access, mkdir, mkdtemp, rm, writeFile } from "node:fs/promises";
import { spawnSync } from "node:child_process";
import { tmpdir } from "node:os";
import { join, resolve } from "node:path";

const root = resolve(import.meta.dirname, "../..");
const script = join(root, "ops/ws-model-runtime-attestation.sh");

test("failed re-attestation keeps the prior lease during verification, then fails closed", async (t) => {
  const directory = await mkdtemp(join(tmpdir(), "shinrai-runtime-publish-"));
  t.after(async () => rm(directory, { recursive: true, force: true }));
  const fakeRepo = join(directory, "repo");
  const fakeOps = join(fakeRepo, "ops");
  const fakeBin = join(directory, "bin");
  const attestationRoot = join(directory, "attestation");
  const attestation = join(attestationRoot, "runtime-attestation.json");
  const runtimeEnv = join(attestationRoot, "runtime.env");
  await mkdir(fakeOps, { recursive: true });
  await mkdir(fakeBin);
  await mkdir(attestationRoot);
  await writeFile(join(fakeOps, "model-runtime-attestation.mjs"), "// fake generator\n");
  await writeFile(join(fakeOps, "ws-model-registry-verify.sh"), [
    "#!/bin/sh",
    "test -f \"$SHINRAI_MODEL_RUNTIME_ATTESTATION_FILE\" || exit 42",
    "test -f \"$SHINRAI_MODEL_RUNTIME_ENV_FILE\" || exit 43",
    "exit 9",
    ""
  ].join("\n"), { mode: 0o755 });
  await writeFile(join(fakeBin, "node"), "#!/bin/sh\nexit 0\n", { mode: 0o755 });
  await writeFile(join(fakeBin, "docker"), "#!/bin/sh\nexit 0\n", { mode: 0o755 });
  await writeFile(join(fakeBin, "flock"), "#!/bin/sh\nexit 0\n", { mode: 0o755 });
  await writeFile(attestation, "stale-attestation\n", { mode: 0o444 });
  await writeFile(runtimeEnv, "STALE=1\n", { mode: 0o600 });

  const result = spawnSync("bash", [script], {
    cwd: root,
    encoding: "utf8",
    env: {
      ...process.env,
      PATH: `${fakeBin}:/usr/bin:/bin`,
      SHINRAI_WS_ROOT: fakeRepo,
      SHINRAI_MODEL_ATTESTATION_ROOT: attestationRoot,
      SHINRAI_MODEL_RUNTIME_ATTESTATION_FILE: attestation,
      SHINRAI_MODEL_RUNTIME_ENV_FILE: runtimeEnv
    }
  });
  assert.equal(result.status, 9, result.stderr || result.stdout);
  await assert.rejects(access(attestation), (error) => error?.code === "ENOENT");
  await assert.rejects(access(runtimeEnv), (error) => error?.code === "ENOENT");
});
