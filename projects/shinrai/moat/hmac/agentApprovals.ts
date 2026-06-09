/**
 * agentApprovals.ts — SHINRAI HMAC approve-then-send moat (Node side).
 *
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * REBUILT from the surviving spec anchor (save_generator_byte_parity_test.mjs)
 * after the data-loss event. The byte-parity contract with the Python twin
 * (approvals.py) is SACRED:
 *
 *   token = b64url(canonicalJson(payload)) + "." +
 *           b64url(hmac_sha256(secret, b64url_payload_ascii_bytes))
 *
 * Verification recomputes the HMAC over the RECEIVED b64url payload string —
 * NEVER over a re-serialization — so a cross-language token verifies iff both
 * canonical serializers emit byte-identical output.
 *
 * ── FORMATTING IS LOAD-BEARING ──────────────────────────────────────────
 * The parity gates (byte_parity_test.mjs and the anchor
 * save_generator_byte_parity_test.mjs) slice canonicalJson and the
 * string-scalar guard out of THIS file by string markers, strip a fixed set
 * of TS annotations, and eval the result as plain JS. Therefore:
 *   · keep both sliced functions' exact one-line signatures;
 *   · keep 4-space indentation;
 *   · keep canonicalJson's final fallthrough return + closing brace as the
 *     last two lines of that function;
 *   · keep the guard ending in the multi-line walk(...) call;
 *   · inside the sliced bodies use NO TS-only syntax beyond the signature
 *     annotations and the ` as Record<string, unknown>` cast.
 *
 * No imports beyond node:crypto. Buffer is the Node global.
 */
import { createHmac, timingSafeEqual } from "node:crypto";

/**
 * The FROZEN 10-member approval action union. NEVER widens (sacred
 * invariant #2). Model-tier ops are admin-gated on the route, never minted.
 */
export type ApprovalActionKind =
    | "email_send_reply_draft"
    | "email_send_new_draft"
    | "calendar_create_event"
    | "calendar_update_event"
    | "task_create"
    | "task_update"
    | "meeting_minutes_writeback"
    | "vault_put"
    | "grading_commit"
    | "exam_publish";

/** Runtime mirror of the frozen union, for membership checks. */
export const APPROVAL_ACTION_KINDS: readonly ApprovalActionKind[] = [
    "email_send_reply_draft",
    "email_send_new_draft",
    "calendar_create_event",
    "calendar_update_event",
    "task_create",
    "task_update",
    "meeting_minutes_writeback",
    "vault_put",
    "grading_commit",
    "exam_publish",
];

/** Thrown when an approval payload carries a non-string scalar leaf. */
export class NonStringScalarPayload extends Error {
    constructor(message: string) {
        super(message);
        this.name = "NonStringScalarPayload";
    }
}

/**
 * Recursively require every LEAF of an approval payload to be a STRING.
 * Objects and arrays are walked; BOOLEAN leaves are admitted (the frozen
 * vault_put shape carries dual_write:false, and true/false serialize
 * byte-identically in both languages). Numbers and null are the
 * cross-language serialization divergence class and are REJECTED with
 * NonStringScalarPayload naming the offending key path.
 *
 * Also REJECTED fail-closed (value OR object key): any string carrying an
 * unpaired UTF-16 surrogate (U+D800..U+DFFF not part of a valid pair). Such a
 * string is unrepresentable identically across the two languages — Node's
 * Buffer.from(...,"utf8") lossily substitutes U+FFFD while Python's strict
 * str.encode("utf-8") RAISES — so one side would mint a (mangled) token while
 * the other crashed. Rejecting it in BOTH guards keeps the input consistently
 * refused (sacred invariant #1: no admitted input diverges).
 *
 * NOTE: parameter is typed `value: unknown` (callers pass the payload
 * record) so the parity gates' annotation stripper yields valid JS.
 */
