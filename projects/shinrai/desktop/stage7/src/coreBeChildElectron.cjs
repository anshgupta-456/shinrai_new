/**
 * Core utilityProcess child (Electron) — no TypeScript / strip-types.
 * Uses Stage-7 loadShippedMoat + injected SHINRAI_MOAT_SECRET (keyBroker).
 * Protocol matches coreBeChild.mjs (MessagePort).
 */
const crypto = require("node:crypto");
const path = require("node:path");
const { pathToFileURL } = require("node:url");

let moat = null;
/** Side-channel events (dock_delta). */
let emitEvent = (_payload) => {};

async function ensureMoat() {
  if (moat) return moat;
  const mod = await import(pathToFileURL(path.join(__dirname, "loadMoat.js")).href);
  moat = mod.loadShippedMoat();
  return moat;
}

function bootPayload() {
  const external = process.env.SHINRAI_MOAT_MINT_EXTERNAL === "1";
  const secret = process.env.SHINRAI_MOAT_SECRET || "";
  const installed = external && secret.length >= 32;
  return {
    type: "ready",
    external,
    installed,
    hasHandler: installed,
    localFirst: process.env.SHINRAI_LOCAL_FIRST === "1",
    hasCredEnc: Boolean(process.env.SHINRAI_CRED_ENC_KEY),
    hasMoat: Boolean(secret),
    transport: "parentPort",
  };
}

async function handleMint(msg) {
  const m = await ensureMoat();
  const secret = process.env.SHINRAI_MOAT_SECRET || "";
  const external = process.env.SHINRAI_MOAT_MINT_EXTERNAL === "1";
  const tenant = String(msg.tenant || "tenant-a");
  const product = msg.product || "corporate";
  const intent = msg.intent || {
    __shinrai_action_intent__: true,
    draft_id: "draft_" + crypto.randomBytes(16).toString("hex"),
    action_kind: "email_send_new_draft",
    tenant_id: tenant,
    product,
    nonce: crypto.randomBytes(16).toString("hex"),
    expires_at: new Date(Date.now() + 600_000).toISOString(),
    title: "Core electron mint",
    summary: "utilityProcess + keyBroker",
    body: JSON.stringify({ to: "a@b.c", subject: "x", body: "y" }),
  };

  // Sole-signer: with EXTERNAL=1, Core first-sign path is refused.
  const core_sign_refused = external === true;

  if (!external || secret.length < 32) {
    return {
      type: "mint_result",
      ok: true,
      core_sign_refused,
      minted: false,
      draft_id: null,
      verify_ok: false,
    };
  }

  const payload = {
    action_kind: intent.action_kind,
    tenant_id: intent.tenant_id,
    product: intent.product,
    draft_id: intent.draft_id,
    nonce: intent.nonce,
    expires_at: intent.expires_at,
    title: String(intent.title || "").slice(0, 300),
    summary: String(intent.summary || "").slice(0, 2000),
    body: String(intent.body || ""),
  };
  const token = m.signApprovalToken(payload, secret);
  const verify_ok = m.verifyApprovalToken(token, secret).ok;
  return {
    type: "mint_result",
    ok: true,
    core_sign_refused,
    minted: verify_ok,
    draft_id: intent.draft_id,
    verify_ok,
  };
}

/**
 * Electron utilityProcess dock turn — Hermes HTTP when configured; no sqlite.
 * Main journals when persisted=false.
 */
