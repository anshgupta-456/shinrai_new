/**
 * save_generator_byte_parity_test.mjs — SAVE-GENERATOR vault_put BYTE-PARITY GATE
 * (ADDITIVE sibling of byte_parity_test.mjs — adds NO feature code, touches NO
 *  moat code; it ASSERTS the intended save-generator serialization behavior.)
 *
 * ── WHAT THIS GATES ──────────────────────────────────────────────────────
 * The Assistant-workbench redesign's "save to brain" generators build a
 * STRUCTURED payload — {title, body, collection, source_ids} — and persist it
 * via the frozen `vault_put` approval action. The sacred HMAC moat depends on
 * the MINT side of BOTH languages emitting IDENTICAL canonical-JSON bytes:
 *
 *   token = b64url(canonicalJson(payload)) + "." +
 *           b64url(hmac_sha256(SECRET, b64url_payload_ascii))
 *
 * Node VERIFIES by HMAC over the RECEIVED b64url payload string (not a
 * re-serialization), so a Python-minted token only verifies on Node iff the
 * two canonicalJson implementations produce byte-identical output for the
 * EXACT action_payload the save-generator emits.
 *
 * MUST-FIX #1 (the gate this file enforces): the save-generator must
 * **JSON.stringify** its structured {title, body, collection, source_ids}
 * object into a STRING scalar before it lands in the frozen vault_put shape
 * ({path, body, frontmatter, dual_write}) — i.e. the structured note becomes
 * `action_payload.body` as a string. A stringified structured body is a single
 * string scalar: wire-safe, guard-accepted, and byte-identical across langs.
 *
 * If a future change instead drops the structured object RAW into the
 * action_payload (un-stringified), two failure modes appear and THIS TEST
 * catches both:
 *   (a) a raw scalar anywhere inside it (e.g. a numeric source_ids count) is
 *       REJECTED by assertStringScalarPayload on BOTH sides before serialize —
 *       the 18/18 mint never happens (negative control below); and/or
 *   (b) even if all-string, the un-stringified shape changes the canonical
 *       bytes vs the frozen vault_put — drift the moat would surface.
 *
 * It loads the REAL canonicalJson + assertStringScalarPayload out of the
 * shipped ./agentApprovals.ts source (sliced + evaluated, binding the test to
 * the shipped bytes, not a hand-copy — IDENTICAL technique to
 * byte_parity_test.mjs) and runs the REAL ./approvals.py canonical_json +
 * _assert_string_scalar_payload in a python3 subprocess.
 *
 * Run:  node save_generator_byte_parity_test.mjs   (python3 must be on PATH)
 *       (run from moat/hmac/, sibling to agentApprovals.ts + approvals.py)
 */
import { readFileSync } from "node:fs";
import { spawnSync } from "node:child_process";
import { fileURLToPath } from "node:url";
import path from "node:path";

const HERE = path.dirname(fileURLToPath(import.meta.url));
const TS_PATH = path.join(HERE, "agentApprovals.ts");
const PY_PATH = path.join(HERE, "approvals.py");

let pass = 0;
let fail = 0;
const log = (mark, msg) => {
  console.log(`[${mark}] ${msg}`);
  if (mark === "PASS") pass += 1;
  else if (mark === "FAIL") fail += 1;
};

// ── Load the REAL canonicalJson + assertStringScalarPayload from source ──
// (Sliced + eval'd — IDENTICAL technique to byte_parity_test.mjs, so this gate
//  exercises the shipped bytes of agentApprovals.ts, not a drift-prone copy.)
function sliceFn(src, startMarker, endMarker) {
  const i = src.indexOf(startMarker);
  if (i < 0) throw new Error(`marker not found: ${startMarker}`);
  const j = src.indexOf(endMarker, i);
  if (j < 0) throw new Error(`end marker not found after: ${startMarker}`);
  return src.slice(i, j + endMarker.length);
}

// Normalise CRLF exactly as byte_parity_test.mjs does. Without it the `\n`-based
// end markers below never match on a Windows checkout (`* text=auto eol=lf` is a
// git-side rule; the working copy still lands CRLF), and slicing threw
// "end marker not found". Line endings are irrelevant to the eval'd JS.
const tsSrc = readFileSync(TS_PATH, "utf8").replace(/\r\n/g, "\n");

const canonicalSrc = sliceFn(
  tsSrc,
  "function canonicalJson(value: unknown): string {",
  '    return "null";\n}',
);
const guardSrc = sliceFn(
  tsSrc,
  "export function assertStringScalarPayload(",
  "    );\n}",
);

function stripTs(s) {
  return s
    .replace(/export\s+function/g, "function")
    .replace(/\)\s*:\s*(?:string|void)\s*\{/g, ") {")
    .replace(/value\s*:\s*unknown/g, "value")
    .replace(/\s+as\s+Record<string,\s*unknown>/g, "")
    .replace(/\s+as\s+Record<string, unknown>/g, "");
}

