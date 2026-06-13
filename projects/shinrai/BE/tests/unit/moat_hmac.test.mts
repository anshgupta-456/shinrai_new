/**
 * moat_hmac.test.mts — unit tests for the HMAC moat runtime
 *   (moat/hmac/agentApprovals.ts).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * This is the LOAD-BEARING source — the Node twin of approvals.py — that the
 * BE moat shim (src/lib/moat.ts) re-exports byte-intact. We test it directly
 * (not through the shim) to exercise every exported symbol and branch:
 *   · APPROVAL_ACTION_KINDS  — the frozen 10-member runtime mirror
 *   · NonStringScalarPayload — the error class
 *   · assertStringScalarPayload — recursive leaf/key validation + surrogate guard
 *   · signApprovalToken      — guard → canonicalJson → b64url → HMAC → "p.sig"
 *   · verifyApprovalToken    — recompute-over-received-string, fail-closed
 *
 * SHINRAI invariants exercised:
 *   #1 HMAC byte-parity / never-re-sign: verify recomputes HMAC over the
 *      RECEIVED b64url payload string; tampered sig / wrong secret REJECTED;
 *      a valid token round-trips and the token itself never appears mutated.
 *   #2 frozen union NEVER widens — exactly 10, exact members, out-of-union
 *      action_kind → { ok:false }.
 *   #5 fail-closed — malformed / expired / missing-secret / bad shape → ok:false.
 *   bilingual JA/EN — payload string leaves carry both scripts and round-trip.
 *
 * HERMETIC: the runtime is pure node:crypto (no network/db/fs/subprocess), so
 * nothing is mocked — there is no I/O. The only ambient input is Date.now();
 * to stay deterministic and avoid wall-clock flakiness, expiry assertions use
 * explicit far-future / far-past ISO timestamps and we additionally stub
 * Date.now to a fixed instant for the boundary tests (restored in afterEach).
 */
import { test, beforeEach, afterEach } from "node:test";
import assert from "node:assert/strict";
import { createHmac } from "node:crypto";

import {
    APPROVAL_ACTION_KINDS,
    NonStringScalarPayload,
    assertStringScalarPayload,
    signApprovalToken,
    verifyApprovalToken,
} from "../../../moat/hmac/agentApprovals.ts";

// ── helpers ──────────────────────────────────────────────────────────────────
const SECRET = "unit-test-moat-secret-0123456789abcdef"; // ≥32 chars
const SECRET_B = "unit-test-moat-secret-DIFFERENT-9876543210"; // wrong secret

/** Far-future strict ISO-8601 (Z form), always > a normal Date.now(). */
const FUTURE = "2999-01-01T00:00:00Z";
/** Far-past strict ISO-8601, always < Date.now(). */
const PAST = "2000-01-01T00:00:00Z";

/** A minimal valid mint payload (string leaves + boolean ok). */
function validPayload(extra: Record<string, unknown> = {}): Record<string, unknown> {
    return {
        action_kind: "email_send_reply_draft",
        expires_at: FUTURE,
        tenant_id: "tenant-corp-0001",
        product: "corporate",
        ...extra,
    };
}

// Reference canonicalJson re-implementation kept INTENTIONALLY separate from the
// source, used only to assert byte-shape of the b64url payload segment. It is a
// faithful mirror of the documented contract.
function refCanonical(value: unknown): string {
    if (typeof value === "string") {
        let out = '"';
        for (let i = 0; i < value.length; i += 1) {
            const ch = value.charAt(i);
            const code = value.charCodeAt(i);
            if (ch === '"') out += '\\"';
            else if (ch === "\\") out += "\\\\";
            else if (code === 0x08) out += "\\b";
            else if (code === 0x09) out += "\\t";
            else if (code === 0x0a) out += "\\n";
            else if (code === 0x0c) out += "\\f";
            else if (code === 0x0d) out += "\\r";
            else if (code < 0x20) out += "\\u00" + (code < 0x10 ? "0" : "") + code.toString(16);
            else out += ch;
        }
        return out + '"';
    }
    if (typeof value === "boolean") return value ? "true" : "false";
    if (Array.isArray(value)) return "[" + value.map(refCanonical).join(",") + "]";
    if (value !== null && typeof value === "object") {
        const rec = value as Record<string, unknown>;
        const keys = Object.keys(rec).sort((a, b) => {
            const pa = Array.from(a);
            const pb = Array.from(b);
            const n = Math.min(pa.length, pb.length);
            for (let i = 0; i < n; i += 1) {
                const ca = pa[i].codePointAt(0) || 0;
                const cb = pb[i].codePointAt(0) || 0;
                if (ca !== cb) return ca < cb ? -1 : 1;
            }
            return pa.length - pb.length;
        });
        return "{" + keys.map((k) => refCanonical(k) + ":" + refCanonical(rec[k])).join(",") + "}";
    }
    return "null";
}

/** Decode the payload half of a token back to an object. */
function decodePayload(token: string): unknown {
    const seg = token.slice(0, token.indexOf("."));
    return JSON.parse(Buffer.from(seg, "base64url").toString("utf8"));
}

// Deterministic Date.now control for boundary/expiry tests.
const realDateNow = Date.now;
beforeEach(() => {
    // 2500-06-01T00:00:00Z fixed "now" — between PAST and FUTURE.
    Date.now = () => Date.UTC(2500, 5, 1, 0, 0, 0);
});
afterEach(() => {
    Date.now = realDateNow;
});

// ════════════════════════════════════════════════════════════════════════════
// APPROVAL_ACTION_KINDS — the frozen union (invariant #2)
// ════════════════════════════════════════════════════════════════════════════
test("APPROVAL_ACTION_KINDS: exactly 10 members, exact set, no widening", () => {
    assert.equal(APPROVAL_ACTION_KINDS.length, 10);
    assert.deepEqual([...APPROVAL_ACTION_KINDS].sort(), [
        "calendar_create_event",
        "calendar_update_event",
        "email_send_new_draft",
        "email_send_reply_draft",
        "exam_publish",
        "grading_commit",
        "meeting_minutes_writeback",
        "task_create",
        "task_update",
        "vault_put",
    ]);
    // No duplicates.
    assert.equal(new Set(APPROVAL_ACTION_KINDS).size, 10);
});

