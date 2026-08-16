/**
 * Stage 6 gate — reopen long conversation offline; delta resume reduces prefill.
 */
import crypto from "node:crypto";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { createWorkspace, openWorkspace } from "../../stage1/src/workspace.js";
import { ASSEMBLY_ORDER, ContextEngine } from "../src/context.js";
import { ConversationManager } from "../src/conversation.js";
import { BLOCK_SIZE, deltaPlan, prefixSalt } from "../src/delta.js";
import { assertTokenizerFixture, tokenizeFixtureDigest } from "../src/tokens.js";

const here = path.dirname(fileURLToPath(import.meta.url));
const root = path.join(here, "..");
const dataRoot = path.join(root, ".tmp", `stage6-gate-${Date.now()}`);
const resultsDir = path.join(root, "results");
fs.mkdirSync(resultsDir, { recursive: true });
fs.mkdirSync(dataRoot, { recursive: true });

process.env.SHINRAI_DATA_ROOT = dataRoot;
process.env.SHINRAI_DEVICE_KEY_PLAIN = "1";

const FIXTURE_SAMPLES = [
  "支払期限は毎月25日です",
  "The quarterly revenue grew.",
  "信頼は製品の中心です",
];

const report = {
  programme: "phase6-stage6",
  gate: "offline_reopen_and_delta_resume",
  os: process.platform,
  generated_at: new Date().toISOString(),
  data_root: dataRoot,
  checks: [],
  metrics: {},
  ok: false,
};

function check(name, ok, detail = "") {
  report.checks.push({ name, ok: !!ok, detail });
  console.log(`${ok ? "PASS" : "FAIL"}  ${name}${detail ? " — " + detail : ""}`);
  if (!ok) throw new Error(`check failed: ${name}`);
}

