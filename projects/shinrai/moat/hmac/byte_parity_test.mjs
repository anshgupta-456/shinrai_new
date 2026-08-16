/**
 * byte_parity_test.mjs — THE 18/18 HMAC MOAT BYTE-PARITY GATE
 *
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Proves the SACRED cross-language contract of the approve-then-send moat:
 * agentApprovals.ts (Node) and approvals.py (Python) emit BYTE-IDENTICAL
 * canonical JSON for every payload the string-scalar guard admits, and
 * tokens minted in either language verify in the other.
 *
 * Technique (IDENTICAL to the surviving anchor
 * save_generator_byte_parity_test.mjs): the REAL shipped agentApprovals.ts
 * source is sliced by string markers, TS annotations stripped, and eval'd —
 * binding this gate to the shipped bytes, not a drift-prone copy. The REAL
 * approvals.py runs in a python3 subprocess.
 *
 * 20 tests: 10 per-action-kind canonical-parity tests (realistic bilingual
 * payloads wrapped in the outer approval envelope) + 10 cross-cutting tests
 * (key-order insensitivity, unicode, escapes, -0 normalization, cross-signed
 * token verification both directions, tamper rejection, guard rejection,
 * lone-surrogate fail-closed rejection, and expires_at verifier parity).
 *
 * Regression tests (i) and (j) lock in the two divergences fixed after the
 * rebuild: (i) an unpaired UTF-16 surrogate in a string value OR object key —
 * Node used to lossily mint (U+FFFD) while Python RAISED UnicodeEncodeError —
 * is now REJECTED fail-closed by BOTH guards; (j) the expires_at verifier —
 * Node Date.parse and Python datetime.fromisoformat used to accept DIFFERENT
 * non-canonical date strings (bidirectionally) — now both use one strict
 * deterministic parser and agree on every form (timezone REQUIRED).
 *
 * Run:  node byte_parity_test.mjs   (python3 must be on PATH; run from
 *       moat/hmac/, sibling to agentApprovals.ts + approvals.py)
 */
import { readFileSync } from "node:fs";
import { spawnSync } from "node:child_process";
import { fileURLToPath } from "node:url";
import path from "node:path";
import { createHmac, timingSafeEqual } from "node:crypto";

const HERE = path.dirname(fileURLToPath(import.meta.url));
const TS_PATH = path.join(HERE, "agentApprovals.ts");
const PY_PATH = path.join(HERE, "approvals.py");
const SECRET = "shinrai-moat-rebuild-parity-secret-2026";

let pass = 0;
let fail = 0;
const log = (mark, msg) => {
  console.log(`[${mark}] ${msg}`);
  if (mark === "PASS") pass += 1;
  else if (mark === "FAIL") fail += 1;
};

// ── Load the REAL functions from the shipped agentApprovals.ts source ────
function sliceFn(src, startMarker, endMarker) {
  const i = src.indexOf(startMarker);
  if (i < 0) throw new Error(`marker not found: ${startMarker}`);
  const j = src.indexOf(endMarker, i);
  if (j < 0) throw new Error(`end marker not found after: ${startMarker}`);
  return src.slice(i, j + endMarker.length);
}

// Normalize CRLF (Windows checkout) so LF slice markers match shipped source.
const tsSrc = readFileSync(TS_PATH, "utf8").replace(/\r\n/g, "\n");

const kindsSrc = sliceFn(tsSrc, "export const APPROVAL_ACTION_KINDS", '"exam_publish",\n];');
const classSrc = sliceFn(
  tsSrc,
  "export class NonStringScalarPayload",
  'this.name = "NonStringScalarPayload";\n    }\n}',
);
const guardSrc = sliceFn(tsSrc, "export function assertStringScalarPayload(", "    );\n}");
const canonicalSrc = sliceFn(
  tsSrc,
  "function canonicalJson(value: unknown): string {",
  '    return "null";\n}',
);
const signSrc = sliceFn(
  tsSrc,
  "export function signApprovalToken(",
  'return b64Payload + "." + b64Sig;\n}',
);
const verifySrc = sliceFn(
  tsSrc,
  "export function verifyApprovalToken(",
  "return { ok: true, payload: parsed };\n}",
);