// ════════════════════════════════════════════════════════════════════════════
// NonStringScalarPayload — the error class
// ════════════════════════════════════════════════════════════════════════════
test("NonStringScalarPayload: is an Error with correct name + message", () => {
    const e = new NonStringScalarPayload("boom");
    assert.ok(e instanceof Error);
    assert.ok(e instanceof NonStringScalarPayload);
    assert.equal(e.name, "NonStringScalarPayload");
    assert.equal(e.message, "boom");
});

// ════════════════════════════════════════════════════════════════════════════
// assertStringScalarPayload — happy paths
// ════════════════════════════════════════════════════════════════════════════
test("assertStringScalarPayload: accepts all-string flat object", () => {
    assert.doesNotThrow(() => assertStringScalarPayload({ a: "1", b: "two" }));
});

test("assertStringScalarPayload: accepts boolean leaves (vault_put dual_write:false)", () => {
    assert.doesNotThrow(() => assertStringScalarPayload({ dual_write: false, flag: true }));
});

test("assertStringScalarPayload: accepts nested objects + arrays of strings", () => {
    assert.doesNotThrow(() =>
        assertStringScalarPayload({
            outer: { inner: ["a", "b", "c"], leaf: "x" },
            list: [{ k: "v" }, { k: "w" }],
        }),
    );
});

test("assertStringScalarPayload: accepts empty object and empty array", () => {
    assert.doesNotThrow(() => assertStringScalarPayload({}));
    assert.doesNotThrow(() => assertStringScalarPayload({ arr: [] }));
});

test("assertStringScalarPayload: accepts bilingual JA + EN string leaves", () => {
    assert.doesNotThrow(() =>
        assertStringScalarPayload({
            subject_ja: "会議の議事録をお送りします",
            subject_en: "Sending the meeting minutes",
            emoji: "🦊", // astral — valid surrogate pair, must pass
        }),
    );
});

// ── reject branches (fail-closed, invariant #5) ───────────────────────────────
test("assertStringScalarPayload: rejects number leaf with key path", () => {
    assert.throws(
        () => assertStringScalarPayload({ count: 3 }),
        (e: unknown) => {
            assert.ok(e instanceof NonStringScalarPayload);
            assert.match((e as Error).message, /non-string scalar leaf at "count": number/);
            return true;
        },
    );
});

test("assertStringScalarPayload: rejects null leaf with key path + 'null' type", () => {
    assert.throws(
        () => assertStringScalarPayload({ maybe: null }),
        (e: unknown) => {
            assert.ok(e instanceof NonStringScalarPayload);
            assert.match((e as Error).message, /non-string scalar leaf at "maybe": null/);
            return true;
        },
    );
});

test("assertStringScalarPayload: rejects number nested in array with index path", () => {
    assert.throws(
        () => assertStringScalarPayload({ items: ["ok", 7] }),
        (e: unknown) => {
            assert.match((e as Error).message, /non-string scalar leaf at "items\[1\]": number/);
            return true;
        },
    );
});

test("assertStringScalarPayload: rejects deeply nested number with dotted path", () => {
    assert.throws(
        () => assertStringScalarPayload({ a: { b: { c: 0 } } }),
        (e: unknown) => {
            assert.match((e as Error).message, /non-string scalar leaf at "a\.b\.c": number/);
            return true;
        },
    );
});

test("assertStringScalarPayload: rejects top-level number ($ path)", () => {
    assert.throws(
        () => assertStringScalarPayload(42),
        (e: unknown) => {
            assert.match((e as Error).message, /non-string scalar leaf at "\$": number/);
            return true;
        },
    );
});

test("assertStringScalarPayload: rejects top-level null ($ path, 'null')", () => {
    assert.throws(
        () => assertStringScalarPayload(null),
        (e: unknown) => {
            assert.match((e as Error).message, /non-string scalar leaf at "\$": null/);
            return true;
        },
    );
});

test("assertStringScalarPayload: rejects undefined leaf (typeof undefined)", () => {
    assert.throws(
        () => assertStringScalarPayload({ x: undefined }),
        (e: unknown) => {
            assert.match((e as Error).message, /non-string scalar leaf at "x": undefined/);
            return true;
        },
    );
});

// ── lone-surrogate guard (cross-language unrepresentable, fail-closed) ─────────
test("assertStringScalarPayload: rejects lone high surrogate in string value", () => {
    const lone = "abc\uD800def"; // high surrogate not followed by low
    assert.throws(
        () => assertStringScalarPayload({ s: lone }),
        (e: unknown) => {
            assert.ok(e instanceof NonStringScalarPayload);
            assert.match((e as Error).message, /lone UTF-16 surrogate in string leaf at "s"/);
            return true;
        },
    );
});

test("assertStringScalarPayload: rejects lone low surrogate in string value", () => {
    const lone = "x\uDC00y"; // low surrogate with no preceding high
    assert.throws(
        () => assertStringScalarPayload({ s: lone }),
        (e: unknown) => {
            assert.match((e as Error).message, /lone UTF-16 surrogate in string leaf at "s"/);
            return true;
        },
    );
});

test("assertStringScalarPayload: rejects high surrogate at end of string", () => {
    const lone = "trail\uD834"; // high surrogate is final char → no pair
    assert.throws(() => assertStringScalarPayload({ s: lone }), NonStringScalarPayload);
});

test("assertStringScalarPayload: rejects lone surrogate in an OBJECT KEY", () => {
    const key = "bad\uD800key";
    const obj: Record<string, unknown> = {};
    obj[key] = "value";
    assert.throws(
        () => assertStringScalarPayload(obj),
        (e: unknown) => {
            assert.match((e as Error).message, /lone UTF-16 surrogate in object key at/);
            return true;
        },
    );
});

test("assertStringScalarPayload: accepts a VALID surrogate pair (astral char)", () => {
    // U+1D11E (𝄞) is one valid pair — must NOT be flagged as lone.
    assert.doesNotThrow(() => assertStringScalarPayload({ s: "𝄞" }));
});

