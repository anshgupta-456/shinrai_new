#!/usr/bin/env node
import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { extname, resolve } from "node:path";
import { performance } from "node:perf_hooks";

const genius = process.env.SHINRAI_GENIUS_URL ?? "http://127.0.0.1:8003";
const embed = process.env.SHINRAI_EMBED_URL ?? "http://127.0.0.1:8220";
const rerank = process.env.SHINRAI_RERANK_URL ?? "http://127.0.0.1:8221";
const imagePath = resolve(process.env.SHINRAI_VISION_IMAGE ?? "projects/Factory/docs/assets/logo.png");
const timings = {};

async function request(name, url, options = {}) {
  const started = performance.now();
  const response = await fetch(url, { ...options, signal: AbortSignal.timeout(600_000) });
  timings[name] = Math.round(performance.now() - started);
  const text = await response.text();
  let payload;
  try { payload = JSON.parse(text); }
  catch { throw new Error(`${name} returned non-JSON HTTP ${response.status}`); }
  if (!response.ok) throw new Error(`${name} failed HTTP ${response.status}: ${JSON.stringify(payload).slice(0, 500)}`);
  return payload;
}

const post = (name, base, path, payload) => request(name, `${base}${path}`, {
  method: "POST",
  headers: { "content-type": "application/json" },
  body: JSON.stringify(payload)
});

const models = await request("models", `${genius}/v1/models`);
assert.ok(models.data?.some((model) => model.id === "shinrai-genius"), "shinrai-genius alias is absent");

for (const [name, prompt] of [
  ["english", "Reply with one concise sentence confirming that Shinrai Genius is ready."],
  ["japanese", "日本語で一文だけ、SHINRAI の準備ができていることを丁寧に確認してください。"]
]) {
  const result = await post(name, genius, "/v1/chat/completions", {
    model: "shinrai-genius",
    messages: [{ role: "user", content: prompt }],
    temperature: 0,
    max_tokens: 256
  });
  assert.ok(String(result.choices?.[0]?.message?.content ?? "").trim(), `${name} response is empty`);
}

const continuityCode = "SHINRAI-JULY-417";
const continuityFirst = await post("continuity_seed", genius, "/v1/chat/completions", {
  model: "shinrai-genius",
  messages: [{ role: "user", content: `Remember the exact code ${continuityCode}. Reply only with acknowledged.` }],
  temperature: 0,
  max_tokens: 128
});
const continuitySeedReply = continuityFirst.choices?.[0]?.message;
assert.ok(String(continuitySeedReply?.content ?? "").trim(), "continuity seed response is empty");
const continuityRecall = await post("continuity_recall", genius, "/v1/chat/completions", {
  model: "shinrai-genius",
  messages: [
    { role: "user", content: `Remember the exact code ${continuityCode}. Reply only with acknowledged.` },
    continuitySeedReply,
    { role: "user", content: "What exact code did I ask you to remember? Reply only with the code." }
  ],
  temperature: 0,
  max_tokens: 128
});
assert.match(
  String(continuityRecall.choices?.[0]?.message?.content ?? ""),
  new RegExp(continuityCode),
  "multi-turn continuity did not preserve the exact code",
);

const toolPrompt = "Call record_check exactly once for item bolt, quantity 3, urgent true, note null, tags alpha and beta, and dimensions width 12.5 and height 7.";
const toolResult = await post("tool_call", genius, "/v1/chat/completions", {
  model: "shinrai-genius",
  messages: [{
    role: "user",
    content: toolPrompt
  }],
  tools: [{
    type: "function",
    function: {
      name: "record_check",
      description: "Record a deterministic structured validation input.",
      parameters: {
        type: "object",
        additionalProperties: false,
        required: ["item", "quantity", "urgent", "note", "tags", "dimensions"],
        properties: {
          item: { type: "string" },
          quantity: { type: "integer" },
          urgent: { type: "boolean" },
          note: { type: ["string", "null"] },
          tags: { type: "array", items: { type: "string" } },
          dimensions: {
            type: "object",
            additionalProperties: false,
            required: ["width", "height"],
            properties: { width: { type: "number" }, height: { type: "number" } }
          }
        }
      }
    }
  }],
  tool_choice: { type: "function", function: { name: "record_check" } },
  temperature: 0,
  max_tokens: 512
});
const toolCall = toolResult.choices?.[0]?.message?.tool_calls?.[0];
const toolReasoning = toolResult.choices?.[0]?.message?.reasoning_content;
assert.equal(toolCall?.function?.name, "record_check", "structured tool call was not emitted");
assert.ok(toolCall?.id, "structured tool call has no id");
const args = JSON.parse(toolCall.function.arguments);
assert.deepEqual(args, {
  item: "bolt",
  quantity: 3,
  urgent: true,
  note: null,
  tags: ["alpha", "beta"],
  dimensions: { width: 12.5, height: 7 }
});

const continuation = await post("tool_error_continuation", genius, "/v1/chat/completions", {
  model: "shinrai-genius",
  messages: [
    { role: "user", content: toolPrompt },
    {
      role: "assistant",
      content: null,
      tool_calls: [toolCall],
      ...(typeof toolReasoning === "string" && toolReasoning.length > 0
        ? { reasoning_content: toolReasoning }
        : {})
    },
    { role: "tool", tool_call_id: toolCall.id, content: JSON.stringify({ ok: false, error: "approval_required" }) },
    { role: "user", content: "Explain the blocked outcome in one sentence without retrying the tool." }
  ],
  tools: [{
    type: "function",
    function: { name: "record_check", description: "Record validation input.", parameters: { type: "object", properties: {} } }
  }],
  temperature: 0,
  max_tokens: 256
});
assert.ok(String(continuation.choices?.[0]?.message?.content ?? "").trim(), "tool-error continuation is empty");

const suffix = extname(imagePath).toLowerCase();
const mime = suffix === ".jpg" || suffix === ".jpeg" ? "image/jpeg" : "image/png";
const image = await readFile(imagePath);
const visionResult = await post("vision", genius, "/v1/chat/completions", {
  model: "shinrai-genius",
  messages: [{
    role: "user",
    content: [
      { type: "image_url", image_url: { url: `data:${mime};base64,${image.toString("base64")}` } },
      { type: "text", text: "Inspect this image carefully and state the most prominent visible word or symbol. Do not invent unreadable text." }
    ]
  }],
  temperature: 0,
  max_tokens: 256
});
assert.ok(String(visionResult.choices?.[0]?.message?.content ?? "").trim(), "vision response is empty");

const embedding = await post("embedding", embed, "/v1/embeddings", {
  model: "bge-m3",
  input: "Shinrai multilingual retrieval verification"
});
assert.equal(embedding.data?.[0]?.embedding?.length, 1024, "embedding dimension is not 1024");

const ranking = await post("rerank", rerank, "/v1/rerank", {
  model: "bge-reranker-v2-m3",
  query: "Which city is the capital of Japan?",
  documents: ["Tokyo is the capital of Japan.", "Bananas are yellow fruit."],
  top_n: 2
});
assert.equal(ranking.results?.[0]?.index, 0, "reranker did not rank the relevant document first");

process.stdout.write(`${JSON.stringify({
  status: "pass",
  model: "shinrai-genius",
  tool: "record_check",
  vision_image: imagePath,
  embedding_dimensions: 1024,
  rerank_first_index: 0,
  timings_ms: timings
}, null, 2)}\n`);
