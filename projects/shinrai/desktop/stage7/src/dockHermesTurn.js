/**
 * Minimal Hermes /v1/runs client for desktop Core dock turns.
 * Fail-soft: missing runtime or network → null (caller keeps local stub).
 * Optional onDelta streams message.delta pieces to the shell (final output still returned).
 */
import { createHash } from "node:crypto";

const TURN_MS = Number(process.env.SHINRAI_DOCK_HERMES_TIMEOUT_MS) || 45_000;
const MAX_LINE = 2 * 1024 * 1024;

function sessionKey(tenant, chatId) {
  return createHash("sha256")
    .update(`${String(tenant).length}:${tenant}:${String(chatId).length}:${chatId}`)
    .digest("hex");
}

function runtimeFor(product, env = process.env) {
  const suffix = String(product || "corporate").toUpperCase();
  const baseUrl = env[`SHINRAI_AGENT_RUNTIME_URL_${suffix}`];
  const key = env[`SHINRAI_AGENT_RUNTIME_KEY_${suffix}`];
  if (!baseUrl || !key) return null;
  return { baseUrl: String(baseUrl).replace(/\/+$/, ""), key: String(key) };
}

/**
 * @param {{
 *   product?: string,
 *   tenant: string,
 *   chatId: string,
 *   prompt: string,
 *   page?: string,
 *   history?: { role: string, content: string }[],
 *   env?: NodeJS.ProcessEnv,
 *   fetchImpl?: typeof fetch,
 *   onDelta?: (piece: string, meta: { run_id: string }) => void,
 * }} opts
 * @returns {Promise<null | { hermes: true, run_id: string, reply: string, delta_count: number }>}
 */
export async function runDockHermesTurn(opts) {
  const env = opts.env || process.env;
  const product = opts.product === "education" ? "education" : "corporate";
  const target = runtimeFor(product, env);
  if (!target) return null;

  const fetchImpl = opts.fetchImpl || globalThis.fetch;
  if (typeof fetchImpl !== "function") return null;

  const prompt = String(opts.prompt || "").trim().slice(0, 4000);
  if (!prompt) return null;

  const onDelta = typeof opts.onDelta === "function" ? opts.onDelta : null;

  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), TURN_MS);

  try {
    const body = {
      input: prompt,
      session_id: sessionKey(opts.tenant, opts.chatId),
      user_id: opts.tenant,
      instructions:
        `You are the SHINRAI page dock for "${opts.page || "workspace"}". ` +
        `Be concise. Do not claim you sent email or changed calendar without a mint tool.`,
    };
    if (Array.isArray(opts.history)) {
      body.conversation_history = opts.history
        .filter((t) => t && (t.role === "user" || t.role === "assistant") && t.content)
        .map((t) => ({ role: t.role, content: String(t.content).slice(0, 8000) }));
    }

    const submit = await fetchImpl(`${target.baseUrl}/v1/runs`, {
      method: "POST",
      headers: {
        authorization: `Bearer ${target.key}`,
        "content-type": "application/json",
      },
      body: JSON.stringify(body),
      signal: controller.signal,
    });
    if (!submit.ok) return null;
    const submitted = await submit.json();
    const runId = submitted && submitted.run_id;
    if (!runId || typeof runId !== "string") return null;

    const stream = await fetchImpl(`${target.baseUrl}/v1/runs/${encodeURIComponent(runId)}/events`, {
      method: "GET",
      headers: {
        authorization: `Bearer ${target.key}`,
        accept: "text/event-stream",
      },
      signal: controller.signal,
    });
    if (!stream.ok || !stream.body) return null;

    let reply = "";
    let deltas = "";
    let deltaCount = 0;
    const reader = stream.body.getReader();
    const decoder = new TextDecoder();
    let buf = "";

    const emitPiece = (piece) => {
      const text = String(piece || "");
      if (!text) return;
      deltas += text;
      deltaCount += 1;
      if (onDelta) {
        try {
          onDelta(text, { run_id: runId });
        } catch {
          /* ignore listener errors */
        }
      }
    };

    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      buf += decoder.decode(value, { stream: true });
      if (buf.length > MAX_LINE * 4) return null;

      let nl;
      while ((nl = buf.indexOf("\n")) >= 0) {
        let line = buf.slice(0, nl);
        buf = buf.slice(nl + 1);
        if (line.endsWith("\r")) line = line.slice(0, -1);
        if (!line || line.startsWith(":")) continue;
        if (!line.startsWith("data:")) continue;
        const raw = line.slice(5).trim();
        if (!raw || raw === "[DONE]") continue;
        let ev;
        try {
          ev = JSON.parse(raw);
        } catch {
          continue;
        }
        const event = String(ev.event || "");
        if (event === "message.delta") {
          emitPiece(ev.delta ?? ev.content ?? ev.text ?? "");
        } else if (event === "run.completed") {
          reply = String(ev.output || deltas || "").trim();
          clearTimeout(timer);
          try {
            reader.cancel();
          } catch {
            /* ignore */
          }
          if (!reply) return null;
          return {
            hermes: true,
            run_id: runId,
            reply: reply.slice(0, 8000),
            delta_count: deltaCount,
          };
        } else if (event === "run.failed" || event === "run.cancelled") {
          clearTimeout(timer);
          return null;
        }
      }
    }

    reply = String(reply || deltas || "").trim();
    if (!reply) return null;
    return {
      hermes: true,
      run_id: runId,
      reply: reply.slice(0, 8000),
      delta_count: deltaCount,
    };
  } catch {
    return null;
  } finally {
    clearTimeout(timer);
  }
}

export function hasDockHermesRuntime(product = "corporate", env = process.env) {
  return runtimeFor(product, env) !== null;
}