export function assertStringScalarPayload(value: unknown): void {
    function hasLoneSurrogate(s) {
        for (let i = 0; i < s.length; i += 1) {
            const code = s.charCodeAt(i);
            if (code >= 0xd800 && code <= 0xdbff) {
                const next = i + 1 < s.length ? s.charCodeAt(i + 1) : 0;
                if (next >= 0xdc00 && next <= 0xdfff) {
                    i += 1;
                    continue;
                }
                return true;
            }
            if (code >= 0xdc00 && code <= 0xdfff) {
                return true;
            }
        }
        return false;
    }
    function walk(node, path) {
        if (typeof node === "boolean") {
            return;
        }
        if (typeof node === "string") {
            if (hasLoneSurrogate(node)) {
                throw new NonStringScalarPayload(
                    "lone UTF-16 surrogate in string leaf at \"" + (path === "" ? "$" : path) +
                        "\" (unrepresentable identically across Node/Python — rejected fail-closed)",
                );
            }
            return;
        }
        if (Array.isArray(node)) {
            for (let i = 0; i < node.length; i += 1) {
                walk(node[i], path + "[" + String(i) + "]");
            }
            return;
        }
        if (node !== null && typeof node === "object") {
            const record = node as Record<string, unknown>;
            const keys = Object.keys(record);
            for (let i = 0; i < keys.length; i += 1) {
                const keyPath = path === "" ? keys[i] : path + "." + keys[i];
                if (hasLoneSurrogate(keys[i])) {
                    throw new NonStringScalarPayload(
                        "lone UTF-16 surrogate in object key at \"" + keyPath +
                            "\" (unrepresentable identically across Node/Python — rejected fail-closed)",
                    );
                }
                walk(record[keys[i]], keyPath);
            }
            return;
        }
        throw new NonStringScalarPayload(
            "non-string scalar leaf at \"" + (path === "" ? "$" : path) + "\": " +
                (node === null ? "null" : typeof node) +
                " (approval payloads admit string leaves only)",
        );
    }
    walk(
        value,
        "",
    );
}

/**
 * Deterministic canonical JSON — byte-identical to the Python twin's
 * json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")):
 *   · object keys sorted lexicographically by Unicode CODE POINT (Python str
 *     order — NOT UTF-16 code-unit order, which diverges for astral keys);
 *   · arrays in order;
 *   · minimal string escapes: backslash, quote, \b \t \n \f \r, \u00xx for
 *     the other chars below 0x20; NO solidus escaping; non-ASCII emitted RAW;
 *   · integers as-is with -0 normalized to 0; true/false/null lowercase.
 * Number caveat (documented): non-integer float formatting is engine-defined
 * and NOT guaranteed cross-language — unreachable on the mint path because
 * the string-scalar guard rejects numeric leaves; the outer approval
 * envelope carries integer timestamps only.
 */
function canonicalJson(value: unknown): string {
    if (typeof value === "string") {
        let out = '"';
        for (let i = 0; i < value.length; i += 1) {
            const ch = value.charAt(i);
            const code = value.charCodeAt(i);
            if (ch === '"') {
                out += '\\"';
            } else if (ch === "\\") {
                out += "\\\\";
            } else if (code === 0x08) {
                out += "\\b";
            } else if (code === 0x09) {
                out += "\\t";
            } else if (code === 0x0a) {
                out += "\\n";
            } else if (code === 0x0c) {
                out += "\\f";
            } else if (code === 0x0d) {
                out += "\\r";
            } else if (code < 0x20) {
                out += "\\u00" + (code < 0x10 ? "0" : "") + code.toString(16);
            } else {
                out += ch;
            }
        }
        return out + '"';
    }
    if (typeof value === "boolean") {
        return value ? "true" : "false";
    }
    if (typeof value === "number") {
        if (Object.is(value, -0)) {
            return "0";
        }
        return String(value);
    }
    if (Array.isArray(value)) {
        const items = [];
        for (let i = 0; i < value.length; i += 1) {
            items.push(canonicalJson(value[i]));
        }
        return "[" + items.join(",") + "]";
    }
    if (value !== null && typeof value === "object") {
        const record = value as Record<string, unknown>;
        const keys = Object.keys(record);
        keys.sort(function (a, b) {
            const pa = Array.from(a);
            const pb = Array.from(b);
            const n = pa.length < pb.length ? pa.length : pb.length;
            for (let i = 0; i < n; i += 1) {
                const ca = pa[i].codePointAt(0) || 0;
                const cb = pb[i].codePointAt(0) || 0;
                if (ca !== cb) {
                    return ca < cb ? -1 : 1;
                }
            }
            return pa.length - pb.length;
        });
        const members = [];
        for (let i = 0; i < keys.length; i += 1) {
            members.push(canonicalJson(keys[i]) + ":" + canonicalJson(record[keys[i]]));
        }
        return "{" + members.join(",") + "}";
    }
    return "null";
}

/**
 * Mint an approval token: string-scalar guard FIRST, then
 * canonicalJson(payload) → b64url (no padding) → HMAC-SHA256 over the b64url
 * payload's ASCII bytes → b64url signature → "payload.sig".
 */
export function signApprovalToken(payload: Record<string, unknown>, secret: string): string {
    assertStringScalarPayload(payload);
    const b64Payload = Buffer.from(canonicalJson(payload), "utf8").toString("base64url");
    const b64Sig = createHmac("sha256", secret).update(b64Payload, "utf8").digest().toString("base64url");
    return b64Payload + "." + b64Sig;
}