test("assertStringScalarPayload: accepts adjacent valid pairs back-to-back", () => {
    assert.doesNotThrow(() => assertStringScalarPayload({ s: "😀😁" }));
});

// ════════════════════════════════════════════════════════════════════════════
// signApprovalToken — minting
// ════════════════════════════════════════════════════════════════════════════
test("signApprovalToken: produces a two-segment 'payload.sig' token", () => {
    const tok = signApprovalToken(validPayload(), SECRET);
    const parts = tok.split(".");
    assert.equal(parts.length, 2);
    assert.ok(parts[0].length > 0);
    assert.ok(parts[1].length > 0);
});

test("signApprovalToken: payload segment is b64url of canonical JSON (byte-shape)", () => {
    const payload = validPayload();
    const tok = signApprovalToken(payload, SECRET);
    const seg = tok.slice(0, tok.indexOf("."));
    const expected = Buffer.from(refCanonical(payload), "utf8").toString("base64url");
    assert.equal(seg, expected);
    // No base64 padding ('=') in b64url no-pad output.
    assert.ok(!seg.includes("="));
});

test("signApprovalToken: signature is HMAC-SHA256 over the b64url payload ASCII", () => {
    const payload = validPayload();
    const tok = signApprovalToken(payload, SECRET);
    const dot = tok.indexOf(".");
    const segPayload = tok.slice(0, dot);
    const segSig = tok.slice(dot + 1);
    const expectedSig = createHmac("sha256", SECRET).update(segPayload, "utf8").digest().toString("base64url");
    assert.equal(segSig, expectedSig);
});

test("signApprovalToken: deterministic — same payload+secret → identical token", () => {
    const a = signApprovalToken(validPayload(), SECRET);
    const b = signApprovalToken(validPayload(), SECRET);
    assert.equal(a, b);
});

test("signApprovalToken: key ORDER in input does not change token (canonical sort)", () => {
    const ordered = signApprovalToken(
        { action_kind: "task_create", expires_at: FUTURE, z: "1", a: "2" },
        SECRET,
    );
    const shuffled = signApprovalToken(
        { a: "2", expires_at: FUTURE, z: "1", action_kind: "task_create" },
        SECRET,
    );
    assert.equal(ordered, shuffled);
});

test("signApprovalToken: different secret → different signature", () => {
    const tokA = signApprovalToken(validPayload(), SECRET);
    const tokB = signApprovalToken(validPayload(), SECRET_B);
    assert.notEqual(tokA, tokB);
    // payload segment identical, only sig differs
    assert.equal(tokA.slice(0, tokA.indexOf(".")), tokB.slice(0, tokB.indexOf(".")));
});

test("signApprovalToken: bilingual JA payload round-trips through canonicalisation", () => {
    const payload = validPayload({ body: "本日の会議の議事録です。Hello." });
    const tok = signApprovalToken(payload, SECRET);
    const decoded = decodePayload(tok) as Record<string, unknown>;
    assert.equal(decoded.body, "本日の会議の議事録です。Hello.");
});

test("signApprovalToken: applies the string-scalar guard FIRST (rejects numbers)", () => {
    assert.throws(() => signApprovalToken({ action_kind: "task_create", n: 5 }, SECRET), NonStringScalarPayload);
});

test("signApprovalToken: rejects lone-surrogate payload before signing", () => {
    assert.throws(() => signApprovalToken({ action_kind: "task_create", s: "x\uD800" }, SECRET), NonStringScalarPayload);
});

// ════════════════════════════════════════════════════════════════════════════
// sign → verify round trip (invariant #1)
// ════════════════════════════════════════════════════════════════════════════
test("round-trip: minted token verifies with the same secret and returns payload", () => {
    const payload = validPayload();
    const tok = signApprovalToken(payload, SECRET);
    const res = verifyApprovalToken(tok, SECRET);
    assert.equal(res.ok, true);
    assert.ok(res.payload);
    assert.equal(res.payload!.action_kind, "email_send_reply_draft");
    assert.equal(res.payload!.expires_at, FUTURE);
    assert.deepEqual(res.payload, payload);
});

test("round-trip: every frozen action_kind mints + verifies", () => {
    for (const kind of APPROVAL_ACTION_KINDS) {
        const tok = signApprovalToken({ action_kind: kind, expires_at: FUTURE }, SECRET);
        const res = verifyApprovalToken(tok, SECRET);
        assert.equal(res.ok, true, `kind ${kind} should verify`);
    }
});

test("round-trip: bilingual JA+EN payload verifies and preserves both scripts", () => {
    const payload = validPayload({ subject: "請求書 / Invoice", note: "🦊 fox" });
    const tok = signApprovalToken(payload, SECRET);
    const res = verifyApprovalToken(tok, SECRET);
    assert.equal(res.ok, true);
    assert.equal(res.payload!.subject, "請求書 / Invoice");
    assert.equal(res.payload!.note, "🦊 fox");
});

// ════════════════════════════════════════════════════════════════════════════
// verifyApprovalToken — never re-signs; tamper / wrong-secret rejection
// ════════════════════════════════════════════════════════════════════════════
test("verify: wrong secret REJECTED (invariant #1)", () => {
    const tok = signApprovalToken(validPayload(), SECRET);
    assert.deepEqual(verifyApprovalToken(tok, SECRET_B), { ok: false });
});

test("verify: tampered signature segment REJECTED", () => {
    const tok = signApprovalToken(validPayload(), SECRET);
    const dot = tok.indexOf(".");
    const sig = tok.slice(dot + 1);
    // flip first char of sig deterministically to a different b64url char
    const flipped = (sig[0] === "A" ? "B" : "A") + sig.slice(1);
    const tampered = tok.slice(0, dot + 1) + flipped;
    assert.deepEqual(verifyApprovalToken(tampered, SECRET), { ok: false });
});

test("verify: tampered PAYLOAD segment REJECTED (sig no longer matches)", () => {
    const tok = signApprovalToken(validPayload(), SECRET);
    const dot = tok.indexOf(".");
    // Re-encode a different payload but keep the OLD signature.
    const otherPayload = Buffer.from(refCanonical(validPayload({ tenant_id: "tenant-edu-0001" })), "utf8").toString(
        "base64url",
    );
    const forged = otherPayload + "." + tok.slice(dot + 1);
    assert.deepEqual(verifyApprovalToken(forged, SECRET), { ok: false });
});