function stripTs(s) {
  return s
    .replaceAll("export function", "function")
    .replaceAll("export const", "const")
    .replaceAll("export class", "class")
    .replaceAll(": readonly ApprovalActionKind[]", "")
    .replaceAll(" as readonly string[]", "")
    .replaceAll(" as Record<string, unknown>", "")
    .replaceAll("(message: string)", "(message)")
    .replaceAll("(value: unknown): string {", "(value) {")
    .replaceAll("(value: unknown): void {", "(value) {")
    .replaceAll("(payload: Record<string, unknown>, secret: string): string {", "(payload, secret) {")
    .replaceAll(
      "(token: string, secret: string): { ok: boolean; payload?: Record<string, unknown> } {",
      "(token, secret) {",
    );
}

const evalSrc = `
${stripTs(kindsSrc)}
${stripTs(classSrc)}
${stripTs(guardSrc)}
${stripTs(canonicalSrc)}
${stripTs(signSrc)}
${stripTs(verifySrc)}
return { APPROVAL_ACTION_KINDS, NonStringScalarPayload, assertStringScalarPayload, canonicalJson, signApprovalToken, verifyApprovalToken };
`;

let APPROVAL_ACTION_KINDS,
  NonStringScalarPayload,
  assertStringScalarPayload,
  canonicalJson,
  signApprovalToken,
  verifyApprovalToken;
try {
  // eslint-disable-next-line no-new-func
  ({
    APPROVAL_ACTION_KINDS,
    NonStringScalarPayload,
    assertStringScalarPayload,
    canonicalJson,
    signApprovalToken,
    verifyApprovalToken,
  } = new Function("createHmac", "timingSafeEqual", evalSrc)(createHmac, timingSafeEqual));
} catch (e) {
  log("FAIL", `could not load functions from agentApprovals.ts: ${e.message}`);
  console.log(`\n${pass}/18 passed (load failure)`);
  process.exit(1);
}

// ── Python helpers via subprocess (the REAL approvals.py) ────────────────
const PY_PRELUDE = `
import sys, importlib.util
spec = importlib.util.spec_from_file_location("approvals", sys.argv[1])
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
import json
`;

function runPy(script, args, asBuffer) {
  const r = spawnSync("python3", ["-c", script, PY_PATH, ...args], {
    encoding: asBuffer ? "buffer" : "utf8",
    // The child writes UTF-8 (the unicode-heavy parity cases are the whole
    // point). Without this it inherits the console codec — cp1252 on Windows —
    // and `sys.stdout.write` dies with UnicodeEncodeError, which surfaced as
    // "python3 failed: status=1" and stopped the gate at 15/20. Affects only
    // how the subprocess emits text; no signing or canonicalization changes.
    env: { ...process.env, PYTHONIOENCODING: "utf-8", PYTHONUTF8: "1" },
  });
  if (r.status !== 0) {
    throw new Error(
      `python3 failed: status=${r.status} stderr=${(r.stderr || "").toString().slice(0, 300)}`,
    );
  }
  return r.stdout;
}

/** canonical_json bytes for a RAW JSON text (lets us hand Python -0.0). */
function pyCanonicalText(jsonText) {
  return runPy(
    PY_PRELUDE +
      `payload = json.loads(sys.argv[2])
sys.stdout.buffer.write(mod.canonical_json(payload).encode("utf-8"))
`,
    [jsonText],
    true,
  );
}

function pyGuard(payload) {
  return runPy(
    PY_PRELUDE +
      `payload = json.loads(sys.argv[2])
try:
    mod._assert_string_scalar_payload(payload)
    sys.stdout.write("ACCEPT")
except mod.NonStringScalarPayload:
    sys.stdout.write("REJECT")
`,
    [JSON.stringify(payload)],
  ).trim();
}

function pySign(payload, secret) {
  return runPy(
    PY_PRELUDE +
      `payload = json.loads(sys.argv[2])
try:
    sys.stdout.write("TOKEN:" + mod.sign_approval_token(payload, sys.argv[3]))
except mod.NonStringScalarPayload:
    sys.stdout.write("REJECT")
`,
    [JSON.stringify(payload), secret],
  ).trim();
}

function pyVerify(token, secret) {
  return runPy(
    PY_PRELUDE +
      `res = mod.verify_approval_token(sys.argv[2], sys.argv[3])
if res is None:
    sys.stdout.write("REJECT")
else:
    sys.stdout.write("OK:" + json.dumps(res, ensure_ascii=False, sort_keys=True, separators=(",", ":")))
`,
    [token, secret],
  );
}