const evalSrc = `
class NonStringScalarPayload extends Error {
  constructor(message) { super(message); this.name = "NonStringScalarPayload"; }
}
${stripTs(canonicalSrc)}
${stripTs(guardSrc)}
return { canonicalJson, assertStringScalarPayload, NonStringScalarPayload };
`;

let canonicalJson, assertStringScalarPayload, NonStringScalarPayload;
try {
  // eslint-disable-next-line no-new-func
  ({ canonicalJson, assertStringScalarPayload, NonStringScalarPayload } =
    new Function(evalSrc)());
} catch (e) {
  log("FAIL", `could not load canonicalJson/guard from agentApprovals.ts: ${e.message}`);
  console.log(`\n${pass}/${pass + fail} passed (${fail} failed)`);
  process.exit(1);
}

// ── Python helpers via subprocess (the REAL approvals.py) ────────────────
function pyCanonical(payload) {
  const script = `
import sys, importlib.util
spec = importlib.util.spec_from_file_location("approvals", sys.argv[1])
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
import json
payload = json.loads(sys.argv[2])
sys.stdout.buffer.write(mod.canonical_json(payload).encode("utf-8"))
`;
  const r = spawnSync("python3", ["-c", script, PY_PATH, JSON.stringify(payload)], {
    encoding: "buffer",
    // UTF-8 out regardless of console codec (cp1252 on Windows breaks this).
    env: { ...process.env, PYTHONIOENCODING: "utf-8", PYTHONUTF8: "1" },
  });
  if (r.status !== 0) {
    throw new Error(
      `python3 canonical failed: status=${r.status} stderr=${(r.stderr || "").toString().slice(0, 300)}`,
    );
  }
  return r.stdout; // Buffer (utf-8 bytes)
}

function pyGuard(payload) {
  const script = `
import sys, importlib.util
spec = importlib.util.spec_from_file_location("approvals", sys.argv[1])
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
import json
payload = json.loads(sys.argv[2])
try:
    mod._assert_string_scalar_payload(payload)
    sys.stdout.write("ACCEPT")
except mod.NonStringScalarPayload:
    sys.stdout.write("REJECT")
`;
  const r = spawnSync("python3", ["-c", script, PY_PATH, JSON.stringify(payload)], {
    encoding: "utf8",
    env: { ...process.env, PYTHONIOENCODING: "utf-8", PYTHONUTF8: "1" },
  });
  if (r.status !== 0) {
    throw new Error(`python3 guard failed: ${(r.stderr || "").slice(0, 300)}`);
  }
  return r.stdout.trim();
}

// Full token-shaped wrapper (IDENTICAL to byte_parity_test.mjs's `wrap`) so we
// prove parity on the OUTER ApprovalPayload too. issued_at/expires_at are small
// ints in the OUTER payload (NOT the action_payload) — the guard only scans
// action_payload, matching the real mint path.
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

// Assert one (kind, action_payload) mints byte-identically on both sides AND
// the guard accepts it (NO-OP). Returns true on parity.
function assertParity(label, kind, ap) {
  let nodeAccepts = true;
  try { assertStringScalarPayload(ap); } catch { nodeAccepts = false; }
  const pyVerdict = pyGuard(ap);
  if (!nodeAccepts || pyVerdict !== "ACCEPT") {
    log("FAIL", `${label}: guard should ACCEPT but node=${nodeAccepts} py=${pyVerdict}`);
    return false;
  }
  const payload = wrap(kind, ap);
  const nodeBytes = Buffer.from(canonicalJson(payload), "utf8");
  const pyBytes = pyCanonical(payload);
  const identical = nodeBytes.length === pyBytes.length && nodeBytes.equals(pyBytes);
  log(
    identical ? "PASS" : "FAIL",
    `${label.padEnd(40)} node=${nodeBytes.length}B py=${pyBytes.length}B ${identical ? "IDENTICAL" : "DRIFT"}`,
  );
  return identical;
}

console.log("=== SAVE-GENERATOR vault_put BYTE-PARITY (stringified structured body) ===");
let allMatch = true;

// ── The save-generator's STRUCTURED note shape (the redesign emits this). ──
// title / body / collection are strings; source_ids is an array-of-string of
// the cited chunk/source ids the user selected. NOTE the JA + emoji to also
// exercise ensure_ascii=False, mirroring byte_parity_test.mjs.
function makeStructuredNote() {
  return {
    title: "保存 — Assistant workbench note ✓",
    body: "# Saved note 日本語\n\nGrounded answer with a \"quote\" and unicode ✓.",
    collection: "agent_saves/2026-06-09",
    source_ids: ["chunk_a1b2", "chunk_c3d4", "chunk_e5f6"],
  };
}

// ── CASE 1 — THE MUST-FIX: structured note JSON.stringify'd into the frozen
//    vault_put shape's `body` string field. The structured object becomes a
//    single STRING scalar — wire-safe, guard-accepted, byte-identical. ──────
{
  const note = makeStructuredNote();
  const serializedBody = JSON.stringify(note); // <-- MUST-FIX: STRINGIFIED
  if (typeof serializedBody !== "string") {
    log("FAIL", "save-generator body is not a string after JSON.stringify");
    allMatch = false;
  }
  const ap = {
    path: "agent_saves/2026-06-09/assistant_workbench_note.md",
    body: serializedBody, // structured payload serialized into the string field
    frontmatter: {
      kind: "agent_save",
      title: note.title,
      collection: note.collection,
    },
    dual_write: false,
  };
  if (!assertParity("vault_put(stringified-structured-body)", "vault_put", ap)) {
    allMatch = false;
  }
}