async function handleDockTurn(msg) {
  const page = String(msg.page || "email").slice(0, 64);
  const prompt = String(msg.prompt || "").trim().slice(0, 4000);
  const chatId = String(msg.chat_id || `dock-${page}`).slice(0, 128);
  const tenant = String(msg.tenant || "tenant-a");
  const product = msg.product === "education" ? "education" : "corporate";
  if (!prompt) {
    return { type: "dock_turn_result", ok: false, error: "empty_prompt" };
  }

  let reply =
    `Core dock turn on ${page}. Ask recorded (${prompt.length} chars). ` +
    `Hermes unavailable — local Core stub (utilityProcess IPC).`;
  let hermes = false;
  let runId = null;
  let deltaCount = 0;

  try {
    const { pathToFileURL } = require("node:url");
    const hermesMod = await import(pathToFileURL(path.join(__dirname, "dockHermesTurn.js")).href);
    const hermesRes = await hermesMod.runDockHermesTurn({
      product,
      tenant,
      chatId,
      prompt,
      page,
      env: process.env,
      onDelta: (piece, meta) => {
        deltaCount += 1;
        emitEvent({
          type: "dock_delta",
          chat_id: chatId,
          page,
          delta: piece,
          run_id: meta && meta.run_id ? meta.run_id : null,
          hermes: true,
        });
      },
    });
    if (hermesRes?.reply) {
      reply = hermesRes.reply;
      hermes = true;
      runId = hermesRes.run_id;
      if (typeof hermesRes.delta_count === "number") {
        deltaCount = hermesRes.delta_count;
      }
    }
  } catch {
    /* fail-soft */
  }

  return {
    type: "dock_turn_result",
    ok: true,
    core: true,
    hermes,
    run_id: runId,
    streamed: hermes && deltaCount > 0,
    delta_count: deltaCount,
    persisted: false,
    transport: "parentPort",
    chat_id: chatId,
    page,
    reply,
  };
}

async function handlePageList(msg) {
  const tenant = String(msg.tenant || "");
  const product = msg.product === "education" ? "education" : "corporate";
  const page = String(msg.page || "");
  try {
    const { pathToFileURL: toUrl } = require("node:url");
    const mod = await import(toUrl(path.join(__dirname, "pageList.js")).href);
    const result = mod.listPageFromCache({
      tenant,
      product,
      page,
      env: process.env,
    });
    return { type: "page_list_result", ...result };
  } catch (err) {
    return {
      type: "page_list_result",
      ok: false,
      error: String(err && err.message ? err.message : err),
    };
  }
}

async function handlePageSync(msg) {
  const tenant = String(msg.tenant || "");
  const product = msg.product === "education" ? "education" : "corporate";
  try {
    const { pathToFileURL: toUrl } = require("node:url");
    const mod = await import(toUrl(path.join(__dirname, "pageSync.js")).href);
    const result = mod.syncPagesFromCache({
      tenant,
      product,
      page: msg.page || "all",
      mode: msg.mode === "fixture" ? "fixture" : "live",
      fixture: msg.fixture || null,
      env: process.env,
    });
    return { type: "page_sync_result", ...result };
  } catch (err) {
    return {
      type: "page_sync_result",
      ok: false,
      error: String(err && err.message ? err.message : err),
    };
  }
}

async function handle(msg) {
  const type = msg && msg.type;
  if (type === "ping") return { type: "pong", ok: true };
  if (type === "mint") return handleMint(msg);
  if (type === "dock_turn") return handleDockTurn(msg);
  if (type === "page_list") return handlePageList(msg);
  if (type === "page_sync") return handlePageSync(msg);
  if (type === "shutdown") return { type: "shutdown_ack", ok: true };
  throw new Error(`unknown type ${type}`);
}

function bindPort(port) {
  emitEvent = (payload) => {
    try {
      port.postMessage(payload);
    } catch {
      /* ignore */
    }
  };
  port.on("message", async (ev) => {
    const msg = ev && Object.prototype.hasOwnProperty.call(ev, "data") ? ev.data : ev;
    try {
      const reply = await handle(msg);
      port.postMessage({ id: msg.id, ...reply });
      if (msg.type === "shutdown") {
        setTimeout(() => process.exit(0), 10);
      }
    } catch (err) {
      port.postMessage({
        id: msg && msg.id,
        ok: false,
        error: String(err && err.message ? err.message : err),
      });
    }
  });
  if (typeof port.start === "function") port.start();
  port.postMessage(bootPayload());
}

if (process.parentPort) {
  process.parentPort.once("message", (e) => {
    try {
      const ports = e.ports || [];
      const p = ports[0];
      if (!p) {
        process.stderr.write("coreBeChildElectron: no MessagePort\n");
        process.exit(2);
        return;
      }
      bindPort(p);
    } catch (err) {
      process.stderr.write(`coreBeChildElectron: ${err}\n`);
      process.exit(3);
    }
  });
} else {
  process.stderr.write("coreBeChildElectron: requires Electron parentPort\n");
  process.exit(4);
}
