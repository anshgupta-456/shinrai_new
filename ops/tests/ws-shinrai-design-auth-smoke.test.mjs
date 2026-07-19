import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { readFile } from "node:fs/promises";
import test from "node:test";

const source = await readFile(new URL("../ws-shinrai-design-auth-smoke.sh", import.meta.url), "utf8");

test("auth smoke retries only transient Shinrai Build readiness failures", () => {
  assert.match(source, /run_agent_turn_with_readiness_retry\(\)/u);
  assert.match(source, /seq 1 24/u);
  assert.match(source, /case "\$agent_turn_status" in[\s\S]*424\|502\|503\|curl:\*/u);
  assert.match(source, /sleep 5/u);
  assert.match(source, /die "\$product Shinrai Build turn returned HTTP \$agent_turn_status"/u);
  assert.match(source, /jq -e '[\s\S]*\.schema == "shinrai\.agent-response\.v1"/u);
});

test("auth smoke remains shell-parseable", () => {
  const result = spawnSync("bash", ["-n", new URL("../ws-shinrai-design-auth-smoke.sh", import.meta.url).pathname], {
    encoding: "utf8"
  });
  assert.equal(result.status, 0, result.stderr);
});
