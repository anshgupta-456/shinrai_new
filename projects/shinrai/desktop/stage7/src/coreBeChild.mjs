/**
 * Core BE child (Stage-7) — Node fork IPC or Electron utilityProcess MessagePort.
 * Receives brokered env (MOAT + CRED + MINT_EXTERNAL). Installs desktop mint
 * from env, then answers: ready | mint | ping | shutdown.
 */
import crypto from "node:crypto";
import {
  getMoatMintHandler,
  isExternalMoatMint,
  mintActionIntent,
  signActionIntent,
} from "../../../BE/src/lib/actionIntent.ts";
import { installDesktopMintFromEnv } from "../../../BE/src/lib/desktopMintBoot.ts";
import { verifyApprovalToken } from "../../../BE/src/lib/moat.ts";

/** Side-channel events (dock_delta) — set by bindPort / fork IPC. */
let emitEvent = (_payload) => {};

function bootPayload() {
  const installed = installDesktopMintFromEnv();
  return {
    type: "ready",
    external: isExternalMoatMint(),
    installed,
    hasHandler: getMoatMintHandler() !== null,
    localFirst: process.env.SHINRAI_LOCAL_FIRST === "1",
    hasCredEnc: Boolean(process.env.SHINRAI_CRED_ENC_KEY),
    hasMoat: Boolean(process.env.SHINRAI_MOAT_SECRET),
    transport: process.parentPort ? "parentPort" : "ipc",
  };
}

function handleMint(msg) {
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
    title: "Core child mint",
    summary: "spawned with brokered env",
    body: JSON.stringify({ to: "a@b.c", subject: "x", body: "y" }),
  };
  const coreRefuse = signActionIntent(intent, tenant, product);
  const signed = mintActionIntent(intent, tenant, product);
  const secret = process.env.SHINRAI_MOAT_SECRET || "";
  return {
    type: "mint_result",
    ok: true,
    core_sign_refused: coreRefuse === null,
    minted: Boolean(signed?.token),
    draft_id: signed?.draft_id || null,
    verify_ok: signed ? verifyApprovalToken(signed.token, secret).ok : false,
  };
}

/**
 * Page-dock turn — prefer Hermes /v1/runs (fail-soft); always persist to localFirst.
 * Reply is Core-authored so the shell can distinguish Core vs local-only.
 */