/**
 * Verify an approval token. Recomputes HMAC-SHA256(secret, RECEIVED b64url
 * payload ASCII bytes) and timing-safe-compares against the received b64url
 * signature (no padding) — NEVER re-serializes the payload for verification.
 * On signature match: JSON-parses the decoded payload, requires action_kind
 * to be one of the frozen 10 and expires_at to be a non-past STRICT ISO-8601
 * timestamp (YYYY-MM-DDTHH:MM:SS(.fff)?(Z|±HH:MM) — timezone REQUIRED), parsed
 * deterministically so Node and Python accept the EXACT same set of instants.
 * Fail-closed on every malformed input.
 */
export function verifyApprovalToken(token: string, secret: string): { ok: boolean; payload?: Record<string, unknown> } {
    if (typeof token !== "string" || typeof secret !== "string" || secret.length === 0) {
        return { ok: false };
    }
    const dot = token.indexOf(".");
    if (dot <= 0 || dot === token.length - 1 || token.indexOf(".", dot + 1) !== -1) {
        return { ok: false };
    }
    const b64Payload = token.slice(0, dot);
    const b64Sig = token.slice(dot + 1);
    const expectedSig = createHmac("sha256", secret).update(b64Payload, "utf8").digest().toString("base64url");
    const expectedBytes = Buffer.from(expectedSig, "utf8");
    const receivedBytes = Buffer.from(b64Sig, "utf8");
    if (expectedBytes.length !== receivedBytes.length) {
        return { ok: false };
    }
    if (!timingSafeEqual(expectedBytes, receivedBytes)) {
        return { ok: false };
    }
    let parsed;
    try {
        parsed = JSON.parse(Buffer.from(b64Payload, "base64url").toString("utf8")) as Record<string, unknown>;
    } catch {
        return { ok: false };
    }
    if (parsed === null || typeof parsed !== "object" || Array.isArray(parsed)) {
        return { ok: false };
    }
    const actionKind = parsed["action_kind"];
    if (typeof actionKind !== "string" || (APPROVAL_ACTION_KINDS as readonly string[]).indexOf(actionKind) === -1) {
        return { ok: false };
    }
    const expiresAt = parsed["expires_at"];
    if (typeof expiresAt !== "string") {
        return { ok: false };
    }
    // STRICT, DETERMINISTIC ISO-8601 → epoch-ms (mirror of approvals.py
    // _strict_iso_epoch_ms). Date.parse and Python's datetime.fromisoformat
    // accept DIFFERENT non-canonical forms (a verifier divergence the moat
    // forbids), so neither is used: only canonical
    // YYYY-MM-DDTHH:MM:SS(.fff)?(Z|±HH:MM) is accepted and the instant is
    // computed with the civil-days algorithm. A missing timezone is REJECTED
    // (no naive/local-vs-UTC ambiguity). Returns null on any non-canonical input.
    function strictIsoEpochMs(s) {
        const m = /^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2}):(\d{2})(?:\.(\d{1,9}))?(Z|[+-]\d{2}:\d{2})$/.exec(s);
        if (m === null) {
            return null;
        }
        const year = Number(m[1]);
        const month = Number(m[2]);
        const day = Number(m[3]);
        const hour = Number(m[4]);
        const minute = Number(m[5]);
        const second = Number(m[6]);
        if (month < 1 || month > 12 || day < 1 || day > 31 || hour > 23 || minute > 59 || second > 59) {
            return null;
        }
        const ms = m[7] ? Number((m[7] + "000").slice(0, 3)) : 0;
        let offsetMin = 0;
        if (m[8] !== "Z") {
            const oh = Number(m[8].slice(1, 3));
            const om = Number(m[8].slice(4, 6));
            if (oh > 23 || om > 59) {
                return null;
            }
            offsetMin = (m[8].charAt(0) === "-" ? -1 : 1) * (oh * 60 + om);
        }
        const y = month <= 2 ? year - 1 : year;
        const era = Math.floor((y >= 0 ? y : y - 399) / 400);
        const yoe = y - era * 400;
        const mp = month > 2 ? month - 3 : month + 9;
        const doy = Math.floor((153 * mp + 2) / 5) + day - 1;
        const doe = yoe * 365 + Math.floor(yoe / 4) - Math.floor(yoe / 100) + doy;
        const days = era * 146097 + doe - 719468;
        return (((days * 24 + hour) * 60 + minute) * 60 + second) * 1000 + ms - offsetMin * 60000;
    }
    const expiresMs = strictIsoEpochMs(expiresAt);
    if (expiresMs === null || expiresMs <= Date.now()) {
        return { ok: false };
    }
    return { ok: true, payload: parsed };
}