// ── Envelopes ────────────────────────────────────────────────────────────
// Canonical-parity wrap: integer ms timestamps in the OUTER envelope (the
// real mint path guards only the action_payload — identical to the anchor).
function wrap(kind, ap) {
  return {
    action_kind: kind,
    action_payload: ap,
    tenant_id: "00000000-0000-0000-0000-000000000001",
    issued_at: 1748800000000,
    expires_at: 1748803600000,
    nonce: "a1b2c3d4e5f60718293a4b5c6d7e8f90",
  };
}

// Sign-path wrap: signApprovalToken guards the FULL payload it is given, so
// the envelope here is all-string with ISO-8601 timestamps (verify requires
// expires_at as a non-past ISO-8601 string).
function wrapIso(kind, ap) {
  return {
    action_kind: kind,
    action_payload: ap,
    tenant_id: "00000000-0000-0000-0000-000000000001",
    issued_at: new Date().toISOString(),
    expires_at: new Date(Date.now() + 3600 * 1000).toISOString(),
    nonce: "f00dfacecafef00ddeadbeef00112233",
  };
}

// Guard-accept both sides + canonical bytes identical for wrap(kind, ap).
function assertParity(label, kind, ap) {
  let nodeAccepts = true;
  try {
    assertStringScalarPayload(ap);
  } catch {
    nodeAccepts = false;
  }
  const pyVerdict = pyGuard(ap);
  if (!nodeAccepts || pyVerdict !== "ACCEPT") {
    log("FAIL", `${label}: guard should ACCEPT but node=${nodeAccepts} py=${pyVerdict}`);
    return false;
  }
  const payload = wrap(kind, ap);
  const nodeBytes = Buffer.from(canonicalJson(payload), "utf8");
  const pyBytes = pyCanonicalText(JSON.stringify(payload));
  const identical = nodeBytes.length === pyBytes.length && nodeBytes.equals(pyBytes);
  log(
    identical ? "PASS" : "FAIL",
    `${label.padEnd(38)} node=${nodeBytes.length}B py=${pyBytes.length}B ${identical ? "IDENTICAL" : "DRIFT"}`,
  );
  return identical;
}

// ═════════════════════════════════════════════════════════════════════════
console.log("=== PER-ACTION-KIND CANONICAL BYTE PARITY (10) ===");

assertParity("email_send_reply_draft", "email_send_reply_draft", {
  thread_id: "corp-0042",
  to: ["sato.taro@sato-shoji.co.jp"],
  cc: ["legal@shinrai.example"],
  subject: "Re: 基本契約書のドラフト確認のお願い",
  body: "佐藤様\n\nお世話になっております。\n添付の第3条（知的財産権）をご確認ください。\nどうぞよろしくお願いいたします。",
  in_reply_to: "<20260609.1234@sato-shoji.co.jp>",
});

assertParity("email_send_new_draft", "email_send_new_draft", {
  to: ["mori.nao@example.co.jp", "tanaka@example.co.jp"],
  subject: "Q2 取締役会の議事録ドラフト",
  body: "森様、田中様\n\nQ2取締役会（6月26日）の議事録ドラフトを共有します。",
  attachments: [{ name: "minutes_2026Q2.md", path: "vault/minutes/2026Q2.md" }],
});

assertParity("calendar_create_event", "calendar_create_event", {
  title: "サトウ商事 — 契約レビュー会議",
  start: "2026-06-26T10:00:00+09:00",
  end: "2026-06-26T11:00:00+09:00",
  location: "会議室A / Zoom",
  attendees: ["sato.taro@sato-shoji.co.jp", "kunio.goto@ideabox-it.com"],
  description: "APPI 条項（越境移転）最終確認 ✔",
});

assertParity("calendar_update_event", "calendar_update_event", {
  event_id: "evt-2026-0626-board",
  patch: {
    start: "2026-06-26T14:00:00+09:00",
    end: "2026-06-26T15:00:00+09:00",
    note: "先方都合により午後へ変更",
  },
});

assertParity("task_create", "task_create", {
  title: "ベンダー移転登録簿の更新",
  due: "2026-06-15",
  assignee: "legal@shinrai.example",
  notes: "Acme Japan のベンダーレビュー（APPI 2026）に基づく更新。",
  labels: ["APPI", "コンプライアンス"],
});

