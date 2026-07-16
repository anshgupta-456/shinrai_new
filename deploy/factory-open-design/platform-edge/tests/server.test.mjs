import assert from "node:assert/strict";
import { generateKeyPairSync, sign } from "node:crypto";
import { once } from "node:events";
import { existsSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";
import test from "node:test";
import { createFactoryPlatformEdge, platformAssertionPublicKey, verifyPlatformAssertion } from "../server.mjs";

function findDesignServer() {
  let cursor = dirname(fileURLToPath(import.meta.url));
  for (;;) {
    const candidate = join(cursor, "projects", "Shinrai-Design", "runtime", "native-workspace", "server.mjs");
    if (existsSync(candidate)) return candidate;
    const parent = dirname(cursor);
    if (parent === cursor) throw new Error("could not locate the pinned Shinrai Design server from the workspace");
    cursor = parent;
  }
}

const { validateApprovalUpstreamList } = await import(pathToFileURL(findDesignServer()).href);

const { privateKey, publicKey } = generateKeyPairSync("ed25519");
const now = 1_800_000_000;
const origin = "https://shinrai.example.test";
const bridgeToken = "b".repeat(64);

function token(payload, key = privateKey) {
  const body = Buffer.from(JSON.stringify(payload)).toString("base64url");
  return `${body}.${sign(null, Buffer.from(body), key).toString("base64url")}`;
}

function claims(overrides = {}) {
  return {
    sub: "operator-1", tenant: "factory-tenant", product: "factory", purpose: "product",
    auth_version: 2, iat: now, exp: now + 300, jti: "factory-product-1", ...overrides,
  };
}

function session(overrides = {}) {
  return token({
    sub: "operator-1", purpose: "platform-session", auth_version: 2,
    memberships: [{ product: "factory", tenant: "factory-tenant" }],
    iat: now, exp: now + 28_800, jti: "platform-session-1", ...overrides,
  });
}

async function listen(server) {
  server.listen(0, "127.0.0.1");
  await once(server, "listening");
  return `http://127.0.0.1:${server.address().port}`;
}

async function close(server) {
  server.close();
  await once(server, "close");
}

function fixture(fetchImpl) {
  return createFactoryPlatformEdge({
    publicKey, bridgeToken, fetchImpl, now: () => now,
    reauthUrl: "http://shinrai-identity-gateway:8080/auth/factory/reconfirm",
    cadBridgeUrl: "http://factory-auth-gateway:7461/cad-approval/platform",
    approvalListUrl: "http://factory-auth-gateway:7461/approvals/platform/list",
    allowedOrigin: origin,
  });
}

test("only a public Ed25519 key and intact short-lived assertion are accepted", () => {
  assert.equal(platformAssertionPublicKey(publicKey).asymmetricKeyType, "ed25519");
  assert.throws(() => platformAssertionPublicKey(privateKey), /public key/);
  const product = token(claims());
  assert.equal(verifyPlatformAssertion(product, publicKey, { purpose: "product", maxTtlSeconds: 300, now }).tenant, "factory-tenant");
  assert.throws(() => verifyPlatformAssertion(token(claims({ exp: now + 301 })), publicKey, { purpose: "product", maxTtlSeconds: 300, now }), /lifetime/);
  assert.throws(() => verifyPlatformAssertion(`${product}x`, publicKey, { purpose: "product", maxTtlSeconds: 300, now }), /signature|malformed/);
  assert.throws(() => createFactoryPlatformEdge({
    publicKey, bridgeToken, allowedOrigin: origin,
    reauthUrl: "http://attacker.internal:8080/auth/factory/reconfirm",
    cadBridgeUrl: "http://factory-auth-gateway:7461/cad-approval/platform",
    approvalListUrl: "http://factory-auth-gateway:7461/approvals/platform/list",
  }), /pinned internal service route/);
});

test("canonical Factory route accepts its signed product cookie and rejects client scope headers", async () => {
  const server = fixture(async () => { throw new Error("unexpected fetch"); });
  const base = await listen(server);
  try {
    const cookie = `__Host-shinrai_factory=${token(claims())}`;
    const accepted = await fetch(`${base}/auth`, { headers: { cookie } });
    assert.equal(accepted.status, 200);
    assert.equal(accepted.headers.get("x-shinrai-operator"), "operator-1");
    assert.equal(accepted.headers.get("x-shinrai-tenant"), "factory-tenant");
    assert.equal(accepted.headers.get("x-shinrai-provenance"), "Built by Shinrai");
    assert.equal((await fetch(`${base}/auth`, { headers: { cookie: `__Host-shinrai_factory=${token(claims({ product: "education" }))}` } })).status, 401);
    assert.equal((await fetch(`${base}/auth`, { headers: { cookie, "x-shinrai-product": "factory" } })).status, 400);
  } finally { await close(server); }
});

test("platform CAD reauth matches product membership and bridges one signed approval without trusting browser scope", async () => {
  const calls = [];
  const approval = token({ sub: "operator-1", tenant: "factory-tenant", product: "factory", purpose: "cad-approval", iat: now, exp: now + 120, jti: "cad-approval-1" });
  const server = fixture(async (url, options) => {
    calls.push({ url: String(url), options });
    if (String(url).includes("reconfirm")) return new Response(JSON.stringify({ schema: "shinrai.factory-cad-reauth.v1", assertion: approval, expires_in: 120 }), { status: 200, headers: { "content-type": "application/json" } });
    return new Response(JSON.stringify({ approvalToken: "local-bound-token", expiresIn: 120 }), { status: 200, headers: { "content-type": "application/json" } });
  });
  const base = await listen(server);
  try {
    const cookies = `__Host-shinrai_factory=${token(claims())}; __Host-shinrai_platform=${session()}`;
    const response = await fetch(`${base}/cad-approval`, {
      method: "POST",
      headers: { cookie: cookies, origin, "content-type": "application/json" },
      body: JSON.stringify({ projectId: "project-1", requestSha256: "a".repeat(64), evidenceSha256: "b".repeat(64), password: "correct horse battery staple" }),
    });
    assert.equal(response.status, 200);
    assert.deepEqual(await response.json(), { approvalToken: "local-bound-token", expiresIn: 120, attribution: "Built by Shinrai" });
    assert.equal(calls.length, 2);
    assert.equal(calls[0].options.headers.origin, origin);
    assert.match(calls[0].options.headers.cookie, /^__Host-shinrai_platform=[^;]+; __Host-shinrai_factory=[^;]+$/u);
    assert.equal("authorization" in calls[0].options.headers, false);
    const bridged = JSON.parse(calls[1].options.body);
    assert.deepEqual(Object.keys(bridged.platformApproval).sort(), ["exp", "iat", "jti", "sub", "tenant"]);
    assert.equal(calls[1].options.headers["x-shinrai-platform-cad-bridge"], bridgeToken);
  } finally { await close(server); }
});

test("cross-tenant sessions, forged approval claims, replay authority headers, and missing reauth fail closed", async () => {
  const wrongApproval = token({ sub: "operator-1", tenant: "other-factory", product: "factory", purpose: "cad-approval", iat: now, exp: now + 120, jti: "cad-approval-2" });
  const server = fixture(async () => new Response(JSON.stringify({ schema: "shinrai.factory-cad-reauth.v1", assertion: wrongApproval, expires_in: 120 }), { status: 200, headers: { "content-type": "application/json" } }));
  const base = await listen(server);
  const body = JSON.stringify({ projectId: "project-1", requestSha256: "a".repeat(64), evidenceSha256: "b".repeat(64), password: "correct horse battery staple" });
  try {
    const product = token(claims());
    const wrongSession = session({ memberships: [{ product: "factory", tenant: "other-factory" }] });
    assert.equal((await fetch(`${base}/cad-approval`, { method: "POST", headers: { cookie: `__Host-shinrai_factory=${product}; __Host-shinrai_platform=${wrongSession}`, origin, "content-type": "application/json" }, body })).status, 401);
    assert.equal((await fetch(`${base}/cad-approval`, { method: "POST", headers: { cookie: `__Host-shinrai_factory=${product}; __Host-shinrai_platform=${session()}`, origin, "content-type": "application/json", "x-shinrai-tenant": "factory-tenant" }, body })).status, 400);
    assert.equal((await fetch(`${base}/cad-approval`, { method: "POST", headers: { cookie: `__Host-shinrai_factory=${product}; __Host-shinrai_platform=${session()}`, origin, "content-type": "application/json" }, body })).status, 401);
  } finally { await close(server); }
});

test("approval command center proxy is Factory-scoped and read-only", async () => {
  const approvalId = "9fd57833-a8af-4b0d-b779-61c0f73993e5";
  const server = fixture(async (url, options) => {
    assert.match(String(url), /approvals\/platform\/list$/u);
    assert.equal(options.headers["x-shinrai-platform-cad-bridge"], bridgeToken);
    assert.deepEqual(JSON.parse(options.body), { sub: "operator-1", tenant: "factory-tenant" });
    return new Response(JSON.stringify({ approvals: [{
      id: approvalId,
      product: "factory",
      tenant: "factory-tenant",
      action: "cad_draft_generate",
      payload_hash: `sha256:${"a".repeat(64)}`,
      consequence: "Generate one evidence-bound non-manufacturing CAD draft",
      expires_at: now + 120,
      status: "confirmed",
      confirmed_by: "operator-1",
      confirmed_at: now,
      receipt: "r".repeat(43),
    }] }), { status: 200, headers: { "content-type": "application/json" } });
  });
  const base = await listen(server);
  try {
    const headers = { authorization: `Bearer ${token(claims())}` };
    const cookie = `__Host-shinrai_factory=${token(claims())}`;
    const internal = await (await fetch(`${base}/api/factory/approvals`, { headers })).json();
    assert.equal(internal.approvals[0].tenant, "factory-tenant");
    assert.equal(internal.approvals[0].receipt, "r".repeat(43));
    const nativeProjection = validateApprovalUpstreamList(internal, { product: "factory", tenant: "factory-tenant" });
    assert.equal(nativeProjection.approvals[0].fresh_reauth_required, true);
    const listed = await (await fetch(`${base}/api/approvals`, { headers: { cookie } })).json();
    assert.equal(listed.schema, "shinrai.approvals-command-center.v1");
    assert.equal(listed.approvals[0].fresh_reauth_required, true);
    assert.equal("tenant" in listed.approvals[0], false);
    assert.equal("receipt" in listed.approvals[0], false);

    const page = await fetch(`${base}/approvals?lang=en`, { headers: { cookie } });
    assert.equal(page.status, 200);
    assert.match(page.headers.get("content-security-policy"), /form-action 'none'/u);
    const markup = await page.text();
    assert.match(markup, /Read-only Factory signer audit/u);
    assert.match(markup, /Fresh password re-authentication is required/u);
    assert.match(markup, /Built by Shinrai/u);
    assert.doesNotMatch(markup, /factory-tenant|r{43}|Confirm approval|Execute confirmed/u);

    const blocked = await fetch(`${base}/api/factory/approvals/${approvalId}/confirm`, { method: "POST", headers });
    assert.equal(blocked.status, 409);
    assert.deepEqual(await blocked.json(), { error: "fresh_reauthentication_required", authority: "factory_dedicated_signer" });
    const cookieBlocked = await fetch(`${base}/api/approvals/${approvalId}/execute`, { method: "POST", headers: { cookie } });
    assert.equal(cookieBlocked.status, 409);
  } finally { await close(server); }
});