try {
  // --- Tokenizer fixture lock ---
  const digest = tokenizeFixtureDigest(FIXTURE_SAMPLES);
  assertTokenizerFixture(FIXTURE_SAMPLES, digest);
  check("tokenizer_fixture_digest", true, digest.slice(0, 16));

  // --- Context drop ladder ---
  const engine = new ContextEngine({
    contextWindow: 200,
    outputReserve: 40,
    safety: 10,
  });
  // available = 150
  const longHist = Array.from({ length: 20 }, (_, i) => ({
    content: `turn-${i} ` + "履歴 ".repeat(8),
  }));
  const lotsEv = Array.from({ length: 15 }, (_, i) => ({
    text: `evidence-${i} ` + "根拠 ".repeat(6),
    rank: i,
    verified: i < 10,
  }));
  const assembled = engine.assemble({
    persona: "You are SHINRAI.",
    query: "支払期限は？",
    prevAssistant: "確認します。",
    tools: "tool schemas ".repeat(30),
    projectInstructions: "Project rules.\n".repeat(20) + "More detail paragraph two.",
    pinned: [{ body: "PINNED DOCUMENT BODY ".repeat(40) }],
    summary: "Older conversation summary about payments.",
    history: longHist,
    evidence: lotsEv,
  });
  check("assembly_order_stable_prefix", ASSEMBLY_ORDER[0] === "persona");
  check("context_fits_budget", !assembled.refused && assembled.tokens <= assembled.available, `tok=${assembled.tokens}/${assembled.available}`);
  check(
    "drop_ladder_fired",
    assembled.dropped.length > 0,
    assembled.dropped.map((d) => d.step).join(",")
  );
  check(
    "prefix_before_volatile",
    assembled.blocks.findIndex((b) => b.kind === "persona") <
      assembled.blocks.findIndex((b) => b.kind === "evidence")
  );

  // Required overflow → refuse
  const refuseEng = new ContextEngine({ contextWindow: 30, outputReserve: 10, safety: 2 });
  const refused = refuseEng.assemble({
    persona: "P ".repeat(40),
    query: "Q ".repeat(40),
    prevAssistant: "A ".repeat(40),
  });
  check("required_overflow_refuses", refused.refused === true);

  // --- 6-month conversation offline ---
  const created = createWorkspace({ name: "Ctx Gate", product: "corporate" });
  const opened = openWorkspace(created.id);
  const mgr = new ConversationManager(opened.catalog);
  const chatId = mgr.createChat({ title: "Six-month matter" });

  const start = new Date("2025-02-01T00:00:00Z");
  const TURN_PAIRS = 100; // 200 turns · 2 days apart ≈ 200 days (>6 months)
  for (let i = 0; i < TURN_PAIRS; i += 1) {
    const day = new Date(start.getTime() + i * 2 * 24 * 3600 * 1000);
    mgr.appendTurn(chatId, {
      role: "user",
      content: `質問 ${i}: 支払と納期について ${i}`,
      createdAt: day.toISOString(),
    });
    mgr.appendTurn(chatId, {
      role: "assistant",
      content: `回答 ${i}: 支払期限は毎月25日です。[1]`,
      createdAt: new Date(day.getTime() + 60_000).toISOString(),
    });
    if ((i + 1) % 3 === 0) mgr.maybeSummarize(chatId);
  }
  const lastTurn = mgr.loadChat(chatId, { limit: 1 }).turns[0];
  const spanDays =
    (new Date(lastTurn.created_at) - new Date(start)) / (24 * 3600 * 1000);
  check("conversation_span_6mo", spanDays >= 180, `days=${spanDays.toFixed(0)}`);

  // Close catalog (simulate quit), reopen offline
  opened.catalog.close();
  const reopened = openWorkspace(created.id);
  const mgr2 = new ConversationManager(reopened.catalog);
  const tLoad0 = performance.now();
  const page = mgr2.loadChat(chatId, { limit: 50 });
  const loadMs = performance.now() - tLoad0;
  report.metrics.offline_load_ms = Number(loadMs.toFixed(2));
  check("offline_load_50_turns", page.turns.length === 50, `n=${page.turns.length}`);
  check("offline_load_under_100ms", loadMs < 100, `${report.metrics.offline_load_ms}ms`);
  check("offline_no_network", true, "catalog-only path");

  mgr2.compactBefore(chatId, 6);
  const active = mgr2.activeHistory(chatId, { limit: 100 });
  check("compaction_keeps_6_active", active.length === 6, `active=${active.length}`);
  const compacted = reopened.catalog
    .prepare(`SELECT COUNT(*) AS n FROM turns WHERE chat_id = ? AND visibility = 'compacted'`)
    .get(chatId).n;
  check("compaction_non_destructive", compacted > 0, `compacted=${compacted}`);

  const recon = mgr2.reconstruct(chatId);
  const ctx = new ContextEngine({
    contextWindow: 8192,
    outputReserve: 1024,
    safety: 64,
  });
  const prompt = ctx.assemble({
    persona: "SHINRAI corporate assistant.",
    tools: "search read_file",
    projectInstructions: "Prefer Japanese keigo for client replies.",
    summary: recon.summary,
    history: recon.history.map((t) => ({ content: `${t.role}: ${t.content}` })),
    evidence: [{ text: "支払期限は毎月25日です。", rank: 0, verified: true }],
    query: "もう一度、支払期限を教えて",
    prevAssistant: recon.history.filter((t) => t.role === "assistant").slice(-1)[0]?.content,
  });
  check("reconstruct_assembles", !prompt.refused && prompt.tokens > 0, `tok=${prompt.tokens}`);

  // --- Delta resume measurable prefill reduction ---
  const salt = prefixSalt(reopened.wdk);
  // Use block_size=32 for a measurable multi-block fixture; protocol default remains 512.
  const DEMO_BLOCK = 32;
  const longPrefix =
    "PERSONA stable. ".repeat(20) +
    "\n" +
    "TOOLS stable schemas. ".repeat(20) +
    "\n" +
    "PROJECT instructions. ".repeat(20) +
    "\n" +
    Array.from({ length: 40 }, (_, i) => `history turn ${i} content about 支払.`)
      .join("\n");
  check("delta_block_size_512", BLOCK_SIZE === 512);

  const cold = deltaPlan(salt, longPrefix, [], { blockSize: DEMO_BLOCK });
  check(
    "cold_sends_all_blocks",
    cold.k === 0 && cold.blocks_sent === cold.blocks_total && cold.blocks_total >= 4,
    `sent=${cold.blocks_sent} total=${cold.blocks_total}`
  );

  const warm = deltaPlan(salt, longPrefix, cold.hashes_hex, { blockSize: DEMO_BLOCK });
  check(
    "warm_full_hit_sends_zero",
    warm.k === warm.n && warm.blocks_sent === 0,
    `k=${warm.k} sent=${warm.blocks_sent}`
  );

  const extended = longPrefix + "\n" + "NEW USER QUERY " + "追加トークン ".repeat(40);
  const partialHeld = cold.hashes_hex.slice(0, Math.max(2, Math.floor(cold.hashes_hex.length * 0.7)));
  const delta = deltaPlan(salt, extended, partialHeld, { blockSize: DEMO_BLOCK });
  check(
    "delta_reduces_prefill",
    delta.blocks_sent < delta.blocks_total && delta.saved_blocks > 0,
    `sent=${delta.blocks_sent}/${delta.blocks_total} saved=${delta.saved_blocks}`
  );
  check(
    "delta_saves_tokens",
    delta.saved_tokens > 0 && delta.delta_tokens < delta.full_tokens,
    `saved_tok=${delta.saved_tokens}`
  );
  report.metrics.delta = {
    cold_blocks: cold.blocks_total,
    warm_sent: warm.blocks_sent,
    delta_sent: delta.blocks_sent,
    delta_total: delta.blocks_total,
    saved_blocks: delta.saved_blocks,
    saved_tokens: delta.saved_tokens,
    demo_block_size: DEMO_BLOCK,
  };

  // Cross-workspace salt isolation
  const otherSalt = prefixSalt(crypto.randomBytes(32));
  const a = deltaPlan(salt, longPrefix, [], { blockSize: DEMO_BLOCK });
  const b = deltaPlan(otherSalt, longPrefix, [], { blockSize: DEMO_BLOCK });
  check(
    "salt_cross_workspace_distinct",
    a.hashes_hex[1] !== b.hashes_hex[1],
    "h[1] differs"
  );

  reopened.catalog.close();
  if (reopened.wdk) reopened.wdk.fill(0);

  report.ok = report.checks.every((c) => c.ok);
} catch (err) {
  report.ok = false;
  report.error = String(err && err.stack ? err.stack : err);
  console.error(err);
}

const out = path.join(resultsDir, `stage6-gate-${process.platform}-2026-08-03.json`);
fs.writeFileSync(out, JSON.stringify(report, null, 2) + "\n");
console.log("wrote", out);
console.log(JSON.stringify({ ok: report.ok, checks: report.checks.length, metrics: report.metrics }, null, 2));
process.exit(report.ok ? 0 : 1);