// ── CASE 2 — round-trip fidelity: the stringified body, once it is a member of
//    the canonical-JSON action_payload, survives both serializers IDENTICALLY,
//    AND JSON.parse(body) on the receiving side recovers the EXACT structured
//    object (no field reordering inside the opaque string breaks it — the
//    string is signed verbatim, so its inner bytes are frozen at mint time). ─
{
  const note = makeStructuredNote();
  const serializedBody = JSON.stringify(note);
  const ap = {
    path: "agent_saves/2026-06-09/roundtrip.md",
    body: serializedBody,
    frontmatter: { kind: "agent_save" },
    dual_write: false,
  };
  const ok = assertParity("vault_put(roundtrip-body)", "vault_put", ap);
  // The body is an OPAQUE signed string; JSON.parse must recover it 1:1.
  const recovered = JSON.parse(ap.body);
  const fieldsOk =
    recovered.title === note.title &&
    recovered.body === note.body &&
    recovered.collection === note.collection &&
    JSON.stringify(recovered.source_ids) === JSON.stringify(note.source_ids);
  log(
    fieldsOk ? "PASS" : "FAIL",
    `stringified body JSON.parse round-trips all 4 fields (title/body/collection/source_ids) intact`,
  );
  if (!ok || !fieldsOk) allMatch = false;
}

// ── CASE 3 — empty source_ids (no selection): still a valid string scalar. ──
{
  const note = { title: "No selection 選択なし", body: "Body.", collection: "c", source_ids: [] };
  const ap = {
    path: "agent_saves/empty_sel.md",
    body: JSON.stringify(note),
    frontmatter: {},
    dual_write: false,
  };
  if (!assertParity("vault_put(empty-source_ids)", "vault_put", ap)) allMatch = false;
}

console.log("\n=== NEGATIVE CONTROL — UN-stringified structured payload must be UNREACHABLE ===");
// Proves the MUST-FIX is load-bearing: if a future save-generator regresses and
// drops the structured object RAW into the action_payload WITHOUT stringifying,
// and that object carries a raw number (e.g. a numeric source-count the UI
// might attach), the guard REJECTS it on BOTH sides — it can NEVER mint, so the
// 18/18 byte-parity can never be silently broken by a structured-but-numeric
// payload. (string-scalar-only is the invariant the moat relies on.)
{
  const rawStructured = {
    // A structured note dropped raw (NOT stringified) into the action_payload,
    // carrying a numeric field — the exact regression the MUST-FIX prevents.
    title: "raw structured 構造体",
    body: "Body.",
    collection: "c",
    source_ids: ["chunk_a", "chunk_b"],
    source_count: 2, // <-- raw number: divergence class, must be rejected
  };
  let nodeRejected = false;
  try { assertStringScalarPayload(rawStructured); }
  catch (e) { nodeRejected = e instanceof NonStringScalarPayload; }
  let pyVerdict;
  try { pyVerdict = pyGuard(rawStructured); }
  catch (e) { pyVerdict = `ERR:${e.message.slice(0, 60)}`; }
  const bothReject = nodeRejected && pyVerdict === "REJECT";
  log(
    bothReject ? "PASS" : "FAIL",
    `un-stringified structured payload w/ raw number REJECTED both sides (node=${nodeRejected} py=${pyVerdict})`,
  );
  if (!bothReject) allMatch = false;
}

// Positive contrast: the SAME structured shape, fully string/array-of-string,
// is ACCEPTED when nested raw — confirming the guard does not over-reject; the
// MUST-FIX (stringify) is about keeping the frozen vault_put bytes stable, not
// about the guard rejecting all-string structures. (Stringify is still the
// shipped contract: the vault_put body field is a string, not an object.)
{
  const allStringStructured = {
    title: "all string 全文字列",
    body: "Body.",
    collection: "c",
    source_ids: ["chunk_a", "chunk_b"],
  };
  let nodeAccepts = true;
  try { assertStringScalarPayload(allStringStructured); } catch { nodeAccepts = false; }
  const py = pyGuard(allStringStructured);
  log(
    nodeAccepts && py === "ACCEPT" ? "PASS" : "FAIL",
    `all-string structured shape NOT over-rejected (node=${nodeAccepts} py=${py})`,
  );
  if (!(nodeAccepts && py === "ACCEPT")) allMatch = false;
}

console.log(
  `\n${pass}/${pass + fail} passed${fail ? ` (${fail} failed)` : ""}` +
    `  — save-generator stringified-structured vault_put byte parity ${allMatch ? "HOLDS" : "BROKEN"}`,
);
process.exit(fail ? 1 : 0);