assertParity("task_update", "task_update", {
  task_id: "task-0815",
  patch: { status: "done", note: "登録簿を更新済み — 法務確認済 ✓" },
});

assertParity("meeting_minutes_writeback", "meeting_minutes_writeback", {
  meeting_id: "mtg-2026-0609-vendor",
  minutes_md: "# ベンダーレビュー定例\n\n- 決定: 移転登録簿を6/15までに更新\n- 担当: 法務",
  attendees: ["森 奈央", "佐藤 太郎"],
  decisions: ["登録簿更新", "次回 7/1"],
});

// vault_put mirrors the FROZEN shape — incl. the boolean dual_write leaf the
// guard admits (booleans serialize identically in both languages).
assertParity("vault_put", "vault_put", {
  path: "agent_saves/2026-06-10/appi_summary.md",
  body: '# APPI 越境移転メモ\n\n"同意" または SCC 相当措置が必要。',
  frontmatter: {
    kind: "agent_save",
    title: "APPI 越境移転メモ",
    collection: "agent_saves/2026-06-10",
  },
  dual_write: false,
});

assertParity("grading_commit", "grading_commit", {
  submission_id: "sub-2026-pe-117",
  student_id: "st-0042",
  rubric: { q1: "8/10", q2: "9/10", comment: "論旨明快。第2問は根拠を補強。" },
  grade: "A-",
  feedback: "全体として優秀です。引用の形式に注意してください。",
});

assertParity("exam_publish", "exam_publish", {
  exam_id: "exam-2026-jp-history-midterm",
  title: "日本史 中間試験（2026年度）",
  sections: [
    { name: "選択問題", count: "20" },
    { name: "記述問題", count: "3" },
  ],
  publish_at: "2026-06-20T09:00:00+09:00",
  notes: "公開後の編集は承認が必要です。",
});

// ═════════════════════════════════════════════════════════════════════════
console.log("\n=== CROSS-CUTTING (10) ===");

// (a) key-insertion-order insensitivity
{
  const inOrder = { alpha: "1", beta: "2", gamma: { x: "えっくす", y: "わい" }, list: ["a", "b"] };
  const reordered = { list: ["a", "b"], gamma: { y: "わい", x: "えっくす" }, beta: "2", alpha: "1" };
  const n1 = canonicalJson(inOrder);
  const n2 = canonicalJson(reordered);
  const py = pyCanonicalText(JSON.stringify(reordered)).toString("utf8");
  const ok = n1 === n2 && n1 === py;
  log(ok ? "PASS" : "FAIL", `(a) key-insertion-order insensitive (node==node-reordered==py: ${ok})`);
}

// (b) unicode-heavy parity — CJK + emoji + combining chars, RAW passthrough,
//     no normalization, and astral-vs-BMP key sort by CODE POINT.
{
  const payload = {
    cjk: "信頼 — スリスティバース合同会社",
    emoji: "🎌👍🏽🤖✨",
    combining: "が / é vs é",
    "キー漢字": "value",
    "￡": "fullwidth pound key (U+FFE1)",
    "😀": "astral key (U+1F600)",
  };
  const nodeStr = canonicalJson(payload);
  const nodeBytes = Buffer.from(nodeStr, "utf8");
  const pyBytes = pyCanonicalText(JSON.stringify(payload));
  const identical = nodeBytes.equals(pyBytes);
  const rawPassthrough =
    nodeStr.includes("が") &&
    nodeStr.includes("é") &&
    nodeStr.includes("é") &&
    !nodeStr.includes("\\u");
  const codePointSort =
    nodeStr.indexOf('"￡"') !== -1 && nodeStr.indexOf('"￡"') < nodeStr.indexOf('"😀"');
  const ok = identical && rawPassthrough && codePointSort;
  log(
    ok ? "PASS" : "FAIL",
    `(b) unicode-heavy parity (identical=${identical} raw=${rawPassthrough} codePointKeySort=${codePointSort})`,
  );
}

// (c) escape-char parity — quotes, backslashes, newlines, tabs, controls.
{
  const payload = {
    quotes: 'She said: "approve & send" — \'quoted\'',
    backslashes: "C:\\Users\\shivashish\\path\\to\\file",
    newlines: "line1\nline2\r\nline3",
    tabs: "col1\tcol2\tcol3",
    controls: "\\u0000\\u0001\\b\\u000b\\f\\u001f",
    mixed: '改行→\n タブ→\t 引用→" バックスラッシュ→\\',
  };
  const nodeBytes = Buffer.from(canonicalJson(payload), "utf8");
  const pyBytes = pyCanonicalText(JSON.stringify(payload));
  const ok = nodeBytes.equals(pyBytes);
  log(ok ? "PASS" : "FAIL", `(c) escape-char parity node=${nodeBytes.length}B py=${pyBytes.length}B`);
}