test("verify: does NOT re-sign — recomputes over RECEIVED b64url string", () => {
    // Mint with a payload whose canonical form is X. Hand-craft a token whose
    // payload segment is a DIFFERENT (but still valid-JSON) byte string than the
    // canonical serialization, and sign THAT string. Verify must accept it,
    // because it recomputes over the received bytes (never re-serializes).
    const customPayloadJson = '{"action_kind":"task_create","expires_at":"' + FUTURE + '","z":"1","a":"2"}';
    // Note: keys NOT sorted; a re-serializing verifier would compute a different
    // canonical and reject. The real verifier signs the literal received segment.
    const seg = Buffer.from(customPayloadJson, "utf8").toString("base64url");
    const sig = createHmac("sha256", SECRET).update(seg, "utf8").digest().toString("base64url");
    const tok = seg + "." + sig;
    const res = verifyApprovalToken(tok, SECRET);
    assert.equal(res.ok, true);
    // payload parsed back with the original (unsorted) key set intact
    assert.equal(res.payload!.z, "1");
    assert.equal(res.payload!.a, "2");
});

// ── token-shape fail-closed branches (invariant #5) ───────────────────────────
test("verify: non-string token REJECTED", () => {
    assert.deepEqual(verifyApprovalToken(123 as unknown as string, SECRET), { ok: false });
    assert.deepEqual(verifyApprovalToken(null as unknown as string, SECRET), { ok: false });
    assert.deepEqual(verifyApprovalToken(undefined as unknown as string, SECRET), { ok: false });
});

test("verify: non-string secret REJECTED", () => {
    const tok = signApprovalToken(validPayload(), SECRET);
    assert.deepEqual(verifyApprovalToken(tok, 123 as unknown as string), { ok: false });
});

test("verify: empty secret REJECTED", () => {
    const tok = signApprovalToken(validPayload(), SECRET);
    assert.deepEqual(verifyApprovalToken(tok, ""), { ok: false });
});

test("verify: token with no dot REJECTED", () => {
    assert.deepEqual(verifyApprovalToken("nodothere", SECRET), { ok: false });
});

test("verify: token starting with dot (empty payload) REJECTED", () => {
    assert.deepEqual(verifyApprovalToken(".sig", SECRET), { ok: false });
});

test("verify: token ending with dot (empty sig) REJECTED", () => {
    assert.deepEqual(verifyApprovalToken("payload.", SECRET), { ok: false });
});

test("verify: token with TWO dots REJECTED", () => {
    assert.deepEqual(verifyApprovalToken("a.b.c", SECRET), { ok: false });
});

test("verify: empty string token REJECTED", () => {
    assert.deepEqual(verifyApprovalToken("", SECRET), { ok: false });
});

test("verify: signature of wrong LENGTH REJECTED (length-mismatch branch)", () => {
    const tok = signApprovalToken(validPayload(), SECRET);
    const dot = tok.indexOf(".");
    const shortSig = tok.slice(dot + 1, dot + 5); // truncated sig, different length
    assert.deepEqual(verifyApprovalToken(tok.slice(0, dot + 1) + shortSig, SECRET), { ok: false });
});

test("verify: payload that is valid sig but non-JSON REJECTED", () => {
    const seg = Buffer.from("this is not json", "utf8").toString("base64url");
    const sig = createHmac("sha256", SECRET).update(seg, "utf8").digest().toString("base64url");
    assert.deepEqual(verifyApprovalToken(seg + "." + sig, SECRET), { ok: false });
});

test("verify: payload that is a JSON ARRAY REJECTED (must be object)", () => {
    const seg = Buffer.from("[1,2,3]", "utf8").toString("base64url");
    const sig = createHmac("sha256", SECRET).update(seg, "utf8").digest().toString("base64url");
    assert.deepEqual(verifyApprovalToken(seg + "." + sig, SECRET), { ok: false });
});

test("verify: payload that is JSON null REJECTED", () => {
    const seg = Buffer.from("null", "utf8").toString("base64url");
    const sig = createHmac("sha256", SECRET).update(seg, "utf8").digest().toString("base64url");
    assert.deepEqual(verifyApprovalToken(seg + "." + sig, SECRET), { ok: false });
});

test("verify: payload that is a JSON string scalar REJECTED", () => {
    const seg = Buffer.from('"hi"', "utf8").toString("base64url");
    const sig = createHmac("sha256", SECRET).update(seg, "utf8").digest().toString("base64url");
    assert.deepEqual(verifyApprovalToken(seg + "." + sig, SECRET), { ok: false });
});

// ── action_kind branch (invariant #2) ─────────────────────────────────────────
function signRaw(obj: unknown, secret = SECRET): string {
    const seg = Buffer.from(JSON.stringify(obj), "utf8").toString("base64url");
    const sig = createHmac("sha256", secret).update(seg, "utf8").digest().toString("base64url");
    return seg + "." + sig;
}

test("verify: missing action_kind REJECTED", () => {
    assert.deepEqual(verifyApprovalToken(signRaw({ expires_at: FUTURE }), SECRET), { ok: false });
});

test("verify: non-string action_kind REJECTED", () => {
    assert.deepEqual(verifyApprovalToken(signRaw({ action_kind: 1, expires_at: FUTURE }), SECRET), { ok: false });
});

test("verify: action_kind NOT in the frozen union REJECTED (no widening)", () => {
    assert.deepEqual(
        verifyApprovalToken(signRaw({ action_kind: "delete_all_tenants", expires_at: FUTURE }), SECRET),
        { ok: false },
    );
});

test("verify: action_kind that is a near-miss of a real kind REJECTED", () => {
    assert.deepEqual(
        verifyApprovalToken(signRaw({ action_kind: "email_send", expires_at: FUTURE }), SECRET),
        { ok: false },
    );
});

