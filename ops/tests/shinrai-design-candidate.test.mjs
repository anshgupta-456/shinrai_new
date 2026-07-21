import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import test from "node:test";

const root = resolve(import.meta.dirname, "../..");
const read = (path) => readFileSync(resolve(root, path), "utf8");
const compose = read("deploy/shinrai-design/docker-compose.candidate.yml");
const edge = read("deploy/shinrai-design/Caddyfile.candidate");
const edgeImage = read("deploy/shinrai-design/Dockerfile.edge");
const deployScript = read("ops/ws-shinrai-design-candidate-deploy.sh");

test("candidate edge is loopback-only, digest-pinned, and preserves the legacy runtime", () => {
  assert.match(compose, /127\.0\.0\.1:\$\{SHINRAI_CANDIDATE_PORT:-3210\}:8080/u);
  assert.match(compose, /SHINRAI_EDGE_IMAGE:\?pin the capability-free Shinrai candidate edge image/u);
  assert.match(edgeImage, /caddy:2-alpine@sha256:[a-f0-9]{64}/u);
  assert.match(edgeImage, /setcap -r \/usr\/bin\/caddy/u);
  assert.doesNotMatch(compose, /cloudflared|legacy|down|remove|prune|volume rm|rm -rf/iu);
  assert.match(compose, /shinrai-identity-candidate:\/var\/lib\/shinrai-identity/u);
  for (const product of ["corporate", "education", "factory"]) {
    assert.match(compose, new RegExp(`shinrai-${product}-auth-candidate:/var/lib/shinrai-product-auth/${product}`, "u"));
    assert.match(compose, new RegExp(`SHINRAI_${product.toUpperCase()}_AUTH_DB: /var/lib/shinrai-product-auth/${product}/identity\\.db`, "u"));
  }
});

test("candidate Factory SSO is a stateless edge attached to existing auth only", () => {
  const bridge = compose.slice(compose.indexOf("  factory-platform-edge-candidate:"), compose.indexOf("\n  edge:"));
  assert.match(bridge, /factory-auth-edge:[\s\S]*aliases: \[factory-platform-edge\]/u);
  assert.match(bridge, /platform-identity-net:/u);
  assert.doesNotMatch(bridge, /factory-open-design-net|factory-ai-net|factory-mail|factory-gbrain|factory-cad-executor/u);
  assert.match(compose, /name: \$\{SHINRAI_FACTORY_AUTH_EDGE_NETWORK:-shinrai-factory-open-design_factory-auth-edge-net\}/u);
});

test("only identity-authority services receive the platform private signer", () => {
  const seed = compose.slice(compose.indexOf("  identity-seed:"), compose.indexOf("\n  portal:"));
  const portal = compose.slice(compose.indexOf("  portal:"), compose.indexOf("\n  identity-device-broker:"));
  const broker = compose.slice(compose.indexOf("  identity-device-broker:"), compose.indexOf("\n  factory-platform-edge-candidate:"));
  const factoryBridge = compose.slice(compose.indexOf("  factory-platform-edge-candidate:"), compose.indexOf("\n  edge:"));
  const edgeService = compose.slice(compose.indexOf("  edge:"), compose.indexOf("\nvolumes:"));
  assert.match(seed, /identity_signing_private_key/u);
  assert.match(portal, /identity_signing_private_key/u);
  assert.match(broker, /identity_signing_private_key/u);
  assert.doesNotMatch(factoryBridge, /identity_signing_private_key|operator_password/u);
  assert.doesNotMatch(edgeService, /identity_signing_private_key|operator_password/u);
  assert.match(seed, /operator_password/u);
  assert.doesNotMatch(portal, /operator_password/u);
  assert.doesNotMatch(broker, /operator_password/u);
});

test("portal exposes only its public identity gateway to the narrow Factory bridge", () => {
  const portal = compose.slice(compose.indexOf("  portal:"), compose.indexOf("\n  identity-device-broker:"));
  const edgeService = compose.slice(compose.indexOf("  edge:"), compose.indexOf("\nvolumes:"));
  assert.match(portal, /platform-identity-net:[\s\S]*aliases: \[shinrai-identity-gateway\]/u);
  assert.match(compose, /name: \$\{SHINRAI_PLATFORM_IDENTITY_NETWORK:-shinrai-platform-identity-net\}/u);
  assert.doesNotMatch(edgeService, /identity_signing_private_key/u);
});

