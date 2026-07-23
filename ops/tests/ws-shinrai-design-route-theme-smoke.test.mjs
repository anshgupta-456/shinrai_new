import test from "node:test";
import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { spawnSync } from "node:child_process";

const root = new URL("../../", import.meta.url);
const read = (path) => readFile(new URL(path, root), "utf8");

const [script, corporate, education, factory] = await Promise.all([
  read("ops/ws-shinrai-design-route-theme-smoke.sh"),
  read("projects/Shinrai-Corporate/edition.json"),
  read("projects/Shinrai-Education/edition.json"),
  read("projects/Shinrai-Factory-Edition/edition.json")
]);

test("route-theme smoke is syntactically valid", () => {
  const result = spawnSync("bash", ["-n", new URL("../ws-shinrai-design-route-theme-smoke.sh", import.meta.url).pathname], {
    encoding: "utf8"
  });
  assert.equal(result.status, 0, result.stderr);
});

test("route-theme smoke walks every manifest navigation through slugged routes", () => {
  for (const manifest of [corporate, education, factory]) {
    const parsed = JSON.parse(manifest);
    const repoName = parsed.edition_id === "factory" ? "Factory-Edition" : parsed.display_name.replace(/^SHINRAI /u, "");
    assert.ok(script.includes(`projects/Shinrai-${repoName}/edition.json`), parsed.edition_id);
    for (const label of parsed.navigation) {
      const slug = label.toLowerCase().replace(/[^a-z0-9]+/gu, "-").replace(/^-+|-+$/gu, "");
      assert.ok(slug.length > 0, `${parsed.edition_id} ${label}`);
    }
  }
  assert.match(script, /manifest_routes\(\) \{/u);
  assert.match(script, /jq -r --arg base "\/\$product"/u);
  assert.match(script, /for product in corporate education; do/u);
  assert.match(script, /manifest_routes factory/u);
});

test("route-theme smoke enforces Shinrai shell, work-loop, and legacy-branding rules", () => {
  for (const required of [
    "Built by Shinrai",
    "Shinrai Design",
    "Shinrai Build",
    "sd-build-trace|shinrai-native-work-trace",
    "Research",
    "Deep Think",
    "Plan",
    "Act",
    "Verify",
    "Fix"
  ]) {
    assert.match(script, new RegExp(required.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"), "u"));
  }
  assert.match(script, /grep -qi 'Open Design'/u);
  assert.match(script, /aria-label="Shinrai, Factory"/u);
  assert.ok(script.includes("<strong>Shinrai</strong>Factory"));
  assert.ok(script.includes("From drawing to <span>3D CAD.</span>"));
  assert.match(script, /exposes the retired Shinrai Design name/u);
  assert.match(script, /exposes the retired Shinrai Design login name/u);
  assert.match(script, /Factory public route \$route is missing Factory product identity/u);
});

test("route-theme smoke proves Education communication modules are removed, not hidden", () => {
  for (const disabled of [
    "/education/mail",
    "/education/calendar",
    "/education/meeting",
    "/api/education/mail/accounts",
    "/api/education/mail/threads",
    "/api/education/calendar-accounts",
    "/api/education/calendars",
    "/api/education/events",
    "/api/education/meetings",
    "/api/education/meeting-devices/code"
  ]) {
    assert.match(script, new RegExp(disabled.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"), "u"));
  }
  assert.match(script, /assert_http "\$status" "404" "Education disabled surface \$disabled"/u);
});

test("route-theme smoke keeps credential custody bounded", () => {
  assert.doesNotMatch(script, /set -x/u);
  assert.doesNotMatch(script, /printf .*password/iu);
  assert.match(script, /\[\[ -f "\$\{SHINRAI_OPERATOR_PASSWORD_FILE:-\}" && ! -L "\$SHINRAI_OPERATOR_PASSWORD_FILE" \]\]/u);
  assert.match(script, /password=""[\s\S]*rm -f -- "\$headers" "\$body"/u);
});
