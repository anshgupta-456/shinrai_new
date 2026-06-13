/**
 * moat.test.mts — unit tests for the Core BE moat shim (src/lib/moat.ts).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Covers every exported symbol of src/lib/moat.ts:
 *   · signApprovalToken / verifyApprovalToken (re-exported byte-intact runtime)
 *   · APPROVAL_ACTION_KINDS (the frozen 10-member union)
 *   · moatSecret()        — env-driven, fail-closed on unset/empty, 32-char floor
 *   · moatBootSelfTest()  — mint+verify round-trip + wrong-secret rejection
 *
 * SHINRAI invariants exercised:
 *   #1 HMAC: token never re-signed on verify; tampered sig / wrong secret REJECTED.
 *   #2 frozen union NEVER widens (exactly 10, exact members, out-of-union → reject).
 *   #3 fail-closed: malformed / expired / missing-secret → { ok:false } or 403-shaped.
 *   bilingual JA/EN: payload string leaves carry both scripts and round-trip.
 *
 * HERMETIC: the moat runtime is pure node:crypto (no network/db/fs/subprocess),
 * so it is imported directly — nothing to mock. The ONLY ambient input is
 * process.env.SHINRAI_MOAT_SECRET (saved/restored per test) and Date.now()
 * (never frozen — instead tokens carry far-future / far-past explicit expiries,
 * so assertions are deterministic regardless of wall clock).
 */
import { test } from "node:test";
import assert from "node:assert/strict";
import { createHmac } from "node:crypto";

import {
    signApprovalToken,
    verifyApprovalToken,
    APPROVAL_ACTION_KINDS,
    moatSecret,
    moatBootSelfTest,
} from "../../src/lib/moat.ts";

// ── helpers ────────────────────────────────────────────────────────────────
const SECRET = "unit-test-moat-secret-0123456789abcdef"; // 38 chars, ≥32
const SECRET_B = "unit-test-moat-secret-DIFFERENT-9876543210"; // wrong secret

/** Far-future strict ISO-8601 (Z form), always > Date.now(). */
function futureIso(): string {
    return "2999-01-01T00:00:00Z";
}
/** Far-past strict ISO-8601 (Z form), always <= Date.now(). */
function pastIso(): string {
    return "2000-01-01T00:00:00Z";
}
/** A minimal valid mint payload (string leaves only, plus far-future expiry). */
function validPayload(over: Record<string, unknown> = {}): Record<string, unknown> {
    return {
        action_kind: "task_create",
        tenant_id: "tenant-corp-0001",
        product: "corporate",
        nonce: "nonce-0001",
        expires_at: futureIso(),
        ...over,
    };
}

/** Run body with SHINRAI_MOAT_SECRET set to `val` (or deleted when undefined). */
function withEnvSecret<T>(val: string | undefined, body: () => T): T {
    const prev = process.env.SHINRAI_MOAT_SECRET;
    try {
        if (val === undefined) delete process.env.SHINRAI_MOAT_SECRET;
        else process.env.SHINRAI_MOAT_SECRET = val;
        return body();
    } finally {
        if (prev === undefined) delete process.env.SHINRAI_MOAT_SECRET;
        else process.env.SHINRAI_MOAT_SECRET = prev;
    }
}

// ════════════════════════════════════════════════════════════════════════════
// APPROVAL_ACTION_KINDS — the frozen union (sacred invariant #2)
// ════════════════════════════════════════════════════════════════════════════
test("APPROVAL_ACTION_KINDS: exactly the frozen 10 members in order", () => {
    assert.deepEqual(
        [...APPROVAL_ACTION_KINDS],
        [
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
        ],
    );
});

test("APPROVAL_ACTION_KINDS: length is exactly 10 (never widens)", () => {
    assert.equal(APPROVAL_ACTION_KINDS.length, 10);
});

test("APPROVAL_ACTION_KINDS: no duplicate members", () => {
    assert.equal(new Set(APPROVAL_ACTION_KINDS).size, APPROVAL_ACTION_KINDS.length);
});