// ── expires_at branch (invariant #5) ──────────────────────────────────────────
test("verify: missing expires_at REJECTED", () => {
    assert.deepEqual(verifyApprovalToken(signRaw({ action_kind: "task_create" }), SECRET), { ok: false });
});

test("verify: non-string expires_at REJECTED", () => {
    assert.deepEqual(
        verifyApprovalToken(signRaw({ action_kind: "task_create", expires_at: 9999 }), SECRET),
        { ok: false },
    );
});

test("verify: EXPIRED token (past timestamp) REJECTED", () => {
    const tok = signRaw({ action_kind: "task_create", expires_at: PAST });
    assert.deepEqual(verifyApprovalToken(tok, SECRET), { ok: false });
});

test("verify: expiry EXACTLY at Date.now() REJECTED (<= boundary)", () => {
    // Date.now is stubbed to 2500-06-01T00:00:00Z in beforeEach.
    const nowIso = "2500-06-01T00:00:00Z";
    const tok = signRaw({ action_kind: "task_create", expires_at: nowIso });
    assert.deepEqual(verifyApprovalToken(tok, SECRET), { ok: false });
});

test("verify: expiry one ms after Date.now() ACCEPTED (> boundary)", () => {
    const justAfter = "2500-06-01T00:00:00.001Z";
    const tok = signRaw({ action_kind: "task_create", expires_at: justAfter });
    assert.equal(verifyApprovalToken(tok, SECRET).ok, true);
});

// ── strict ISO-8601 parsing (deterministic, mirror of Python) ─────────────────
test("verify: rejects timezone-LESS timestamp (TZ required)", () => {
    const tok = signRaw({ action_kind: "task_create", expires_at: "2999-01-01T00:00:00" });
    assert.deepEqual(verifyApprovalToken(tok, SECRET), { ok: false });
});

test("verify: rejects date-only timestamp", () => {
    const tok = signRaw({ action_kind: "task_create", expires_at: "2999-01-01" });
    assert.deepEqual(verifyApprovalToken(tok, SECRET), { ok: false });
});

test("verify: rejects space-separated (non-T) timestamp", () => {
    const tok = signRaw({ action_kind: "task_create", expires_at: "2999-01-01 00:00:00Z" });
    assert.deepEqual(verifyApprovalToken(tok, SECRET), { ok: false });
});

test("verify: rejects month=13 (out-of-range)", () => {
    const tok = signRaw({ action_kind: "task_create", expires_at: "2999-13-01T00:00:00Z" });
    assert.deepEqual(verifyApprovalToken(tok, SECRET), { ok: false });
});

test("verify: rejects month=00 (out-of-range)", () => {
    const tok = signRaw({ action_kind: "task_create", expires_at: "2999-00-01T00:00:00Z" });
    assert.deepEqual(verifyApprovalToken(tok, SECRET), { ok: false });
});

test("verify: rejects day=32 (out-of-range)", () => {
    const tok = signRaw({ action_kind: "task_create", expires_at: "2999-01-32T00:00:00Z" });
    assert.deepEqual(verifyApprovalToken(tok, SECRET), { ok: false });
});

test("verify: rejects day=00 (out-of-range)", () => {
    const tok = signRaw({ action_kind: "task_create", expires_at: "2999-01-00T00:00:00Z" });
    assert.deepEqual(verifyApprovalToken(tok, SECRET), { ok: false });
});

test("verify: rejects hour=24 (out-of-range)", () => {
    const tok = signRaw({ action_kind: "task_create", expires_at: "2999-01-01T24:00:00Z" });
    assert.deepEqual(verifyApprovalToken(tok, SECRET), { ok: false });
});

test("verify: rejects minute=60 (out-of-range)", () => {
    const tok = signRaw({ action_kind: "task_create", expires_at: "2999-01-01T00:60:00Z" });
    assert.deepEqual(verifyApprovalToken(tok, SECRET), { ok: false });
});

test("verify: rejects second=60 (out-of-range, no leap-second admit)", () => {
    const tok = signRaw({ action_kind: "task_create", expires_at: "2999-01-01T00:00:60Z" });
    assert.deepEqual(verifyApprovalToken(tok, SECRET), { ok: false });
});

test("verify: ACCEPTS hour=23 minute=59 second=59 (upper valid bounds)", () => {
    const tok = signRaw({ action_kind: "task_create", expires_at: "2999-12-31T23:59:59Z" });
    assert.equal(verifyApprovalToken(tok, SECRET).ok, true);
});

test("verify: ACCEPTS fractional seconds (.fff)", () => {
    const tok = signRaw({ action_kind: "task_create", expires_at: "2999-01-01T00:00:00.123Z" });
    assert.equal(verifyApprovalToken(tok, SECRET).ok, true);
});

test("verify: ACCEPTS positive UTC offset", () => {
    const tok = signRaw({ action_kind: "task_create", expires_at: "2999-01-01T00:00:00+09:00" });
    assert.equal(verifyApprovalToken(tok, SECRET).ok, true);
});

test("verify: ACCEPTS negative UTC offset", () => {
    const tok = signRaw({ action_kind: "task_create", expires_at: "2999-01-01T00:00:00-05:00" });
    assert.equal(verifyApprovalToken(tok, SECRET).ok, true);
});

test("verify: rejects offset hour out-of-range (+24:00)", () => {
    const tok = signRaw({ action_kind: "task_create", expires_at: "2999-01-01T00:00:00+24:00" });
    assert.deepEqual(verifyApprovalToken(tok, SECRET), { ok: false });
});

test("verify: rejects offset minute out-of-range (+00:60)", () => {
    const tok = signRaw({ action_kind: "task_create", expires_at: "2999-01-01T00:00:00+00:60" });
    assert.deepEqual(verifyApprovalToken(tok, SECRET), { ok: false });
});

test("verify: rejects garbage string for expires_at", () => {
    const tok = signRaw({ action_kind: "task_create", expires_at: "not-a-date" });
    assert.deepEqual(verifyApprovalToken(tok, SECRET), { ok: false });
});