// (d) -0 normalization parity — Node sees JS -0; Python is handed RAW JSON
//     text carrying -0.0 (float) and -0 (int). Both must emit plain 0.
{
  const nodeStr = canonicalJson({ fzero: -0, izero: -0, nested: { arr: [-0, "x"] } });
  const pyBytes = pyCanonicalText('{"fzero":-0.0,"izero":-0,"nested":{"arr":[-0.0,"x"]}}');
  const expected = '{"fzero":0,"izero":0,"nested":{"arr":[0,"x"]}}';
  const ok = nodeStr === expected && pyBytes.toString("utf8") === expected;
  log(ok ? "PASS" : "FAIL", `(d) -0 normalization parity (both emit ${expected})`);
}

// (e) Python-signed token verifies in Node
{
  const payload = wrapIso("task_create", {
    title: "佐藤商事フォローアップ",
    notes: "APPI 条項確認 ✔",
    labels: ["legal", "顧客"],
  });
  let ok = false;
  let detail = "";
  const out = pySign(payload, SECRET);
  if (!out.startsWith("TOKEN:")) {
    detail = `python sign did not mint: ${out}`;
  } else {
    const res = verifyApprovalToken(out.slice(6), SECRET);
    ok = res.ok === true && !!res.payload && canonicalJson(res.payload) === canonicalJson(payload);
    detail = `ok=${res.ok} payloadCanonicalIdentical=${ok}`;
  }
  log(ok ? "PASS" : "FAIL", `(e) Python-signed token verifies in Node (${detail})`);
}

// (f) Node-signed token verifies in Python
{
  const payload = wrapIso("calendar_create_event", {
    title: "契約レビュー（最終）",
    start: "2026-06-26T10:00:00+09:00",
    end: "2026-06-26T11:00:00+09:00",
    attendees: ["sato.taro@sato-shoji.co.jp"],
  });
  const token = signApprovalToken(payload, SECRET);
  const out = pyVerify(token, SECRET);
  const ok = out.startsWith("OK:") && out.slice(3) === canonicalJson(payload);
  log(ok ? "PASS" : "FAIL", `(f) Node-signed token verifies in Python (${out.slice(0, 24)}...)`);
}

// (g) tampered payload rejected BOTH sides
{
  const payload = wrapIso("email_send_new_draft", {
    to: ["sato.taro@sato-shoji.co.jp"],
    subject: "ご確認のお願い",
    body: "本文です。",
  });
  const token = signApprovalToken(payload, SECRET);
  const dot = token.indexOf(".");
  const p64 = token.slice(0, dot);
  const s64 = token.slice(dot + 1);
  const tampered = (p64[0] === "A" ? "B" : "A") + p64.slice(1) + "." + s64;
  const nodeRejects = verifyApprovalToken(tampered, SECRET).ok === false;
  const pyRejects = pyVerify(tampered, SECRET) === "REJECT";
  const untouchedOk = verifyApprovalToken(token, SECRET).ok === true;
  const ok = tampered !== token && nodeRejects && pyRejects && untouchedOk;
  log(
    ok ? "PASS" : "FAIL",
    `(g) tampered payload rejected both sides (node=${nodeRejects} py=${pyRejects} control=${untouchedOk})`,
  );
}

// (h) non-string leaf rejected BOTH sides before signing (number AND null)
{
  const numericLeaf = wrapIso("task_create", { title: "ok", source_count: 2 });
  const nullLeaf = wrapIso("task_create", { title: "ok", note: null });
  let nodeNum = false;
  try {
    signApprovalToken(numericLeaf, SECRET);
  } catch (e) {
    nodeNum = e instanceof NonStringScalarPayload;
  }
  let nodeNull = false;
  try {
    signApprovalToken(nullLeaf, SECRET);
  } catch (e) {
    nodeNull = e instanceof NonStringScalarPayload;
  }
  const pyNum = pySign(numericLeaf, SECRET) === "REJECT";
  const pyNull = pySign(nullLeaf, SECRET) === "REJECT";
  const ok = nodeNum && nodeNull && pyNum && pyNull;
  log(
    ok ? "PASS" : "FAIL",
    `(h) non-string leaf rejected before signing (node num/null=${nodeNum}/${nodeNull} py num/null=${pyNum}/${pyNull})`,
  );
}