// ════════════════════════════════════════════════════════════════════════════
// signApprovalToken / verifyApprovalToken — happy path & round-trip
// ════════════════════════════════════════════════════════════════════════════
test("sign→verify: round-trips and returns the parsed payload", () => {
    const payload = validPayload();
    const token = signApprovalToken(payload, SECRET);
    const res = verifyApprovalToken(token, SECRET);
    assert.equal(res.ok, true);
    assert.deepEqual(res.payload, payload);
});

test("sign: token shape is 'b64urlPayload.b64urlSig' (exactly one dot)", () => {
    const token = signApprovalToken(validPayload(), SECRET);
    const parts = token.split(".");
    assert.equal(parts.length, 2);
    assert.ok(parts[0].length > 0);
    assert.ok(parts[1].length > 0);
    // base64url alphabet only (no +,/,= padding).
    assert.match(token, /^[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+$/);
});

test("sign: deterministic — same payload+secret yields identical token", () => {
    const p = validPayload();
    assert.equal(signApprovalToken(p, SECRET), signApprovalToken(p, SECRET));
});

test("sign: object key ORDER does not change the token (canonical sort)", () => {
    const a = signApprovalToken(
        { action_kind: "task_create", tenant_id: "t", product: "corporate", nonce: "n", expires_at: futureIso() },
        SECRET,
    );
    const b = signApprovalToken(
        { expires_at: futureIso(), nonce: "n", product: "corporate", tenant_id: "t", action_kind: "task_create" },
        SECRET,
    );
    assert.equal(a, b);
});

test("sign: all 10 frozen action kinds mint and verify", () => {
    for (const kind of APPROVAL_ACTION_KINDS) {
        const token = signApprovalToken(validPayload({ action_kind: kind }), SECRET);
        assert.equal(verifyApprovalToken(token, SECRET).ok, true, `kind ${kind} should verify`);
    }
});

// ── bilingual JA/EN ──────────────────────────────────────────────────────────
test("sign→verify: JA payload leaves round-trip byte-intact", () => {
    const payload = validPayload({
        tenant_id: "tenant-corp-0001",
        subject: "会議の議事録の承認をお願いします",
        body: "お世話になっております。何卒よろしくお願い申し上げます。",
    });
    const res = verifyApprovalToken(signApprovalToken(payload, SECRET), SECRET);
    assert.equal(res.ok, true);
    assert.equal(res.payload?.subject, "会議の議事録の承認をお願いします");
});

test("sign→verify: mixed EN+JA + astral emoji round-trip", () => {
    const payload = validPayload({ note: "Trust 信頼 ✅ 𝟙𝟚𝟛 — done" });
    const res = verifyApprovalToken(signApprovalToken(payload, SECRET), SECRET);
    assert.equal(res.ok, true);
    assert.equal(res.payload?.note, "Trust 信頼 ✅ 𝟙𝟚𝟛 — done");
});

test("sign→verify: nested object + array of strings + boolean leaf", () => {
    const payload = validPayload({
        recipients: ["a@example.com", "宛先@example.jp"],
        meta: { dual_write: false, label: "緊急" },
    });
    const res = verifyApprovalToken(signApprovalToken(payload, SECRET), SECRET);
    assert.equal(res.ok, true);
    assert.deepEqual(res.payload?.recipients, ["a@example.com", "宛先@example.jp"]);
    assert.deepEqual(res.payload?.meta, { dual_write: false, label: "緊急" });
});

// ════════════════════════════════════════════════════════════════════════════
// signApprovalToken — string-scalar guard (fail-closed, cross-lang safety)
// ════════════════════════════════════════════════════════════════════════════
test("sign: number leaf is REJECTED (cross-language divergence class)", () => {
    assert.throws(
        () => signApprovalToken(validPayload({ count: 5 }), SECRET),
        /non-string scalar leaf.*count/s,
    );
});

test("sign: null leaf is REJECTED", () => {
    assert.throws(
        () => signApprovalToken(validPayload({ ref: null }), SECRET),
        /non-string scalar leaf.*null/s,
    );
});

test("sign: nested number leaf names the offending path", () => {
    assert.throws(
        () => signApprovalToken(validPayload({ meta: { qty: 3 } }), SECRET),
        /meta\.qty/,
    );
});

test("sign: number inside array names the indexed path", () => {
    assert.throws(
        () => signApprovalToken(validPayload({ items: ["ok", 2] }), SECRET),
        /items\[1\]/,
    );
});

test("sign: lone high-surrogate string leaf REJECTED fail-closed", () => {
    assert.throws(
        () => signApprovalToken(validPayload({ x: "\uD800" }), SECRET),
        /lone UTF-16 surrogate/,
    );
});

test("sign: lone low-surrogate string leaf REJECTED fail-closed", () => {
    assert.throws(
        () => signApprovalToken(validPayload({ x: "\uDC00" }), SECRET),
        /lone UTF-16 surrogate/,
    );
});

test("sign: lone surrogate in an OBJECT KEY REJECTED fail-closed", () => {
    const bad: Record<string, unknown> = validPayload();
    bad["\uD83D"] = "value"; // unpaired high surrogate as key
    assert.throws(() => signApprovalToken(bad, SECRET), /lone UTF-16 surrogate in object key/);
});

test("sign: VALID surrogate PAIR (emoji) is admitted, not rejected", () => {
    // 😀 = U+1F600 = 😀 (valid pair) — must pass the guard.
    assert.doesNotThrow(() => signApprovalToken(validPayload({ x: "😀" }), SECRET));
});

test("sign: empty string leaf is admitted (string, not scalar)", () => {
    assert.doesNotThrow(() => signApprovalToken(validPayload({ x: "" }), SECRET));
});

test("sign: control char in string leaf is admitted and round-trips", () => {
    const payload = validPayload({ x: "line1\nline2\ttab" });
    const res = verifyApprovalToken(signApprovalToken(payload, SECRET), SECRET);
    assert.equal(res.ok, true);
    assert.equal(res.payload?.x, "line1\nline2\ttab");
});

// ── canonicalJson escape coverage (load-bearing: byte-parity with Python) ────
test("sign→verify: all named control escapes (\\b \\t \\n \\f \\r) round-trip byte-intact", () => {
    // canonicalJson has a dedicated branch per code 0x08/0x09/0x0a/0x0c/0x0d.
    const x = "a\bb\tc\nd\fe\rf";
    const res = verifyApprovalToken(signApprovalToken(validPayload({ x }), SECRET), SECRET);
    assert.equal(res.ok, true);
    assert.equal(res.payload?.x, x);
});

test("sign→verify: NUL and sub-0x10 control char round-trip (\\u000x pad branch)", () => {
    // code < 0x10 takes the "0"-padded hex branch in canonicalJson.
    const x = "x" + String.fromCharCode(0x00) + "y" + String.fromCharCode(0x01) + "z" + String.fromCharCode(0x0b);
    const res = verifyApprovalToken(signApprovalToken(validPayload({ x }), SECRET), SECRET);
    assert.equal(res.ok, true);
    assert.equal(res.payload?.x, x);
});

test("sign→verify: 0x10–0x1f control chars round-trip (un-padded hex branch)", () => {
    // code >= 0x10 takes the no-extra-"0" branch; boundary 0x0f vs 0x10 covered together.
    const x = String.fromCharCode(0x0f) + String.fromCharCode(0x10) + String.fromCharCode(0x11) + String.fromCharCode(0x1f);
    const res = verifyApprovalToken(signApprovalToken(validPayload({ x }), SECRET), SECRET);
    assert.equal(res.ok, true);
    assert.equal(res.payload?.x, x);
});

test("sign→verify: backslash and double-quote in value escaped + round-trip", () => {
    // The two highest-priority escapes in canonicalJson: \\ and \".
    const x = 'say "hi"\\then \\\\ done "ok"';
    const res = verifyApprovalToken(signApprovalToken(validPayload({ x }), SECRET), SECRET);
    assert.equal(res.ok, true);
    assert.equal(res.payload?.x, x);
});

test("sign→verify: backslash/quote in an OBJECT KEY escaped + round-trip", () => {
    const payload = validPayload({ meta: { 'a"b\\c': "v" } });
    const res = verifyApprovalToken(signApprovalToken(payload, SECRET), SECRET);
    assert.equal(res.ok, true);
    assert.deepEqual(res.payload?.meta, { 'a"b\\c': "v" });
});

// ── canonical KEY SORT is by Unicode CODE POINT, not UTF-16 code unit ────────
test("sign: astral key sort uses CODE POINT order (NOT UTF-16) — order-independent", () => {
    // "￿" = U+FFFF (65535) and "😀" = U+1F600 (128512).
    // By code point: U+FFFF < U+1F600 → "￿" sorts FIRST.
    // By UTF-16 code unit the emoji's first unit \uD83D (55357) < 0xFFFF → emoji
    // would sort first — the OPPOSITE. A UTF-16 sort would diverge from Python
    // and break byte-parity. Proven two ways: order-independent + key position.
    const a = signApprovalToken(validPayload({ "￿": "a", "\u{1F600}": "b" }), SECRET);
    const b = signApprovalToken(validPayload({ "\u{1F600}": "b", "￿": "a" }), SECRET);
    assert.equal(a, b, "key insertion order must not change the canonical token");
    const decoded = Buffer.from(a.split(".")[0], "base64url").toString("utf8");
    const iFFFF = decoded.indexOf("￿");
    const iEmoji = decoded.indexOf("\u{1F600}");
    assert.ok(iFFFF !== -1 && iEmoji !== -1);
    assert.ok(iFFFF < iEmoji, "U+FFFF key must sort BEFORE U+1F600 (code-point order)");
});

test("sign→verify: VALID surrogate pair (emoji) inside an OBJECT KEY is admitted", () => {
    const payload = validPayload({ ["\u{1F600}_label"]: "v" });
    const res = verifyApprovalToken(signApprovalToken(payload, SECRET), SECRET);
    assert.equal(res.ok, true);
    assert.equal(res.payload?.["\u{1F600}_label"], "v");
});

test("sign: high surrogate followed by a NON-low char REJECTED (not a valid pair)", () => {
    // "\uD800A" — high surrogate then 'A'; the pair branch must NOT swallow it.
    assert.throws(
        () => signApprovalToken(validPayload({ x: "\uD800A" }), SECRET),
        /lone UTF-16 surrogate/,
    );
});

test("sign: high surrogate followed by another HIGH surrogate REJECTED", () => {
    assert.throws(
        () => signApprovalToken(validPayload({ x: "\uD800\uD801" }), SECRET),
        /lone UTF-16 surrogate/,
    );
});

// ════════════════════════════════════════════════════════════════════════════
// verifyApprovalToken — fail-closed paths (sacred #1, #3)
// ════════════════════════════════════════════════════════════════════════════
test("verify: wrong secret REJECTED (HMAC mismatch)", () => {
    const token = signApprovalToken(validPayload(), SECRET);
    const res = verifyApprovalToken(token, SECRET_B);
    assert.equal(res.ok, false);
    assert.equal(res.payload, undefined);
});

test("verify: tampered signature byte REJECTED", () => {
    const token = signApprovalToken(validPayload(), SECRET);
    const dot = token.indexOf(".");
    const sig = token.slice(dot + 1);
    const flipped = sig[0] === "A" ? "B" : "A";
    const tampered = token.slice(0, dot + 1) + flipped + sig.slice(1);
    assert.equal(verifyApprovalToken(tampered, SECRET).ok, false);
});

test("verify: tampered PAYLOAD body REJECTED (sig no longer matches)", () => {
    const token = signApprovalToken(validPayload(), SECRET);
    const dot = token.indexOf(".");
    const payloadPart = token.slice(0, dot);
    const otherPayload = signApprovalToken(
        validPayload({ tenant_id: "tenant-edu-0001", product: "education" }),
        SECRET,
    ).split(".")[0];
    // Swap in a DIFFERENT payload but keep the original signature.
    const forged = otherPayload + token.slice(dot);
    assert.notEqual(otherPayload, payloadPart);
    assert.equal(verifyApprovalToken(forged, SECRET).ok, false);
});

test("verify: empty secret REJECTED (fail-closed, never verifies)", () => {
    const token = signApprovalToken(validPayload(), SECRET);
    assert.equal(verifyApprovalToken(token, "").ok, false);
});

test("verify: non-string token REJECTED", () => {
    // @ts-expect-error intentional wrong type at the boundary
    assert.equal(verifyApprovalToken(123, SECRET).ok, false);
    // @ts-expect-error intentional wrong type at the boundary
    assert.equal(verifyApprovalToken(null, SECRET).ok, false);
});

test("verify: non-string secret REJECTED", () => {
    const token = signApprovalToken(validPayload(), SECRET);
    // @ts-expect-error intentional wrong type at the boundary
    assert.equal(verifyApprovalToken(token, 42).ok, false);
});

test("verify: token with no dot REJECTED", () => {
    assert.equal(verifyApprovalToken("nodothere", SECRET).ok, false);
});

test("verify: token starting with dot REJECTED (empty payload)", () => {
    assert.equal(verifyApprovalToken(".sig", SECRET).ok, false);
});

test("verify: token ending with dot REJECTED (empty sig)", () => {
    assert.equal(verifyApprovalToken("payload.", SECRET).ok, false);
});

test("verify: token with TWO dots REJECTED (extra separator)", () => {
    const token = signApprovalToken(validPayload(), SECRET);
    assert.equal(verifyApprovalToken(token + ".extra", SECRET).ok, false);
});

test("verify: empty token string REJECTED", () => {
    assert.equal(verifyApprovalToken("", SECRET).ok, false);
});

test("verify: token that is a single dot REJECTED (empty payload AND sig)", () => {
    // dot===0 → dot<=0 guard; also dot===length-1. Belt-and-suspenders.
    assert.equal(verifyApprovalToken(".", SECRET).ok, false);
});

test("verify: empty-object payload REJECTED (signs fine, but no action_kind)", () => {
    const token = signApprovalToken({}, SECRET);
    assert.equal(verifyApprovalToken(token, SECRET).ok, false);
});

test("verify: whitespace-only secret produces a DIFFERENT verdict than the real secret", () => {
    // length>0 so it is treated as a real secret (not the empty fail-closed
    // path) — but the HMAC differs, so a SECRET-signed token must NOT verify.
    const token = signApprovalToken(validPayload(), SECRET);
    assert.equal(verifyApprovalToken(token, "    ").ok, false);
});

test("verify: garbage payload (not valid base64url JSON) REJECTED", () => {
    // Construct a token whose sig matches but payload decodes to non-JSON.
    // Easiest: sign a real token, then mutate only the payload AND recompute
    // is not possible without the secret — so instead assert a bare malformed
    // token with a plausible-looking but invalid structure is refused.
    assert.equal(verifyApprovalToken("!!!.@@@", SECRET).ok, false);
});

// ── union / expiry gates on verify ───────────────────────────────────────────
test("verify: out-of-union action_kind REJECTED even with valid signature", () => {
    // signApprovalToken does not gate action_kind, so a non-union kind CAN be
    // minted — but verify must refuse it (invariant #2 enforced on the read).
    const token = signApprovalToken(validPayload({ action_kind: "delete_everything" }), SECRET);
    assert.equal(verifyApprovalToken(token, SECRET).ok, false);
});

test("verify: missing action_kind REJECTED", () => {
    const p = validPayload();
    delete p.action_kind;
    const token = signApprovalToken(p, SECRET);
    assert.equal(verifyApprovalToken(token, SECRET).ok, false);
});

test("verify: expired token (far-past expires_at) REJECTED", () => {
    const token = signApprovalToken(validPayload({ expires_at: pastIso() }), SECRET);
    assert.equal(verifyApprovalToken(token, SECRET).ok, false);
});

test("verify: missing expires_at REJECTED", () => {
    const p = validPayload();
    delete p.expires_at;
    const token = signApprovalToken(p, SECRET);
    assert.equal(verifyApprovalToken(token, SECRET).ok, false);
});

test("verify: non-canonical ISO (no timezone) REJECTED", () => {
    const token = signApprovalToken(validPayload({ expires_at: "2999-01-01T00:00:00" }), SECRET);
    assert.equal(verifyApprovalToken(token, SECRET).ok, false);
});

test("verify: non-canonical ISO (space separator) REJECTED", () => {
    const token = signApprovalToken(validPayload({ expires_at: "2999-01-01 00:00:00Z" }), SECRET);
    assert.equal(verifyApprovalToken(token, SECRET).ok, false);
});

test("verify: impossible month in expires_at REJECTED", () => {
    const token = signApprovalToken(validPayload({ expires_at: "2999-13-01T00:00:00Z" }), SECRET);
    assert.equal(verifyApprovalToken(token, SECRET).ok, false);
});

test("verify: positive timezone offset form accepted (future instant)", () => {
    const token = signApprovalToken(validPayload({ expires_at: "2999-01-01T00:00:00+09:00" }), SECRET);
    assert.equal(verifyApprovalToken(token, SECRET).ok, true);
});

test("verify: fractional seconds (.fff) accepted", () => {
    const token = signApprovalToken(validPayload({ expires_at: "2999-01-01T00:00:00.123Z" }), SECRET);
    assert.equal(verifyApprovalToken(token, SECRET).ok, true);
});

test("verify: invalid offset (oh>23) REJECTED", () => {
    const token = signApprovalToken(validPayload({ expires_at: "2999-01-01T00:00:00+25:00" }), SECRET);
    assert.equal(verifyApprovalToken(token, SECRET).ok, false);
});

test("verify: top-level array payload REJECTED (not an object)", () => {
    // Sign an array directly — guard admits all-string array, but verify must
    // refuse a non-object top-level payload.
    const token = signApprovalToken(["a", "b"] as unknown as Record<string, unknown>, SECRET);
    assert.equal(verifyApprovalToken(token, SECRET).ok, false);
});

/**
 * Forge a token with a CORRECT signature over an arbitrary raw payload body.
 * Used to probe verify's post-signature gates (top-level type, etc.) with
 * bodies signApprovalToken would never mint — fail-closed must still hold.
 */
function forgeSignedToken(rawJsonBody: string, secret: string): string {
    const b64Payload = Buffer.from(rawJsonBody, "utf8").toString("base64url");
    const b64Sig = createHmac("sha256", secret).update(b64Payload, "utf8").digest().toString("base64url");
    return b64Payload + "." + b64Sig;
}

test("verify: top-level JSON null payload REJECTED even with a valid signature", () => {
    assert.equal(verifyApprovalToken(forgeSignedToken("null", SECRET), SECRET).ok, false);
});

test("verify: top-level JSON string payload REJECTED even with a valid signature", () => {
    assert.equal(verifyApprovalToken(forgeSignedToken('"hello"', SECRET), SECRET).ok, false);
});

test("verify: top-level JSON number payload REJECTED even with a valid signature", () => {
    assert.equal(verifyApprovalToken(forgeSignedToken("123", SECRET), SECRET).ok, false);
});

test("verify: top-level JSON boolean payload REJECTED even with a valid signature", () => {
    assert.equal(verifyApprovalToken(forgeSignedToken("true", SECRET), SECRET).ok, false);
});

test("verify: action_kind present but non-string (number) REJECTED", () => {
    // Forge so the gate is reached (mint guard would reject the number leaf).
    const body = '{"action_kind":1,"expires_at":"2999-01-01T00:00:00Z"}';
    assert.equal(verifyApprovalToken(forgeSignedToken(body, SECRET), SECRET).ok, false);
});

test("verify: expires_at present but non-string (number) REJECTED", () => {
    const body = '{"action_kind":"task_create","expires_at":99}';
    assert.equal(verifyApprovalToken(forgeSignedToken(body, SECRET), SECRET).ok, false);
});

// ── expiry field-range gates (each clamp in strictIsoEpochMs) ────────────────
test("verify: day=00 in expires_at REJECTED (day<1)", () => {
    const token = signApprovalToken(validPayload({ expires_at: "2999-01-00T00:00:00Z" }), SECRET);
    assert.equal(verifyApprovalToken(token, SECRET).ok, false);
});

test("verify: day=32 in expires_at REJECTED (day>31)", () => {
    const token = signApprovalToken(validPayload({ expires_at: "2999-01-32T00:00:00Z" }), SECRET);
    assert.equal(verifyApprovalToken(token, SECRET).ok, false);
});

test("verify: hour=24 in expires_at REJECTED (hour>23)", () => {
    const token = signApprovalToken(validPayload({ expires_at: "2999-01-01T24:00:00Z" }), SECRET);
    assert.equal(verifyApprovalToken(token, SECRET).ok, false);
});

test("verify: minute=60 in expires_at REJECTED (minute>59)", () => {
    const token = signApprovalToken(validPayload({ expires_at: "2999-01-01T00:60:00Z" }), SECRET);
    assert.equal(verifyApprovalToken(token, SECRET).ok, false);
});

test("verify: second=60 in expires_at REJECTED (second>59, no leap-second)", () => {
    const token = signApprovalToken(validPayload({ expires_at: "2999-01-01T00:00:60Z" }), SECRET);
    assert.equal(verifyApprovalToken(token, SECRET).ok, false);
});

test("verify: month=00 in expires_at REJECTED (month<1)", () => {
    const token = signApprovalToken(validPayload({ expires_at: "2999-00-01T00:00:00Z" }), SECRET);
    assert.equal(verifyApprovalToken(token, SECRET).ok, false);
});

test("verify: offset minutes=60 REJECTED (om>59)", () => {
    const token = signApprovalToken(validPayload({ expires_at: "2999-01-01T00:00:00+09:60" }), SECRET);
    assert.equal(verifyApprovalToken(token, SECRET).ok, false);
});

test("verify: NEGATIVE timezone offset accepted (future instant, sign branch)", () => {
    // Exercises the (charAt(0)==="-" ? -1 : 1) negative branch; -09:00 of a
    // 2999 instant is still far future.
    const token = signApprovalToken(validPayload({ expires_at: "2999-01-01T00:00:00-09:00" }), SECRET);
    assert.equal(verifyApprovalToken(token, SECRET).ok, true);
});

test("verify: 9-digit fractional seconds accepted (regex \\d{1,9}, ms = first 3)", () => {
    const token = signApprovalToken(validPayload({ expires_at: "2999-01-01T00:00:00.123456789Z" }), SECRET);
    assert.equal(verifyApprovalToken(token, SECRET).ok, true);
});

test("verify: lowercase 't' date/time separator REJECTED (strict uppercase T)", () => {
    const token = signApprovalToken(validPayload({ expires_at: "2999-01-01t00:00:00Z" }), SECRET);
    assert.equal(verifyApprovalToken(token, SECRET).ok, false);
});

test("verify: missing seconds component REJECTED (HH:MM only)", () => {
    const token = signApprovalToken(validPayload({ expires_at: "2999-01-01T00:00Z" }), SECRET);
    assert.equal(verifyApprovalToken(token, SECRET).ok, false);
});

test("verify: empty-string expires_at REJECTED (regex no-match)", () => {
    const token = signApprovalToken(validPayload({ expires_at: "" }), SECRET);
    assert.equal(verifyApprovalToken(token, SECRET).ok, false);
});

test("verify: whitespace-padded expires_at REJECTED (anchored regex)", () => {
    const token = signApprovalToken(validPayload({ expires_at: " 2999-01-01T00:00:00Z " }), SECRET);
    assert.equal(verifyApprovalToken(token, SECRET).ok, false);
});

// ── no-re-sign invariant: verify must never mutate / re-mint ─────────────────
test("verify: does NOT re-sign — input token is unchanged and reusable", () => {
    const token = signApprovalToken(validPayload(), SECRET);
    const before = token;
    const res = verifyApprovalToken(token, SECRET);
    assert.equal(res.ok, true);
    assert.equal(token, before); // string is immutable, but assert intent.
    // Re-verify the SAME token: still ok, byte-identical, never re-minted.
    assert.equal(verifyApprovalToken(token, SECRET).ok, true);
    // The verified payload, re-minted, reproduces the EXACT same token bytes —
    // proof that verify neither widened nor normalized the canonical form.
    assert.equal(signApprovalToken(res.payload as Record<string, unknown>, SECRET), token);
});

test("verify: returns a DISTINCT payload object on each call (no shared mutable state)", () => {
    const token = signApprovalToken(validPayload({ tenant_id: "tenant-corp-0001" }), SECRET);
    const a = verifyApprovalToken(token, SECRET);
    const b = verifyApprovalToken(token, SECRET);
    assert.equal(a.ok, true);
    assert.equal(b.ok, true);
    assert.notEqual(a.payload, b.payload, "each verify must JSON.parse a fresh object");
    assert.deepEqual(a.payload, b.payload);
});

// ════════════════════════════════════════════════════════════════════════════
// Edu⟂Corp separation — token carries (tenant_id, product); verify is agnostic,
// but a cross-product token still verifies as a TOKEN (separation is enforced
// downstream by the BE cross-check). Here we prove the payload survives intact
// so the BE can do its (tenant_id, product) cross-check.
// ════════════════════════════════════════════════════════════════════════════
test("separation: corp token payload preserves tenant_id+product for cross-check", () => {
    const token = signApprovalToken(
        validPayload({ tenant_id: "tenant-corp-0001", product: "corporate" }),
        SECRET,
    );
    const res = verifyApprovalToken(token, SECRET);
    assert.equal(res.payload?.tenant_id, "tenant-corp-0001");
    assert.equal(res.payload?.product, "corporate");
});

test("separation: edu token payload preserves tenant_id+product for cross-check", () => {
    const token = signApprovalToken(
        validPayload({ tenant_id: "tenant-edu-0001", product: "education", action_kind: "grading_commit" }),
        SECRET,
    );
    const res = verifyApprovalToken(token, SECRET);
    assert.equal(res.payload?.tenant_id, "tenant-edu-0001");
    assert.equal(res.payload?.product, "education");
});

// ════════════════════════════════════════════════════════════════════════════
// moatSecret() — env-driven, fail-closed
// ════════════════════════════════════════════════════════════════════════════
test("moatSecret: returns the secret when SHINRAI_MOAT_SECRET set and ≥32 chars", () => {
    withEnvSecret(SECRET, () => {
        assert.equal(moatSecret(), SECRET);
    });
});

test("moatSecret: returns null when unset (fail-closed, BE still boots)", () => {
    withEnvSecret(undefined, () => {
        assert.equal(moatSecret(), null);
    });
});

test("moatSecret: returns null when empty string (fail-closed)", () => {
    withEnvSecret("", () => {
        assert.equal(moatSecret(), null);
    });
});

test("moatSecret: THROWS when set but shorter than 32 chars", () => {
    withEnvSecret("short-secret", () => {
        assert.throws(() => moatSecret(), /at least 32 characters/);
    });
});

test("moatSecret: boundary — exactly 31 chars THROWS, exactly 32 chars OK", () => {
    withEnvSecret("a".repeat(31), () => {
        assert.throws(() => moatSecret(), /at least 32 characters/);
    });
    withEnvSecret("a".repeat(32), () => {
        assert.equal(moatSecret(), "a".repeat(32));
    });
});

// ════════════════════════════════════════════════════════════════════════════
// moatBootSelfTest() — round-trip + wrong-secret rejection
// ════════════════════════════════════════════════════════════════════════════
test("moatBootSelfTest: returns true with a valid secret", () => {
    withEnvSecret(SECRET, () => {
        assert.equal(moatBootSelfTest(), true);
    });
});

test("moatBootSelfTest: returns false (no-op) when secret unset", () => {
    withEnvSecret(undefined, () => {
        assert.equal(moatBootSelfTest(), false);
    });
});

test("moatBootSelfTest: returns false (no-op) when secret empty", () => {
    withEnvSecret("", () => {
        assert.equal(moatBootSelfTest(), false);
    });
});

test("moatBootSelfTest: THROWS via moatSecret when secret too short", () => {
    withEnvSecret("tooshort", () => {
        assert.throws(() => moatBootSelfTest(), /at least 32 characters/);
    });
});

test("moatBootSelfTest: uses the first frozen action kind for the throwaway token", () => {
    // Indirect proof: the self-test mints with APPROVAL_ACTION_KINDS[0]; if the
    // union were empty/broken the self-test would throw. Green means [0] is a
    // valid union member that verify accepts.
    withEnvSecret(SECRET, () => {
        assert.equal(moatBootSelfTest(), true);
        assert.equal(APPROVAL_ACTION_KINDS[0], "email_send_reply_draft");
    });
});
