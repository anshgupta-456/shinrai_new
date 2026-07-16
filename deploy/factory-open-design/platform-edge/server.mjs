import { createPublicKey, verify } from "node:crypto";
import { createServer } from "node:http";

const MAX_BODY_BYTES = 8 * 1024;
const MAX_ASSERTION_BYTES = 16 * 1024;
const SAFE_ID = /^[A-Za-z0-9][A-Za-z0-9._:@/-]{0,255}$/u;
const PROJECT_ID = /^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$/u;
const SHA256 = /^[a-f0-9]{64}$/u;
const TOKEN = /^[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+$/u;
const APPROVAL_ID = /^[0-9a-f]{8}-[0-9a-f]{4}-[1-5][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/iu;
const APPROVAL_ACTION = /^[a-z][a-z0-9_]{1,63}$/u;
const APPROVAL_HASH = /^sha256:[a-f0-9]{64}$/u;
const APPROVAL_RECEIPT = /^[A-Za-z0-9_-]{32,512}$/u;
const AUTHORITY_HEADERS = new Set([
  "x-shinrai-product",
  "x-shinrai-tenant",
  "x-shinrai-membership",
  "x-shinrai-agent-role",
  "x-shinrai-reviewer",
]);

function invariant(condition, message, statusCode = 401) {
  if (!condition) throw Object.assign(new Error(message), { statusCode });
}

function exactKeys(value, expected) {
  return value && typeof value === "object" && !Array.isArray(value)
    && Object.keys(value).length === expected.size
    && Object.keys(value).every((key) => expected.has(key));
}

export function platformAssertionPublicKey(value) {
  invariant(value?.type !== "private", "platform assertion verifier must be a public key", 500);
  if (typeof value === "string" || Buffer.isBuffer(value)) {
    invariant(!/PRIVATE KEY/u.test(String(value)), "platform assertion verifier must be a public key", 500);
  }
  let key;
  try {
    key = value?.type === "public" ? value : createPublicKey(value);
  } catch {
    throw Object.assign(new Error("platform assertion verifier must be an Ed25519 public key"), { statusCode: 500 });
  }
  invariant(key.type === "public" && key.asymmetricKeyType === "ed25519", "platform assertion verifier must be an Ed25519 public key", 500);
  return key;
}

function parsePayload(body) {
  try {
    const value = JSON.parse(Buffer.from(body, "base64url").toString("utf8"));
    invariant(value && typeof value === "object" && !Array.isArray(value), "assertion payload is malformed");
    return value;
  } catch (error) {
    if (error?.statusCode) throw error;
    throw Object.assign(new Error("assertion payload is malformed"), { statusCode: 401 });
  }
}

export function verifyPlatformAssertion(token, key, {
  purpose,
  maxTtlSeconds,
  now = Math.floor(Date.now() / 1000),
} = {}) {
  const encoded = String(token ?? "");
  invariant(encoded.length > 0 && encoded.length <= MAX_ASSERTION_BYTES && TOKEN.test(encoded), "assertion is malformed");
  const [body, signature] = encoded.split(".");
  const actual = Buffer.from(signature, "base64url");
  invariant(actual.length === 64 && verify(null, Buffer.from(body, "utf8"), platformAssertionPublicKey(key), actual), "assertion signature is invalid");
  const payload = parsePayload(body);
  invariant(payload.purpose === purpose, "assertion purpose mismatch");
  invariant(Number.isSafeInteger(payload.iat) && Number.isSafeInteger(payload.exp), "assertion timestamps are invalid");
  invariant(payload.iat <= now + 30 && payload.exp > now && payload.exp > payload.iat, "assertion is expired or future-dated");
  invariant(payload.exp - payload.iat <= maxTtlSeconds, "assertion lifetime is invalid");
  invariant(typeof payload.sub === "string" && SAFE_ID.test(payload.sub), "assertion subject is invalid");
  invariant(typeof payload.jti === "string" && SAFE_ID.test(payload.jti), "assertion identifier is invalid");
  return Object.freeze(payload);
}

function verifyProductAssertion(token, key, now) {
  const payload = verifyPlatformAssertion(token, key, { purpose: "product", maxTtlSeconds: 300, now });
  invariant(payload.product === "factory", "Factory product assertion required");
  invariant(typeof payload.tenant === "string" && SAFE_ID.test(payload.tenant), "Factory tenant is invalid");
  invariant(Number.isSafeInteger(payload.auth_version) && payload.auth_version >= 1, "Factory auth version is invalid");
  invariant(exactKeys(payload, new Set(["sub", "tenant", "product", "purpose", "auth_version", "iat", "exp", "jti"])), "Factory product assertion has unexpected claims");
  return payload;
}

function verifyPlatformSession(token, key, product, now) {
  const payload = verifyPlatformAssertion(token, key, { purpose: "platform-session", maxTtlSeconds: 28_800, now });
  invariant(Number.isSafeInteger(payload.auth_version) && payload.auth_version >= 1, "platform auth version is invalid");
  invariant(Array.isArray(payload.memberships) && payload.memberships.length <= 32, "platform memberships are invalid");
  const memberships = payload.memberships.filter((item) => exactKeys(item, new Set(["product", "tenant"])) && item.product === "factory" && item.tenant === product.tenant);
  invariant(memberships.length === 1 && payload.sub === product.sub && payload.auth_version === product.auth_version, "Factory membership boundary mismatch");
  invariant(exactKeys(payload, new Set(["sub", "purpose", "auth_version", "memberships", "iat", "exp", "jti"])), "platform session has unexpected claims");
  return payload;
}

function verifyCadApproval(token, key, product, now) {
  const payload = verifyPlatformAssertion(token, key, { purpose: "cad-approval", maxTtlSeconds: 120, now });
  invariant(payload.product === "factory" && payload.tenant === product.tenant && payload.sub === product.sub, "Factory CAD approval identity mismatch");
  invariant(exactKeys(payload, new Set(["sub", "tenant", "product", "purpose", "iat", "exp", "jti"])), "Factory CAD approval has unexpected claims");
  return payload;
}

function parseCookies(header) {
  const result = Object.create(null);
  const source = String(header ?? "");
  invariant(source.length <= 32 * 1024, "cookie header is oversized");
  for (const item of source.split(";")) {
    const index = item.indexOf("=");
    if (index < 1) continue;
    const name = item.slice(0, index).trim();
    if (!name || Object.hasOwn(result, name)) continue;
    try { result[name] = decodeURIComponent(item.slice(index + 1).trim()); }
    catch { throw Object.assign(new Error("cookie is malformed"), { statusCode: 401 }); }
  }
  return result;
}

async function readJson(request) {
  invariant(String(request.headers["content-type"] ?? "").toLowerCase().startsWith("application/json"), "JSON body required", 415);
  const chunks = [];
  let size = 0;
  for await (const chunk of request) {
    size += chunk.length;
    invariant(size <= MAX_BODY_BYTES, "request body is too large", 413);
    chunks.push(chunk);
  }
  let value;
  try { value = JSON.parse(Buffer.concat(chunks).toString("utf8")); }
  catch { throw Object.assign(new Error("request JSON is invalid"), { statusCode: 400 }); }
  invariant(value && typeof value === "object" && !Array.isArray(value), "request JSON is invalid", 400);
  return value;
}

function json(response, status, value, headers = {}) {
  const body = Buffer.from(JSON.stringify(value));
  response.writeHead(status, {
    "content-type": "application/json; charset=utf-8",
    "content-length": body.length,
    "cache-control": "no-store",
    "x-content-type-options": "nosniff",
    "referrer-policy": "no-referrer",
    ...headers,
  });
  response.end(body);
}

function empty(response, status, headers = {}) {
  response.writeHead(status, {
    "content-length": "0",
    "cache-control": "no-store",
    "x-content-type-options": "nosniff",
    "referrer-policy": "no-referrer",
    ...headers,
  });
  response.end();
}

function html(response, status, body) {
  const encoded = Buffer.from(body);
  response.writeHead(status, {
    "content-type": "text/html; charset=utf-8",
    "content-length": encoded.length,
    "cache-control": "no-store",
    "content-security-policy": "default-src 'none'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'; object-src 'none'; style-src 'unsafe-inline'",
    "x-content-type-options": "nosniff",
    "referrer-policy": "no-referrer",
    "x-frame-options": "DENY",
  });
  response.end(encoded);
}

function bearer(request) {
  const value = String(request.headers.authorization ?? "");
  invariant(value.startsWith("Bearer ") && value.length <= MAX_ASSERTION_BYTES + 7, "Factory product assertion required");
  return value.slice(7);
}

async function upstreamJson(fetchImpl, url, options) {
  let response;
  try { response = await fetchImpl(url, { ...options, redirect: "manual", signal: AbortSignal.timeout(10_000) }); }
  catch { throw Object.assign(new Error("identity boundary unavailable"), { statusCode: 503 }); }
  invariant(response.status < 300 || response.status >= 400, "identity redirect rejected", 502);
  let value;
  try { value = await response.json(); }
  catch { throw Object.assign(new Error("identity response is invalid"), { statusCode: 502 }); }
  if (!response.ok) throw Object.assign(new Error("identity request rejected"), { statusCode: response.status === 401 ? 401 : 502 });
  return value;
}

function rejectAuthorityHeaders(request) {
  for (const header of AUTHORITY_HEADERS) invariant(request.headers[header] === undefined, "client authority headers are forbidden", 400);
}

function validText(value, maxBytes) {
  return typeof value === "string" && value.length > 0 && Buffer.byteLength(value, "utf8") <= maxBytes
    && !/[\u0000-\u0008\u000b\u000c\u000e-\u001f\u007f]/u.test(value);
}

function projectFactoryApprovals(value, product) {
  invariant(exactKeys(value, new Set(["approvals"])) && Array.isArray(value.approvals) && value.approvals.length <= 200, "Factory approval list response is invalid", 502);
  const ids = new Set();
  const raw = [];
  const projected = value.approvals.map((record) => {
    const required = new Set(["id", "product", "tenant", "action", "payload_hash", "consequence", "expires_at", "status", "confirmed_by", "confirmed_at", "receipt"]);
    const allowed = new Set([...required, "execution_started_at"]);
    invariant(record && typeof record === "object" && !Array.isArray(record) && Object.keys(record).every((key) => allowed.has(key)) && [...required].every((key) => Object.hasOwn(record, key)), "Factory approval record is invalid", 502);
    invariant(APPROVAL_ID.test(record.id) && !ids.has(record.id), "Factory approval identity is invalid", 502);
    ids.add(record.id);
    invariant(record.product === "factory" && record.tenant === product.tenant, "Factory approval scope is invalid", 502);
    invariant(APPROVAL_ACTION.test(record.action) && APPROVAL_HASH.test(record.payload_hash), "Factory approval attestation is invalid", 502);
    invariant(validText(record.consequence, 4 * 1024), "Factory approval consequence is invalid", 502);
    invariant(Number.isSafeInteger(record.expires_at) && Number.isSafeInteger(record.confirmed_at), "Factory approval timestamps are invalid", 502);
    invariant(["confirmed", "outcome_unknown"].includes(record.status), "Factory approval status is invalid", 502);
    invariant(record.confirmed_by === product.sub && APPROVAL_RECEIPT.test(record.receipt), "Factory approval custody is invalid", 502);
    if (record.execution_started_at !== undefined) invariant(Number.isSafeInteger(record.execution_started_at), "Factory approval execution timestamp is invalid", 502);
    raw.push(Object.freeze({ ...record }));
    return Object.freeze({
      id: record.id,
      action: record.action,
      consequence: record.consequence,
      payload_hash: record.payload_hash,
      expires_at: record.expires_at,
      status: record.status,
      confirmation_status: "confirmed",
      execution_status: record.status === "outcome_unknown" ? "outcome_unknown" : "ready",
      audit_status: record.status === "outcome_unknown" ? "reconciliation_required" : "confirmation_recorded",
      fresh_reauth_required: true,
    });
  });
  return Object.freeze({
    raw: Object.freeze({ approvals: Object.freeze(raw) }),
    projection: Object.freeze({ schema: "shinrai.approvals-command-center.v1", approvals: Object.freeze(projected) }),
  });
}

function escapeHtml(value) {
  return String(value).replaceAll("&", "&amp;").replaceAll("<", "&lt;").replaceAll(">", "&gt;").replaceAll('"', "&quot;").replaceAll("'", "&#39;");
}

function approvalsPage(projection, language) {
  const ja = language === "ja";
  const copy = ja ? {
    title: "承認", subtitle: "Factory 署名監査（読み取り専用）", empty: "署名済みの CAD 承認はありません。",
    reauth: "新しいパスワード再認証が必要です。プロジェクト内の Factory 専用 CAD 署名機能から続行してください。",
    consequence: "影響", hash: "ペイロードハッシュ", expiry: "有効期限", status: "状態", confirmed: "確認済み", unknown: "結果の照合が必要",
  } : {
    title: "Approvals", subtitle: "Read-only Factory signer audit", empty: "No signed CAD approvals are recorded.",
    reauth: "Fresh password re-authentication is required. Continue only through the dedicated Factory CAD signer inside the project.",
    consequence: "Consequence", hash: "Payload hash", expiry: "Expires", status: "Status", confirmed: "Confirmed", unknown: "Outcome requires reconciliation",
  };
  const cards = projection.approvals.length === 0
    ? `<div class="empty">${copy.empty}</div>`
    : projection.approvals.map((item) => `<article aria-labelledby="approval-${escapeHtml(item.id)}"><header><h2 id="approval-${escapeHtml(item.id)}">${escapeHtml(item.action)}</h2><span>${escapeHtml(item.status === "confirmed" ? copy.confirmed : copy.unknown)}</span></header><dl><div><dt>${copy.consequence}</dt><dd>${escapeHtml(item.consequence)}</dd></div><div><dt>${copy.hash}</dt><dd class="hash">${escapeHtml(item.payload_hash)}</dd></div><div><dt>${copy.expiry}</dt><dd><time datetime="${new Date(item.expires_at * 1000).toISOString()}">${escapeHtml(new Date(item.expires_at * 1000).toLocaleString(ja ? "ja-JP" : "en-US", { timeZone: "UTC" }))} UTC</time></dd></div><div><dt>${copy.status}</dt><dd>${escapeHtml(item.status === "confirmed" ? copy.confirmed : copy.unknown)}</dd></div></dl><p class="reauth" role="note">${copy.reauth}</p></article>`).join("");
  return `<!doctype html><html lang="${ja ? "ja" : "en"}" data-shinrai-product="factory"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>${copy.title} · SHINRAI Factory</title><style>:root{font-family:Inter,ui-sans-serif,system-ui,sans-serif;color:#172033;background:#f4f2ee}*{box-sizing:border-box}body{margin:0}main{width:min(960px,100%);margin:auto;padding:32px 20px 72px}nav{display:flex;justify-content:space-between;align-items:center}a{color:#71340c;font-weight:700}h1{font-size:2rem;margin:40px 0 4px}.subtitle{color:#64708a}.grid{display:grid;gap:16px;margin-top:28px}article,.empty{background:#fff;border:1px solid #ded8cf;border-radius:16px;padding:22px;box-shadow:0 12px 28px #5e472614}header{display:flex;justify-content:space-between;gap:16px;align-items:start}header span{background:#f5e6d7;color:#71340c;border-radius:999px;padding:5px 10px;font-size:.8rem;font-weight:800}h2{font-size:1rem;margin:0}dl{display:grid;gap:12px;margin:20px 0}dl div{display:grid;grid-template-columns:160px 1fr;gap:12px}dt{font-size:.78rem;color:#64708a;font-weight:800}dd{margin:0}.hash{overflow-wrap:anywhere;font-family:ui-monospace,monospace;font-size:.8rem}.reauth{border-left:4px solid #9a4c14;background:#fff5ea;padding:12px;margin:0;color:#71340c}.built{margin-top:24px;color:#64708a;font-size:.76rem;font-weight:800}@media(max-width:620px){dl div{grid-template-columns:1fr;gap:3px}}</style></head><body><main><nav><strong>SHINRAI Factory</strong><a href="/factory/">${ja ? "ワークスペース" : "Workspace"}</a></nav><h1>${copy.title}</h1><p class="subtitle">${copy.subtitle}</p><section class="grid" aria-label="${copy.title}">${cards}</section><div class="built" data-shinrai-provenance="product-chrome">Built by Shinrai</div></main></body></html>`;
}

function productFromCookies(request, publicKey, now) {
  const jar = parseCookies(request.headers.cookie);
  return { jar, product: verifyProductAssertion(jar["__Host-shinrai_factory"], publicKey, now) };
}

export function createFactoryPlatformEdge({
  publicKey,
  bridgeToken,
  reauthUrl,
  cadBridgeUrl,
  approvalListUrl,
  allowedOrigin,
  fetchImpl = fetch,
  now = () => Math.floor(Date.now() / 1000),
}) {
  const verificationKey = platformAssertionPublicKey(publicKey);
  invariant(typeof bridgeToken === "string" && bridgeToken.length >= 32, "Factory platform bridge token is invalid", 500);
  const internalEndpoints = [
    ["reauth", reauthUrl, "shinrai-identity-gateway", "8080", "/auth/factory/reconfirm"],
    ["CAD bridge", cadBridgeUrl, "factory-auth-gateway", "7461", "/cad-approval/platform"],
    ["approval list", approvalListUrl, "factory-auth-gateway", "7461", "/approvals/platform/list"],
  ];
  for (const [label, value, hostname, port, pathname] of internalEndpoints) {
    let url;
    try { url = new URL(value); }
    catch { throw Object.assign(new Error(`${label} URL is invalid`), { statusCode: 500 }); }
    invariant(
      url.protocol === "http:" && url.hostname === hostname && url.port === port && url.pathname === pathname
        && !url.username && !url.password && !url.search && !url.hash,
      `${label} URL must match its pinned internal service route`,
      500,
    );
  }
  let publicOrigin;
  try { publicOrigin = new URL(allowedOrigin); }
  catch { throw Object.assign(new Error("Factory platform origin must be HTTPS"), { statusCode: 500 }); }
  invariant(
    publicOrigin.protocol === "https:" && !publicOrigin.username && !publicOrigin.password
      && publicOrigin.pathname === "/" && !publicOrigin.search && !publicOrigin.hash
      && publicOrigin.origin === allowedOrigin,
    "Factory platform origin must be an exact HTTPS origin",
    500,
  );

  const loadApprovals = async (product) => projectFactoryApprovals(await upstreamJson(fetchImpl, approvalListUrl, {
    method: "POST",
    headers: { "x-shinrai-platform-cad-bridge": bridgeToken, "content-type": "application/json", accept: "application/json" },
    body: JSON.stringify({ sub: product.sub, tenant: product.tenant }),
  }), product);

  return createServer(async (request, response) => {
    try {
      const url = new URL(request.url, "http://factory-platform-edge.internal");
      if (request.method === "GET" && url.pathname === "/health") return json(response, 200, { status: "ready", service: "shinrai-factory-platform-edge" });
      rejectAuthorityHeaders(request);

      if (request.method === "GET" && url.pathname === "/auth") {
        const { product } = productFromCookies(request, verificationKey, now());
        return empty(response, 200, {
          "x-shinrai-operator": product.sub,
          "x-shinrai-tenant": product.tenant,
          "x-shinrai-identity-adapter": "platform-sso",
          "x-shinrai-provenance": "Built by Shinrai",
        });
      }

      if (request.method === "GET" && url.pathname === "/approvals") {
        const { product } = productFromCookies(request, verificationKey, now());
        return html(response, 200, approvalsPage((await loadApprovals(product)).projection, url.searchParams.get("lang") === "ja" ? "ja" : "en"));
      }

      if (request.method === "POST" && url.pathname === "/cad-approval") {
        invariant(String(request.headers.origin ?? "").replace(/\/$/u, "") === allowedOrigin, "Factory origin rejected", 403);
        const current = now();
        const { jar, product } = productFromCookies(request, verificationKey, current);
        const productAssertionToken = jar["__Host-shinrai_factory"];
        const platformSessionToken = jar["__Host-shinrai_platform"];
        verifyPlatformSession(platformSessionToken, verificationKey, product, current);
        const input = await readJson(request);
        invariant(exactKeys(input, new Set(["projectId", "requestSha256", "evidenceSha256", "password"])), "CAD approval request has unexpected fields", 400);
        invariant(typeof input.projectId === "string" && PROJECT_ID.test(input.projectId), "CAD project is invalid", 422);
        invariant(typeof input.requestSha256 === "string" && SHA256.test(input.requestSha256), "CAD request hash is invalid", 422);
        invariant(typeof input.evidenceSha256 === "string" && SHA256.test(input.evidenceSha256), "CAD evidence hash is invalid", 422);
        invariant(typeof input.password === "string" && input.password.length > 0 && input.password.length <= 1024, "fresh password is required", 422);
        const reauth = await upstreamJson(fetchImpl, reauthUrl, {
          method: "POST",
          headers: {
            cookie: `__Host-shinrai_platform=${encodeURIComponent(platformSessionToken)}; __Host-shinrai_factory=${encodeURIComponent(productAssertionToken)}`,
            origin: allowedOrigin,
            "content-type": "application/json",
            accept: "application/json",
          },
          body: JSON.stringify({ password: input.password }),
        });
        invariant(
          exactKeys(reauth, new Set(["schema", "assertion", "expires_in"]))
            && reauth.schema === "shinrai.factory-cad-reauth.v1"
            && typeof reauth.assertion === "string"
            && Number.isSafeInteger(reauth.expires_in)
            && reauth.expires_in >= 1
            && reauth.expires_in <= 120,
          "CAD re-authentication response is invalid",
          502,
        );
        const approvalNow = now();
        const approval = verifyCadApproval(reauth.assertion, verificationKey, product, approvalNow);
        invariant(approval.exp - approvalNow <= reauth.expires_in, "CAD re-authentication expiry is inconsistent", 502);
        const bridged = await upstreamJson(fetchImpl, cadBridgeUrl, {
          method: "POST",
          headers: { "x-shinrai-platform-cad-bridge": bridgeToken, "content-type": "application/json", accept: "application/json" },
          body: JSON.stringify({
            projectId: input.projectId,
            requestSha256: input.requestSha256,
            evidenceSha256: input.evidenceSha256,
            platformApproval: { sub: approval.sub, tenant: approval.tenant, jti: approval.jti, iat: approval.iat, exp: approval.exp },
          }),
        });
        invariant(exactKeys(bridged, new Set(["approvalToken", "expiresIn"])) && typeof bridged.approvalToken === "string" && Number.isSafeInteger(bridged.expiresIn), "CAD bridge response is invalid", 502);
        return json(response, 200, { ...bridged, attribution: "Built by Shinrai" });
      }

      if (request.method === "GET" && ["/api/factory/approvals", "/api/approvals"].includes(url.pathname)) {
        const product = url.pathname === "/api/factory/approvals"
          ? verifyProductAssertion(bearer(request), verificationKey, now())
          : productFromCookies(request, verificationKey, now()).product;
        const approvals = await loadApprovals(product);
        return json(response, 200, url.pathname === "/api/factory/approvals" ? approvals.raw : approvals.projection);
      }

      if (url.pathname.startsWith("/api/factory/approvals/") || url.pathname.startsWith("/api/approvals/")) {
        if (url.pathname.startsWith("/api/factory/")) verifyProductAssertion(bearer(request), verificationKey, now());
        else productFromCookies(request, verificationKey, now());
        return json(response, 409, { error: "fresh_reauthentication_required", authority: "factory_dedicated_signer" });
      }
      return json(response, 404, { error: "not_found" });
    } catch (error) {
      const status = Number.isInteger(error?.statusCode) ? error.statusCode : 401;
      return json(response, status, { error: status >= 500 ? "boundary_unavailable" : "request_rejected" });
    }
  });
}