// (i) lone/unpaired UTF-16 surrogate REJECTED fail-closed BOTH sides (value
//     AND object key). Regression: Node lossily minted a U+FFFD token while
//     Python's canonical_json(...).encode("utf-8") RAISED UnicodeEncodeError —
//     an inconsistent (non-fail-closed) divergence. A valid astral PAIR
//     (emoji) must still be admitted (no over-rejection).
{
  const loneValue = wrapIso("task_create", { title: "follow up \ud867" }); // lone high surrogate value
  const loneKey = wrapIso("task_create", { title: "ok", ["k\udd1e"]: "v" }); // lone low surrogate key
  const validAstral = wrapIso("task_create", { title: "valid 😀👍🏽🎌 pairs", ["鍵😀"]: "v" });
  const nodeRejects = (p) => {
    try {
      signApprovalToken(p, SECRET);
      return false;
    } catch (e) {
      return e instanceof NonStringScalarPayload;
    }
  };
  const nodeVal = nodeRejects(loneValue);
  const nodeKey = nodeRejects(loneKey);
  const pyVal = pySign(loneValue, SECRET) === "REJECT";
  const pyKey = pySign(loneKey, SECRET) === "REJECT";
  let nodeAstralOk = true;
  try {
    signApprovalToken(validAstral, SECRET);
  } catch {
    nodeAstralOk = false;
  }
  const pyAstralOk = pySign(validAstral, SECRET).startsWith("TOKEN:");
  const ok = nodeVal && nodeKey && pyVal && pyKey && nodeAstralOk && pyAstralOk;
  log(
    ok ? "PASS" : "FAIL",
    `(i) lone-surrogate value/key rejected both sides (node v/k=${nodeVal}/${nodeKey} py v/k=${pyVal}/${pyKey}) valid-astral kept (node=${nodeAstralOk} py=${pyAstralOk})`,
  );
}

// (j) expires_at verifier PARITY — non-canonical forms rejected by BOTH,
//     canonical accepted by BOTH. Regression: Node Date.parse and Python
//     datetime.fromisoformat accepted DIFFERENT non-canonical date strings
//     (bidirectionally). Both now use one strict deterministic parser; a
//     missing timezone is rejected (no naive local-vs-UTC ambiguity).
{
  const mintExpires = (ea) =>
    signApprovalToken(
      { action_kind: "task_create", expires_at: ea, nonce: "n", tenant_id: "t", title: "x" },
      SECRET,
    );
  const nonCanonical = [
    "2099/12/31",
    "December 31, 2099",
    "2099-12",
    "2099-12-31t23:59:59z",
    "2099-12-31T23:59:59+0900",
    "2099-12-31X23:59:59",
    "2099-12-31_23:59:59",
    "2099-12-31 23:59:59",
    "2099-12-31T23:59:59", // no timezone: ambiguous — rejected now
    "2099-13-01T00:00:00Z", // invalid month
  ];
  let agree = true;
  const mism = [];
  for (const ea of nonCanonical) {
    const tok = mintExpires(ea);
    const n = verifyApprovalToken(tok, SECRET).ok === true;
    const p = pyVerify(tok, SECRET).startsWith("OK");
    if (n !== p || n !== false) {
      agree = false;
      mism.push(`${ea}[n=${n},p=${p}]`);
    }
  }
  const okIso = new Date(Date.now() + 3600 * 1000).toISOString();
  const okTok = mintExpires(okIso);
  const canonOk =
    verifyApprovalToken(okTok, SECRET).ok === true && pyVerify(okTok, SECRET).startsWith("OK");
  const ok = agree && canonOk;
  log(
    ok ? "PASS" : "FAIL",
    `(j) expires_at verifier parity (${nonCanonical.length} non-canonical both-REJECT=${agree} canonical both-ACCEPT=${canonOk}${mism.length ? " mism:" + mism.join("|") : ""})`,
  );
}

// ═════════════════════════════════════════════════════════════════════════
console.log(`\n${pass}/20 passed${fail ? ` (${fail} failed)` : ""}`);
process.exit(fail || pass !== 20 ? 1 : 0);
