/**
 * RFC 8252 native-app OAuth (B11) — loopback + PKCE, no client secret.
 * Tokens land in desktop; encrypted with HKDF(WDK,"cred-enc-v1") ≠ moat key.
 */
import crypto from "node:crypto";
import fs from "node:fs";
import http from "node:http";
import path from "node:path";
import { credentialEncKey, moatSigningSecret } from "./keys.js";

export function generatePkce() {
  const verifier = crypto.randomBytes(32).toString("base64url");
  const challenge = crypto.createHash("sha256").update(verifier).digest("base64url");
  return { verifier, challenge, method: "S256" };
}

export function buildAuthorizeUrl({
  authEndpoint,
  clientId,
  redirectUri,
  scope,
  state,
  codeChallenge,
}) {
  const u = new URL(authEndpoint);
  u.searchParams.set("response_type", "code");
  u.searchParams.set("client_id", clientId);
  u.searchParams.set("redirect_uri", redirectUri);
  u.searchParams.set("scope", scope);
  u.searchParams.set("state", state);
  u.searchParams.set("code_challenge", codeChallenge);
  u.searchParams.set("code_challenge_method", "S256");
  return u.toString();
}

/**
 * Start loopback server on http://127.0.0.1:<ephemeral>.
 * Returns a Promise resolving to { redirectUri, waitForCode, inject, close }.
 */
export function startLoopback({ timeoutMs = 120_000 } = {}) {
  return new Promise((resolveListen, rejectListen) => {
    let settle;
    const codePromise = new Promise((resolve, reject) => {
      settle = { resolve, reject };
    });
    const server = http.createServer((req, res) => {
      try {
        const url = new URL(req.url || "/", "http://127.0.0.1");
        const code = url.searchParams.get("code");
        const state = url.searchParams.get("state");
        const err = url.searchParams.get("error");
        res.writeHead(200, { "Content-Type": "text/plain; charset=utf-8" });
        res.end("SHINRAI OAuth complete — you can close this window.");
        server.close();
        if (err) settle.reject(Object.assign(new Error(err), { code: "OAUTH_ERROR" }));
        else if (!code) settle.reject(Object.assign(new Error("missing code"), { code: "OAUTH_NO_CODE" }));
        else settle.resolve({ code, state });
      } catch (e) {
        settle.reject(e);
      }
    });
    server.once("error", rejectListen);
    server.listen(0, "127.0.0.1", () => {
      const address = server.address();
      const port = address.port;
      const redirectUri = `http://127.0.0.1:${port}/oauth/callback`;
      const timer = setTimeout(() => {
        server.close();
        settle.reject(Object.assign(new Error("oauth timeout"), { code: "OAUTH_TIMEOUT" }));
      }, timeoutMs);
      resolveListen({
        port,
        redirectUri,
        waitForCode: () => codePromise,
        inject: (query) => {
          http.get(`${redirectUri}?${query}`, () => {});
        },
        close: () =>
          new Promise((r) => {
            clearTimeout(timer);
            server.close(() => r());
          }),
      });
    });
  });
}

function aesGcmSeal(key, plain) {
  const iv = crypto.randomBytes(12);
  const cipher = crypto.createCipheriv("aes-256-gcm", key, iv);
  const ct = Buffer.concat([cipher.update(plain), cipher.final()]);
  const tag = cipher.getAuthTag();
  return Buffer.concat([iv, tag, ct]);
}

function aesGcmOpen(key, blob) {
  const iv = blob.subarray(0, 12);
  const tag = blob.subarray(12, 28);
  const ct = blob.subarray(28);
  const decipher = crypto.createDecipheriv("aes-256-gcm", key, iv);
  decipher.setAuthTag(tag);
  return Buffer.concat([decipher.update(ct), decipher.final()]);
}

/** Persist OAuth tokens — always credentialEncKey, never moatSigningSecret. */
export function storeTokens(wdk, tokensDir, record) {
  fs.mkdirSync(tokensDir, { recursive: true, mode: 0o700 });
  const key = credentialEncKey(wdk);
  const packed = aesGcmSeal(key, Buffer.from(JSON.stringify(record), "utf8"));
  const file = path.join(tokensDir, `${record.provider || "google"}.cred`);
  fs.writeFileSync(file, packed, { mode: 0o600 });
  return file;
}

export function loadTokens(wdk, tokensDir, provider = "google") {
  const file = path.join(tokensDir, `${provider}.cred`);
  if (!fs.existsSync(file)) return null;
  const key = credentialEncKey(wdk);
  const plain = aesGcmOpen(key, fs.readFileSync(file));
  return JSON.parse(plain.toString("utf8"));
}

/** F11: moat signing material must not decrypt credential ciphertext. */
export function assertKeySeparation(wdk, tokensDir, provider = "google") {
  const file = path.join(tokensDir, `${provider}.cred`);
  if (!fs.existsSync(file)) throw new Error("no cred file");
  const blob = fs.readFileSync(file);
  // Derive a 32-byte key from the moat secret hex — still ≠ cred-enc key
  const wrongKey = Buffer.from(moatSigningSecret(wdk).slice(0, 64), "hex");
  try {
    aesGcmOpen(wrongKey, blob);
    return false;
  } catch {
    return true;
  }
}
