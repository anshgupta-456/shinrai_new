/**
 * Integration tier §13.1 — sandboxed effects mediated by Core.
 * Real OS AppContainer is Stage 12 hardening; here Core enforces allowlists
 * before any I/O, and never passes credentials to the plugin.
 */
import fs from "node:fs";
import http from "node:http";
import https from "node:https";
import path from "node:path";
import { PluginKill } from "./computeHost.js";

export function runIntegrationCall({
  manifest,
  caps,
  capabilityBroker,
  pluginId,
  call,
}) {
  const { op, args = {}, handle } = call;
  const timeoutMs = manifest.resources.timeout_ms;

  if (op === "credentials.get" || op === "secrets.read") {
    throw new PluginKill("no_credentials", { op });
  }

  if (op === "fs.read") {
    const rec = capabilityBroker.resolve(handle, pluginId);
    if (!rec || rec.capability !== "documents.read") {
      throw new PluginKill("capability_denied", { op, handle });
    }
    const root = rec.scope.path || rec.scope.root;
    const target = path.resolve(args.path || "");
    if (!isUnder(target, root)) {
      throw new PluginKill("path_escape", { target, root });
    }
    if (!fs.existsSync(target)) return { ok: true, content: null };
    return { ok: true, content: fs.readFileSync(target, "utf8") };
  }

  if (op === "net.fetch") {
    const grant = manifest.capabilities["net.fetch"];
    if (!grant) throw new PluginKill("capability_denied", { op: "net.fetch" });
    const url = new URL(args.url);
    if (!grant.hosts.includes(url.hostname)) {
      throw new PluginKill("egress_denied", { host: url.hostname, allow: grant.hosts });
    }
    // Gate uses loopback stub only — no real external egress in tests
    if (url.hostname === "127.0.0.1" || url.hostname === "localhost") {
      return fetchLoopback(url, timeoutMs);
    }
    // Exact host allowed but Stage 10 gate does not dial external nets
    return { ok: true, status: 200, body: "stub-ok", stub: true };
  }

  throw new PluginKill("unknown_op", { op });
}

function isUnder(target, root) {
  if (!root) return false;
  const t = path.resolve(target).toLowerCase();
  const r = path.resolve(root).toLowerCase();
  return t === r || t.startsWith(r + path.sep);
}

function fetchLoopback(url, timeoutMs) {
  return new Promise((resolve, reject) => {
    const lib = url.protocol === "https:" ? https : http;
    const req = lib.get(url, { timeout: timeoutMs }, (res) => {
      let body = "";
      res.on("data", (c) => {
        body += c;
        if (body.length > 64 * 1024) {
          req.destroy();
          reject(new PluginKill("response_too_large"));
        }
      });
      res.on("end", () => resolve({ ok: true, status: res.statusCode, body }));
    });
    req.on("timeout", () => {
      req.destroy();
      reject(new PluginKill("timeout_exceeded"));
    });
    req.on("error", (e) => reject(new PluginKill("net_error", { message: String(e) })));
  });
}