test("verify: offset is applied — same instant via Z and +09:00 both compared to now", () => {
    // 2500-06-01T09:00:00+09:00 == 2500-06-01T00:00:00Z == stubbed now → <= now → REJECT.
    const tok = signRaw({ action_kind: "task_create", expires_at: "2500-06-01T09:00:00+09:00" });
    assert.deepEqual(verifyApprovalToken(tok, SECRET), { ok: false });
    // One minute later in that offset → strictly after now → ACCEPT.
    const tok2 = signRaw({ action_kind: "task_create", expires_at: "2500-06-01T09:01:00+09:00" });
    assert.equal(verifyApprovalToken(tok2, SECRET).ok, true);
});

test("verify: a payload with extra string fields still verifies (passthrough)", () => {
    const payload = validPayload({ recipient: "boss@example.co.jp", body_ja: "承知しました。" });
    const tok = signApprovalToken(payload, SECRET);
    const res = verifyApprovalToken(tok, SECRET);
    assert.equal(res.ok, true);
    assert.equal(res.payload!.recipient, "boss@example.co.jp");
    assert.equal(res.payload!.body_ja, "承知しました。");
});

// ── token-never-mutated property (invariant #1 — no re-sign side effects) ──────
test("verify: does not mutate the token string it is given", () => {
    const tok = signApprovalToken(validPayload(), SECRET);
    const before = tok;
    verifyApprovalToken(tok, SECRET);
    assert.equal(tok, before);
});

// ════════════════════════════════════════════════════════════════════════════
// ADVERSARIAL GAP-FILL (coverage critic) — added cases for untested branches.
// All assertions are strict; source is never modified.
// ════════════════════════════════════════════════════════════════════════════

// ── assertStringScalarPayload: top-level scalar/container branches ─────────────
test("assertStringScalarPayload: accepts a TOP-LEVEL string (not just objects)", () => {
    assert.doesNotThrow(() => assertStringScalarPayload("just-a-string"));
});

test("assertStringScalarPayload: accepts a TOP-LEVEL boolean", () => {
    assert.doesNotThrow(() => assertStringScalarPayload(true));
    assert.doesNotThrow(() => assertStringScalarPayload(false));
});

test("assertStringScalarPayload: accepts a TOP-LEVEL array of strings", () => {
    assert.doesNotThrow(() => assertStringScalarPayload(["a", "b", "本"]));
});

test("assertStringScalarPayload: rejects a TOP-LEVEL array containing a number (index path)", () => {
    assert.throws(
        () => assertStringScalarPayload(["ok", 9]),
        (e: unknown) => {
            assert.ok(e instanceof NonStringScalarPayload);
            assert.match((e as Error).message, /non-string scalar leaf at "\[1\]": number/);
            return true;
        },
    );
});

test("assertStringScalarPayload: rejects BigInt leaf (typeof bigint)", () => {
    assert.throws(
        () => assertStringScalarPayload({ big: 10n }),
        (e: unknown) => {
            assert.ok(e instanceof NonStringScalarPayload);
            assert.match((e as Error).message, /non-string scalar leaf at "big": bigint/);
            return true;
        },
    );
});

test("assertStringScalarPayload: rejects a function leaf (typeof function)", () => {
    assert.throws(
        () => assertStringScalarPayload({ fn: () => 1 }),
        (e: unknown) => {
            assert.match((e as Error).message, /non-string scalar leaf at "fn": function/);
            return true;
        },
    );
});

test("assertStringScalarPayload: rejects NaN leaf as 'number' (NaN is typeof number)", () => {
    assert.throws(
        () => assertStringScalarPayload({ n: Number.NaN }),
        (e: unknown) => {
            assert.match((e as Error).message, /non-string scalar leaf at "n": number/);
            return true;
        },
    );
});

// ── lone-surrogate guard: array-index path + low surrogate in key + emoji-then-lone
test("assertStringScalarPayload: rejects lone surrogate INSIDE AN ARRAY (index path reported)", () => {
    assert.throws(
        () => assertStringScalarPayload({ arr: ["fine", "bad\uD800"] }),
        (e: unknown) => {
            assert.ok(e instanceof NonStringScalarPayload);
            assert.match((e as Error).message, /lone UTF-16 surrogate in string leaf at "arr\[1\]"/);
            return true;
        },
    );
});

test("assertStringScalarPayload: rejects lone LOW surrogate in an OBJECT KEY", () => {
    const key = "k\uDC00ey";
    const obj: Record<string, unknown> = {};
    obj[key] = "v";
    assert.throws(
        () => assertStringScalarPayload(obj),
        (e: unknown) => {
            assert.match((e as Error).message, /lone UTF-16 surrogate in object key at/);
            return true;
        },
    );
});

test("assertStringScalarPayload: high surrogate followed by NON-low char is lone", () => {
    // \uD800 followed by 'A' (not a low surrogate) → must be flagged.
    assert.throws(
        () => assertStringScalarPayload({ s: "\uD800A" }),
        NonStringScalarPayload,
    );
});

test("assertStringScalarPayload: valid pair THEN lone surrogate still rejected (loop continues)", () => {
    // First a valid astral pair (😀 = 😀), then a dangling high surrogate.
    assert.throws(
        () => assertStringScalarPayload({ s: "😀\uD800" }),
        (e: unknown) => {
            assert.match((e as Error).message, /lone UTF-16 surrogate in string leaf/);
            return true;
        },
    );
});

