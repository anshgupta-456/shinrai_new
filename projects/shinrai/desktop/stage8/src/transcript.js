/**
 * Normalize transcript events for Hermes ↔ desktop equivalence.
 * Compare structure (frame types, tool names, mint kinds) — not free prose.
 */
const KEEP = new Set([
  "run_started",
  "tool_call",
  "tool_result",
  "approval_draft",
  "budget_halt",
  "run_finished",
  "assistant_text",
]);

export function normalizeEvent(ev) {
  if (!ev || typeof ev !== "object") return null;
  const type = ev.type;
  if (!KEEP.has(type)) return null;
  const out = { type };
  if (type === "tool_call") {
    out.name = ev.name;
    out.args = canonicalizeArgs(ev.args || {});
  } else if (type === "tool_result") {
    out.name = ev.name;
    out.ok = !!ev.ok;
    if (ev.mint) out.mint = true;
  } else if (type === "approval_draft") {
    out.action_kind = ev.action_kind;
    out.has_draft_id = typeof ev.draft_id === "string" && ev.draft_id.length > 0;
    out.has_token = Object.prototype.hasOwnProperty.call(ev, "token") && ev.token != null;
  } else if (type === "assistant_text") {
    out.kind = ev.kind || "final";
  } else if (type === "budget_halt") {
    out.reason = ev.reason || "budget";
  } else if (type === "run_finished") {
    out.status = ev.status || "ok";
  }
  return out;
}

function canonicalizeArgs(args) {
  const keys = Object.keys(args).sort();
  const out = {};
  for (const k of keys) {
    const v = args[k];
    if (typeof v === "boolean" || typeof v === "string") out[k] = v;
    else if (v == null) continue;
    else out[k] = String(v);
  }
  return out;
}

export function normalizeTranscript(events) {
  return (events || []).map(normalizeEvent).filter(Boolean);
}

/**
 * Structural equality. draft_id values may differ; only presence matters.
 * Tokens must never appear on approval_draft in either path.
 */
export function transcriptsEquivalent(a, b) {
  const na = normalizeTranscript(a);
  const nb = normalizeTranscript(b);
  if (na.length !== nb.length) {
    return { ok: false, reason: `length ${na.length}≠${nb.length}`, a: na, b: nb };
  }
  for (let i = 0; i < na.length; i += 1) {
    const x = na[i];
    const y = nb[i];
    if (x.type !== y.type) {
      return { ok: false, reason: `event[${i}] type ${x.type}≠${y.type}`, a: na, b: nb };
    }
    for (const key of Object.keys(x)) {
      if (key === "has_draft_id") {
        if (x.has_draft_id !== y.has_draft_id) {
          return { ok: false, reason: `event[${i}] draft_id presence`, a: na, b: nb };
        }
        continue;
      }
      if (JSON.stringify(x[key]) !== JSON.stringify(y[key])) {
        return {
          ok: false,
          reason: `event[${i}].${key} mismatch`,
          a: na,
          b: nb,
        };
      }
    }
    if (x.type === "approval_draft" && (x.has_token || y.has_token)) {
      return { ok: false, reason: `event[${i}] token leaked to UI surface`, a: na, b: nb };
    }
  }
  return { ok: true, a: na, b: nb };
}