test("Meeting device broker is a separate identity authority on its own network", () => {
  const portal = compose.slice(compose.indexOf("  portal:"), compose.indexOf("\n  identity-device-broker:"));
  const broker = compose.slice(compose.indexOf("  identity-device-broker:"), compose.indexOf("\n  factory-platform-edge-candidate:"));
  assert.match(portal, /SHINRAI_LOGIN_PEER_MODE: account-only/u);
  assert.doesNotMatch(portal, /meeting-identity-net|broker-start/u);
  assert.match(broker, /runtime\/portal\/broker-start\.mjs/u);
  assert.match(broker, /meeting-identity-net:[\s\S]*aliases: \[shinrai-meeting-identity-broker\]/u);
  assert.doesNotMatch(broker, /shinrai-edge|platform-identity-net/u);
  assert.match(compose, /name: \$\{SHINRAI_MEETING_IDENTITY_NETWORK:-shinrai-meeting-identity-net\}/u);
});

test("candidate edge reaches Factory only through the existing public Factory edge", () => {
  const edgeService = compose.slice(compose.indexOf("  edge:"), compose.indexOf("\nvolumes:"));
  assert.match(edgeService, /networks: \[shinrai-edge, factory-edge\]/u);
  assert.match(compose, /name: \$\{SHINRAI_FACTORY_EDGE_NETWORK:-shinrai-factory-edge\}/u);
});

test("canonical routing is explicit and active-product routing never grants authority", () => {
  for (const product of ["corporate", "education"]) {
    const port = 8080;
    assert.match(edge, new RegExp(`@${product}_asserted \\{[\\s\\S]*path /${product} /${product}/\\*[\\s\\S]*__Host-shinrai_${product}=`, "u"));
    assert.match(edge, new RegExp(`handle @${product}_asserted \\{[\\s\\S]*shinrai-${product}-edition:${port}`, "u"));
    assert.match(edge, new RegExp(`@${product} path /${product} /${product}/\\*[\\s\\S]*handle @${product} \\{[\\s\\S]*shinrai-portal:8080`, "u"));
    assert.match(edge, new RegExp(`@${product}_api path /api/${product} /api/${product}/\\*[\\s\\S]*handle @${product}_api \\{[\\s\\S]*shinrai-${product}-edition:${port}`, "u"));
    assert.match(edge, new RegExp(`handle @${product}_active \\{[\\s\\S]*shinrai-${product}-edition:${port}`, "u"));
    assert.match(edge, new RegExp(`__Host-shinrai_active_product=${product}`, "u"));
  }
  assert.match(edge, /@factory path \/factory \/factory\/\*[\s\S]*handle @factory \{[\s\S]*shinrai-factory-edition:7457/u);
  assert.match(edge, /@factory_approvals_api path \/api\/factory\/approvals \/api\/factory\/approvals\/\*[\s\S]*uri replace \/api\/factory \/factory\/api[\s\S]*shinrai-factory-edition:7457/u);
  assert.match(edge, /@factory_api_root path \/api\/factory[\s\S]*rewrite \* \/factory\/api\/factory[\s\S]*shinrai-factory-edition:7457/u);
  assert.match(edge, /@factory_api path \/api\/factory\/\*[\s\S]*uri replace \/api\/factory \/factory\/api\/factory[\s\S]*shinrai-factory-edition:7457/u);
  assert.ok(edge.indexOf("handle @factory_approvals_api") < edge.indexOf("handle @factory_api"), "approval projection must precede the native Factory API wildcard");
  assert.match(edge, /handle @factory_active \{[\s\S]*shinrai-factory-edition:7457/u);
  assert.match(edge, /__Host-shinrai_active_product=factory/u);
  for (const product of ["corporate", "education", "factory"]) assert.doesNotMatch(edge, new RegExp(`/${product}\\*`, "u"));
  assert.doesNotMatch(edge, /X-Shinrai-Product|X-Shinrai-Tenant/iu);
  assert.match(edge, /signed product assertion/u);
});

test("launcher and authentication routes take precedence over an active product", () => {
  const firstActiveMatcher = edge.indexOf("@corporate_active");
  for (const route of ["handle / {", "handle @login", "handle @launcher", "handle @auth"]) {
    const position = edge.indexOf(route);
    assert.ok(position >= 0 && position < firstActiveMatcher, `${route} must precede active-product routing`);
  }
});

test("candidate deploy smoke treats unauthenticated product browser routes as portal redirects", () => {
  assert.ok(deployScript.includes("for route in corporate education; do"));
  assert.ok(deployScript.includes('[[ "$status" == "303" ]]'));
  assert.ok(deployScript.includes("unauthenticated browser route returned unexpected HTTP"));
  assert.ok(deployScript.includes("for route in factory; do"));
  assert.ok(deployScript.includes('"$status" == "200" || "$status" == "302" || "$status" == "401"'));
});
