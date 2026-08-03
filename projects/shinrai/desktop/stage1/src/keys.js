import crypto from "node:crypto";
import fs from "node:fs";
import path from "node:path";
import { spawnSync } from "node:child_process";

function b64(buf) {
  return Buffer.from(buf).toString("base64");
}
function fromB64(s) {
  return Buffer.from(s, "base64");
}

/** Wrap bytes with Windows DPAPI via PowerShell (user-scope, no admin). */
function dpapiProtect(plain) {
  const script = `
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Security
$bytes = [Convert]::FromBase64String('${b64(plain)}')
$prot = [System.Security.Cryptography.ProtectedData]::Protect(
  $bytes, $null, [System.Security.Cryptography.DataProtectionScope]::CurrentUser)
[Convert]::ToBase64String($prot)
`;
  const r = spawnSync(
    "powershell.exe",
    ["-NoProfile", "-NonInteractive", "-Command", script],
    { encoding: "utf8" }
  );
  if (r.status !== 0) {
    throw new Error(`DPAPI protect failed: ${r.stderr || r.stdout}`);
  }
  return fromB64(r.stdout.trim());
}

function dpapiUnprotect(blob) {
  const script = `
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Security
$bytes = [Convert]::FromBase64String('${b64(blob)}')
$plain = [System.Security.Cryptography.ProtectedData]::Unprotect(
  $bytes, $null, [System.Security.Cryptography.DataProtectionScope]::CurrentUser)
[Convert]::ToBase64String($plain)
`;
  const r = spawnSync(
    "powershell.exe",
    ["-NoProfile", "-NonInteractive", "-Command", script],
    { encoding: "utf8" }
  );
  if (r.status !== 0) {
    throw new Error(`DPAPI unprotect failed: ${r.stderr || r.stdout}`);
  }
  return fromB64(r.stdout.trim());
}

function aesGcmWrap(key, plain) {
  const iv = crypto.randomBytes(12);
  const cipher = crypto.createCipheriv("aes-256-gcm", key, iv);
  const ct = Buffer.concat([cipher.update(plain), cipher.final()]);
  const tag = cipher.getAuthTag();
  return Buffer.concat([iv, tag, ct]);
}

function aesGcmUnwrap(key, blob) {
  const iv = blob.subarray(0, 12);
  const tag = blob.subarray(12, 28);
  const ct = blob.subarray(28);
  const decipher = crypto.createDecipheriv("aes-256-gcm", key, iv);
  decipher.setAuthTag(tag);
  return Buffer.concat([decipher.update(ct), decipher.final()]);
}

export function hkdf(ikm, info, length = 32) {
  return Buffer.from(
    crypto.hkdfSync("sha256", ikm, Buffer.alloc(0), Buffer.from(info), length)
  );
}

/**
 * Load or create the 256-bit device key.
 * win32: DPAPI-wrapped file. Other OS: 0600 file (Stage 1 interim; keytar later).
 */
export function loadOrCreateDeviceKey(deviceWrappedPath, env = process.env) {
  fs.mkdirSync(path.dirname(deviceWrappedPath), { recursive: true, mode: 0o700 });
  const useDpapi =
    process.platform === "win32" && env.SHINRAI_DEVICE_KEY_PLAIN !== "1";
  if (fs.existsSync(deviceWrappedPath)) {
    const wrapped = fs.readFileSync(deviceWrappedPath);
    if (useDpapi) {
      return dpapiUnprotect(wrapped);
    }
    return wrapped;
  }
  const key = crypto.randomBytes(32);
  if (useDpapi) {
    fs.writeFileSync(deviceWrappedPath, dpapiProtect(key), { mode: 0o600 });
  } else {
    fs.writeFileSync(deviceWrappedPath, key, { mode: 0o600 });
  }
  return key;
}

export function wrapWdk(deviceKey, wdk) {
  return aesGcmWrap(deviceKey, wdk);
}

export function unwrapWdk(deviceKey, blob) {
  return aesGcmUnwrap(deviceKey, blob);
}

export function catalogSqlCipherKey(wdk) {
  // SQLCipher accepts passphrase; use hex of purpose-derived key.
  return hkdf(wdk, "catalog").toString("hex");
}

export function backupKey(wdk) {
  return hkdf(wdk, "backup-v1");
}
