#!/usr/bin/env node
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const entrypointPath = process.argv[2];
assert.ok(entrypointPath, "usage: verify-process-chain.mjs ENTRYPOINT");
const source = readFileSync(entrypointPath, "utf8");
const prepare = 'su-exec 1001:1001 "$0" --prepare-shinrai-grok-home';
const open = 'exec 3<"$artifact_key_file"';
const direct = "exec su-exec 1001:1001 node --max-old-space-size=768 --import /app/apps/daemon/dist/factory-cad-integrity-bootstrap.js apps/daemon/dist/cli.js --no-open";
const prepareIndex = source.indexOf(prepare);
const openIndex = source.indexOf(open);
const directIndex = source.indexOf(direct);
assert.ok(prepareIndex >= 0 && openIndex > prepareIndex && directIndex > openIndex,
  "preparation, FD3 open, and direct preload exec must remain strictly ordered");
assert.equal(source.indexOf(open, openIndex + 1), -1, "FD3 must be opened exactly once");
assert.equal(source.indexOf(direct, directIndex + 1), -1, "preload chain must be execed exactly once");
const nodeOptionsGuard = source.indexOf('if [ "${NODE_OPTIONS+x}" = x ]');
const nodeOptionsUnset = source.indexOf("unset NODE_OPTIONS");
assert.ok(nodeOptionsGuard >= 0 && nodeOptionsUnset > nodeOptionsGuard && nodeOptionsUnset < openIndex,
  "NODE_OPTIONS must be rejected and unset before FD3 is opened");

const postOpen = source.slice(openIndex).trim().split("\n").map((line) => line.trim()).filter(Boolean);
assert.deepEqual(postOpen, [
  open,
  "unset artifact_key_file FACTORY_CAD_ARTIFACT_HMAC_KEY_FILE FACTORY_CAD_ARTIFACT_HMAC_KEY",
  "FACTORY_CAD_ARTIFACT_HMAC_KEY_FD=3",
  "export FACTORY_CAD_ARTIFACT_HMAC_KEY_FD",
  direct,
], "no command or child process may exist between opening FD3 and same-PID preload consumption");
assert.doesNotMatch(source.slice(openIndex), /\$0|\$@|\b(?:sh|bash|env|node -e)\b|[|;&`]|\$\(/u,
  "post-open chain must contain only shell builtins followed by direct su-exec Node");
process.stdout.write("Factory FD3 process chain: PASS\n");