async function handleDockTurn(msg) {
  const tenant = String(msg.tenant || "tenant-a");
  const product = msg.product === "education" ? "education" : "corporate";
  const page = String(msg.page || "email").slice(0, 64);
  const prompt = String(msg.prompt || "").trim().slice(0, 4000);
  const chatId = String(msg.chat_id || `dock-${page}`).slice(0, 128);
  if (!prompt) {
    return { type: "dock_turn_result", ok: false, error: "empty_prompt" };
  }
  if (process.env.SHINRAI_LOCAL_FIRST !== "1") {
    return { type: "dock_turn_result", ok: false, error: "local_first_required" };
  }

  const { openLocalChatStore } = await import("../../../BE/src/lib/localFirst/chats.ts");
  const store = openLocalChatStore(tenant, product, process.env);
  store.upsertChat({
    chat_id: chatId,
    title: `Dock · ${page}`,
    last_turn_preview: prompt.slice(0, 240),
  });
  const prior = store
    .listTurns(chatId)
    .filter((t) => t.role === "user" || t.role === "assistant")
    .map((t) => ({ role: t.role, content: t.content }));
  const userTurn = store.appendTurn(chatId, { role: "user", content: prompt, persona: "dock" });

  let reply =
    `Core dock turn on ${page}. Ask recorded (${prompt.length} chars). ` +
    `Hermes unavailable — local Core stub (IPC + localFirst persist).`;
  let hermes = false;
  let runId = null;
  let deltaCount = 0;

  try {
    const { runDockHermesTurn } = await import("./dockHermesTurn.js");
    const hermesRes = await runDockHermesTurn({
      product,
      tenant,
      chatId,
      prompt,
      page,
      history: prior,
      env: process.env,
      onDelta: (piece, meta) => {
        deltaCount += 1;
        emitEvent({
          type: "dock_delta",
          chat_id: chatId,
          page,
          delta: piece,
          run_id: meta?.run_id || null,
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
    /* fail-soft: keep local stub */
  }

  const asstTurn = store.appendTurn(chatId, {
    role: "assistant",
    content: reply,
    persona: hermes ? "dock-hermes" : "dock-core",
  });
  return {
    type: "dock_turn_result",
    ok: true,
    core: true,
    hermes,
    run_id: runId,
    streamed: hermes && deltaCount > 0,
    delta_count: deltaCount,
    persisted: true,
    chat_id: chatId,
    page,
    user_seq: userTurn.seq,
    assistant_seq: asstTurn.seq,
    reply,
  };
}

async function handlePageList(msg) {
  const tenant = String(msg.tenant || "");
  const product = msg.product === "education" ? "education" : "corporate";
  const page = String(msg.page || "");
  if (process.env.SHINRAI_LOCAL_FIRST !== "1") {
    return { type: "page_list_result", ok: false, error: "local_first_required" };
  }
  try {
    const { listPageFromMirror } = await import("./pageList.js");
    const result = await listPageFromMirror({
      tenant,
      product,
      page,
      env: process.env,
      openMirrorStore: () =>
        import("../../../BE/src/lib/localFirst/mirrors.ts"),
    });
    return { type: "page_list_result", ...result };
  } catch (err) {
    return {
      type: "page_list_result",
      ok: false,
      error: String(err?.message || err),
    };
  }
}

async function handlePageSync(msg) {
  const tenant = String(msg.tenant || "");
  const product = msg.product === "education" ? "education" : "corporate";
  if (process.env.SHINRAI_LOCAL_FIRST !== "1") {
    return { type: "page_sync_result", ok: false, error: "local_first_required" };
  }
  try {
    const { syncPagesFromMirror } = await import("./pageSync.js");
    const result = await syncPagesFromMirror({
      tenant,
      product,
      page: msg.page || "all",
      mode: msg.mode === "fixture" ? "fixture" : "live",
      fixture: msg.fixture || null,
      env: process.env,
      openMirrorStore: () =>
        import("../../../BE/src/lib/localFirst/mirrors.ts"),
      openGoogleSync: () => import("../../../BE/src/lib/google/sync.ts"),
    });
    return { type: "page_sync_result", ...result };
  } catch (err) {
    return {
      type: "page_sync_result",
      ok: false,
      error: String(err?.message || err),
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
  // Electron utilityProcess — wait for MessagePort transfer
  process.parentPort.once("message", (e) => {
    try {
      const ports = e.ports || [];
      const p = ports[0];
      if (!p) {
        process.stderr.write("coreBeChild: no MessagePort\n");
        process.exit(2);
        return;
      }
      bindPort(p);
    } catch (err) {
      process.stderr.write(`coreBeChild: ${err}\n`);
      process.exit(3);
    }
  });
} else if (typeof process.send === "function") {
  // Node fork IPC stand-in
  emitEvent = (payload) => {
    try {
      process.send(payload);
    } catch {
      /* ignore */
    }
  };
  const send = (msg) => process.send(msg);
  send(bootPayload());
  process.on("message", async (msg) => {
    if (!msg || typeof msg !== "object") return;
    try {
      const reply = await handle(msg);
      send({ id: msg.id, ...reply });
      if (msg.type === "shutdown") {
        setTimeout(() => process.exit(0), 10);
      }
    } catch (err) {
      send({
        id: msg.id,
        ok: false,
        error: String(err && err.message ? err.message : err),
      });
    }
  });
} else {
  process.stderr.write("coreBeChild: no parentPort/IPC\n");
  process.exit(4);
}