test("assertStringScalarPayload: nested key path retains lone-surrogate location (dotted)", () => {
    // A lone surrogate inside a nested object KEY should report a dotted key path.
    const bad = "x\uD800";
    const inner: Record<string, unknown> = {};
    inner[bad] = "v";
    assert.throws(
        () => assertStringScalarPayload({ outer: inner }),
        (e: unknown) => {
            assert.match((e as Error).message, /lone UTF-16 surrogate in object key at "outer\./);
            return true;
        },
    );
});

// ── canonicalJson byte-shape via the b64url payload (string escaping rules) ────
test("signApprovalToken: control chars escape per contract (\\b\\t\\n\\f\\r + \\u00xx)", () => {
    // Build a payload whose value contains every short-escape control char plus a
    // generic <0x20 char (0x01 → ) and verify the canonical byte shape.
    const value = "\b\t\n\f\r";
    const payload = { action_kind: "task_create", expires_at: FUTURE, ctl: value };
    const tok = signApprovalToken(payload, SECRET);
    const seg = tok.slice(0, tok.indexOf("."));
    const expected = Buffer.from(refCanonical(payload), "utf8").toString("base64url");
    assert.equal(seg, expected);
    // Decoded canonical JSON must contain the literal escapes, not raw bytes.
    const canonical = Buffer.from(seg, "base64url").toString("utf8");
    assert.ok(canonical.includes("\\b\\t\\n\\f\\r"));
    assert.ok(canonical.includes("\\u0001"));
    assert.ok(canonical.includes("\\u001f"));
});

test("signApprovalToken: backslash and quote in value are escaped; solidus is NOT", () => {
    const payload = { action_kind: "task_create", expires_at: FUTURE, s: 'a"b\\c/d' };
    const tok = signApprovalToken(payload, SECRET);
    const seg = tok.slice(0, tok.indexOf("."));
    const canonical = Buffer.from(seg, "base64url").toString("utf8");
    assert.ok(canonical.includes('a\\"b\\\\c/d'), "quote+backslash escaped, slash raw");
    // The token still round-trips with the original value intact.
    const res = verifyApprovalToken(tok, SECRET);
    assert.equal(res.payload!.s, 'a"b\\c/d');
});

test("signApprovalToken: ASTRAL object KEY sorts by code POINT (not UTF-16 code unit)", () => {
    // 𝄞 (U+1D11E, code point 0x1D11E) is GREATER than 'z' (U+007A) by code point,
    // but its leading UTF-16 unit \uD834 (0xD834) is also > 'z'. To make the
    // distinction bite we pair an astral key against a BMP key in the surrogate
    // range region is impossible with plain chars, so we assert ordering parity
    // with the reference canonical (code-point sort) which the source mirrors.
    const payload = {
        action_kind: "task_create",
        expires_at: FUTURE,
        "𝄞": "astral",
        z: "bmp",
        a: "first",
    };
    const tok = signApprovalToken(payload, SECRET);
    const seg = tok.slice(0, tok.indexOf("."));
    const expected = Buffer.from(refCanonical(payload), "utf8").toString("base64url");
    assert.equal(seg, expected, "source key sort must match code-point reference");
    // And the resulting token verifies (astral key is valid surrogate pair).
    assert.equal(verifyApprovalToken(tok, SECRET).ok, true);
});

test("signApprovalToken: nested object keys are recursively sorted (canonical)", () => {
    const a = signApprovalToken(
        { action_kind: "task_create", expires_at: FUTURE, o: { z: "1", a: "2", m: "3" } },
        SECRET,
    );
    const b = signApprovalToken(
        { action_kind: "task_create", expires_at: FUTURE, o: { m: "3", a: "2", z: "1" } },
        SECRET,
    );
    assert.equal(a, b);
});

// ── verify: type-tolerance beyond the two checked fields (documents the surface)
test("verify: a hand-signed token with a NUMERIC extra field still verifies", () => {
    // verify only constrains action_kind + expires_at; it does NOT re-run the
    // string-scalar guard. A token minted out-of-band (signRaw) with a numeric
    // leaf therefore verifies — the guard is a MINT-side invariant only.
    const tok = signRaw({ action_kind: "task_create", expires_at: FUTURE, count: 7 });
    const res = verifyApprovalToken(tok, SECRET);
    assert.equal(res.ok, true);
    assert.equal(res.payload!.count, 7);
});

test("verify: token whose only dot is the FIRST char ('.x') REJECTED (dot<=0)", () => {
    const sig = createHmac("sha256", SECRET).update("", "utf8").digest().toString("base64url");
    assert.deepEqual(verifyApprovalToken("." + sig, SECRET), { ok: false });
});

test("verify: lone-dot token '.' REJECTED", () => {
    assert.deepEqual(verifyApprovalToken(".", SECRET), { ok: false });
});

test("verify: signature using standard base64 (+/=) instead of b64url REJECTED", () => {
    // Craft a payload whose b64url sig differs from standard base64 (contains +/-).
    const payload = validPayload();
    const tok = signApprovalToken(payload, SECRET);
    const dot = tok.indexOf(".");
    const seg = tok.slice(0, dot);
    // Standard-base64 of the SAME HMAC digest (may contain '+' '/' '=').
    const stdSig = createHmac("sha256", SECRET).update(seg, "utf8").digest().toString("base64");
    if (stdSig === tok.slice(dot + 1)) {
        // Extremely unlikely (would mean no +,/,= differences) — skip silently.
        return;
    }
    assert.deepEqual(verifyApprovalToken(seg + "." + stdSig, SECRET), { ok: false });
});

// ── strictIsoEpochMs: civil-days correctness (Jan/Feb branch, leap day, offset min)
test("verify: Feb 29 on a leap year (2800) ACCEPTED — month<=2 civil-days branch", () => {
    // 2800 is a leap year (div by 400) and is AFTER the stubbed now (2500-06-01),
    // so it exercises the month<=2 (year-1) civil-days branch as a future instant.
    const tok = signRaw({ action_kind: "task_create", expires_at: "2800-02-29T00:00:00Z" });
    assert.equal(verifyApprovalToken(tok, SECRET).ok, true);
});

test("verify: a January date (month<=2 branch) computes a future instant correctly", () => {
    // Jan 2 2800 — exercises mp = month+9 path; must be a valid future instant.
    const tok = signRaw({ action_kind: "task_create", expires_at: "2800-01-02T12:34:56Z" });
    assert.equal(verifyApprovalToken(tok, SECRET).ok, true);
});

test("verify: offset MINUTES are applied (+05:30 half-hour zone)", () => {
    // 2500-06-01T05:30:00+05:30 == 2500-06-01T00:00:00Z == stubbed now → <= now → REJECT.
    const eq = signRaw({ action_kind: "task_create", expires_at: "2500-06-01T05:30:00+05:30" });
    assert.deepEqual(verifyApprovalToken(eq, SECRET), { ok: false });
    // One minute later in that zone → strictly after now → ACCEPT.
    const after = signRaw({ action_kind: "task_create", expires_at: "2500-06-01T05:31:00+05:30" });
    assert.equal(verifyApprovalToken(after, SECRET).ok, true);
});

test("verify: negative offset shifts instant LATER in UTC (sign handling)", () => {
    // 2500-05-31T19:00:00-05:00 == 2500-06-01T00:00:00Z == now → REJECT.
    const eq = signRaw({ action_kind: "task_create", expires_at: "2500-05-31T19:00:00-05:00" });
    assert.deepEqual(verifyApprovalToken(eq, SECRET), { ok: false });
    const after = signRaw({ action_kind: "task_create", expires_at: "2500-05-31T19:00:01-05:00" });
    assert.equal(verifyApprovalToken(after, SECRET).ok, true);
});

test("verify: fractional seconds beyond 3 digits TRUNCATE to ms (no rounding-up flip)", () => {
    // .000999 → 0 ms (first 3 digits "000"). At exactly now → REJECT (proves no
    // accidental round-up to >now).
    const tok = signRaw({ action_kind: "task_create", expires_at: "2500-06-01T00:00:00.000999Z" });
    assert.deepEqual(verifyApprovalToken(tok, SECRET), { ok: false });
    // .001 → 1 ms after now → ACCEPT.
    const tok2 = signRaw({ action_kind: "task_create", expires_at: "2500-06-01T00:00:00.001Z" });
    assert.equal(verifyApprovalToken(tok2, SECRET).ok, true);
});

test("verify: single-digit field rejected by strict \\d{2} regex (2999-1-01)", () => {
    const tok = signRaw({ action_kind: "task_create", expires_at: "2999-1-01T00:00:00Z" });
    assert.deepEqual(verifyApprovalToken(tok, SECRET), { ok: false });
});

test("verify: 5-digit year rejected (regex anchors to exactly 4)", () => {
    const tok = signRaw({ action_kind: "task_create", expires_at: "12999-01-01T00:00:00Z" });
    assert.deepEqual(verifyApprovalToken(tok, SECRET), { ok: false });
});

test("verify: leading/trailing whitespace around timestamp REJECTED (anchored regex)", () => {
    const lead = signRaw({ action_kind: "task_create", expires_at: " 2999-01-01T00:00:00Z" });
    const trail = signRaw({ action_kind: "task_create", expires_at: "2999-01-01T00:00:00Z " });
    assert.deepEqual(verifyApprovalToken(lead, SECRET), { ok: false });
    assert.deepEqual(verifyApprovalToken(trail, SECRET), { ok: false });
});

test("verify: lowercase 't' separator REJECTED (must be uppercase T)", () => {
    const tok = signRaw({ action_kind: "task_create", expires_at: "2999-01-01t00:00:00Z" });
    assert.deepEqual(verifyApprovalToken(tok, SECRET), { ok: false });
});

test("verify: lowercase 'z' zone REJECTED (must be uppercase Z)", () => {
    const tok = signRaw({ action_kind: "task_create", expires_at: "2999-01-01T00:00:00z" });
    assert.deepEqual(verifyApprovalToken(tok, SECRET), { ok: false });
});

test("verify: offset without colon (+0900) REJECTED", () => {
    const tok = signRaw({ action_kind: "task_create", expires_at: "2999-01-01T00:00:00+0900" });
    assert.deepEqual(verifyApprovalToken(tok, SECRET), { ok: false });
});

test("verify: empty payload object REJECTED (no action_kind)", () => {
    assert.deepEqual(verifyApprovalToken(signRaw({}), SECRET), { ok: false });
});

// ── Edu⟂Corp ns separation (invariant #3): tenant/product are passthrough payload
test("round-trip: edu tenant/product payload round-trips with fields intact", () => {
    const payload = {
        action_kind: "grading_commit",
        expires_at: FUTURE,
        tenant_id: "tenant-edu-0001",
        product: "education",
        rubric_ja: "採点基準",
    };
    const tok = signApprovalToken(payload, SECRET);
    const res = verifyApprovalToken(tok, SECRET);
    assert.equal(res.ok, true);
    assert.equal(res.payload!.tenant_id, "tenant-edu-0001");
    assert.equal(res.payload!.product, "education");
    assert.equal(res.payload!.rubric_ja, "採点基準");
});

test("verify: a corp-minted token does NOT verify under a different secret (cross-deploy wall)", () => {
    // Defense-in-depth: even valid corp payload shape fails under another secret.
    const corp = signApprovalToken(
        { action_kind: "email_send_new_draft", expires_at: FUTURE, tenant_id: "tenant-corp-0001", product: "corporate" },
        SECRET,
    );
    assert.deepEqual(verifyApprovalToken(corp, SECRET_B), { ok: false });
});

// ── never-leak: the minted token's SIGNATURE is not derivable without the secret
test("signApprovalToken: signature changes if a single payload byte changes (sig binds payload)", () => {
    const a = signApprovalToken(validPayload({ x: "a" }), SECRET);
    const b = signApprovalToken(validPayload({ x: "b" }), SECRET);
    assert.notEqual(a.slice(a.indexOf(".")), b.slice(b.indexOf(".")));
});

test("verify: result payload is the SAME object identity returned (parsed), with ok flag", () => {
    const tok = signApprovalToken(validPayload(), SECRET);
    const res = verifyApprovalToken(tok, SECRET);
    assert.equal(res.ok, true);
    assert.equal(typeof res.payload, "object");
    // A rejected verify must NOT carry a payload field.
    assert.deepEqual(verifyApprovalToken(tok, SECRET_B), { ok: false });
    assert.equal("payload" in verifyApprovalToken(tok, SECRET_B), false);
});

test("verify: whitespace-only secret of length>=1 still attempts (not empty-rejected)", () => {
    // secret.length===0 is the only secret guard; a single space is length 1.
    // Sign and verify with the same space secret → must round-trip.
    const tok = signApprovalToken(validPayload(), " ");
    assert.equal(verifyApprovalToken(tok, " ").ok, true);
    // But the canonical empty secret is rejected.
    assert.deepEqual(verifyApprovalToken(tok, ""), { ok: false });
});
