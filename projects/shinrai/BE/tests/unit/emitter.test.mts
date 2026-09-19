/**
 * emitter.test.mts — unit tests for the ONE SSE serializer (src/events/emitter.ts).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Covers every exported symbol of src/events/emitter.ts:
 *   · class SseEmitter
 *       - constructor (writeHead + SSE_HEADERS, flushHeaders guard, socket "close" wiring)
 *       - emit()  — seq/ts stamping, fail-closed validation, write, seq monotonicity,
 *                   no-op after close, no-op after socket close, caller object not mutated
 *       - ping()  — comment heartbeat, no-op after close
 *       - close() — ends stream, idempotent
 *   · function sse() — convenience binder returns a wired SseEmitter
 *
 * SHINRAI invariants exercised:
 *   #1 MOAT — a malformed/over-trimmed approval_draft frame THROWS server-side and is
 *      NEVER written to the socket (the moat token guard lives at the emitter wire edge).
 *   #5 FAIL-CLOSED — any invalid frame throws BEFORE anything reaches the socket; one bad
 *      frame in a sequence does not advance seq and writes nothing.
 *   bilingual JA/EN — JA + EN payloads round-trip byte-intact through the serializer.
 *
 * HERMETIC: the emitter only touches an Express `Response`. We supply a pure in-memory
 * FakeResponse double — no network/db/fs/subprocess. Date.now()/new Date() is the only
 * ambient input; we assert ts is a valid ISO string (and optionally freeze it via a
 * saved/restored global Date) rather than depending on a specific wall-clock value, so
 * tests are deterministic regardless of the clock.
 */
import { test } from "node:test";
import assert from "node:assert/strict";

import { SseEmitter, sse } from "../../src/events/emitter.ts";
import type { ShinraiEvent } from "../../../events/protocol.ts";
import { MalformedShinraiEvent } from "../../../events/protocol.ts";

// ── the in-memory Response double ────────────────────────────────────────────
// Mirrors the surface emitter.ts actually touches: writeHead, flushHeaders, on,
// write, end. Records everything for assertion. No real I/O.
interface WriteHeadCall {
    status: number;
    headers: Record<string, string>;
}
class FakeResponse {
    writeHeadCalls: WriteHeadCall[] = [];
    flushHeadersCalled = 0;
    writes: string[] = [];
    ended = false;
    endCalls = 0;
    // map of event-name → registered callbacks (we only use "close")
    listeners: Record<string, Array<() => void>> = {};
    // toggles to simulate non-Node test doubles missing optional methods
    private readonly hasFlush: boolean;
    private readonly hasOn: boolean;

    constructor(opts: { hasFlush?: boolean; hasOn?: boolean } = {}) {
        this.hasFlush = opts.hasFlush ?? true;
        this.hasOn = opts.hasOn ?? true;
        if (!this.hasFlush) {
            // emulate a double that simply does not expose flushHeaders
            (this as unknown as { flushHeaders?: unknown }).flushHeaders = undefined;
        }
        if (!this.hasOn) {
            (this as unknown as { on?: unknown }).on = undefined;
        }
    }

    writeHead(status: number, headers: Record<string, string>): this {
        this.writeHeadCalls.push({ status, headers });
        return this;
    }
    flushHeaders(): void {
        this.flushHeadersCalled += 1;
    }
    on(event: string, cb: () => void): this {
        (this.listeners[event] ??= []).push(cb);
        return this;
    }
    write(chunk: string): boolean {
        if (this.ended) {
            throw new Error("write-after-end: the emitter wrote to a closed socket");
        }
        this.writes.push(chunk);
        return true;
    }
    end(): void {
        this.ended = true;
        this.endCalls += 1;
    }

    /** Fire the socket "close" event the way Node would. */
    fireClose(): void {
        for (const cb of this.listeners["close"] ?? []) cb();
    }
}

function mkRes(opts?: { hasFlush?: boolean; hasOn?: boolean }): FakeResponse {
    return new FakeResponse(opts);
}

/** Parse the single JSON payload out of a `data: <json>\n\n` SSE frame. */
function parseFrame(frame: string): Record<string, unknown> {
    assert.ok(frame.startsWith("data: "), `frame must start with "data: ": ${frame}`);
    assert.ok(frame.endsWith("\n\n"), `frame must end with double newline: ${JSON.stringify(frame)}`);
    const json = frame.slice("data: ".length, -2);
    return JSON.parse(json) as Record<string, unknown>;
}

/** All data frames (filters out ping comment frames). */
function dataFrames(res: FakeResponse): string[] {
    return res.writes.filter((w) => w.startsWith("data: "));
}

// A minimal always-valid event template.
function okEvent(): ShinraiEvent {
    return { type: "run_started", run_id: "run-1" } as ShinraiEvent;
}

// ── constructor ──────────────────────────────────────────────────────────────

test("constructor writes 200 + the exact SSE headers", () => {
    const res = mkRes();
    new SseEmitter(res as never);
    assert.equal(res.writeHeadCalls.length, 1);
    const { status, headers } = res.writeHeadCalls[0]!;
    assert.equal(status, 200);
    assert.equal(headers["Content-Type"], "text/event-stream; charset=utf-8");
    assert.equal(headers["Cache-Control"], "no-store, no-transform");
    assert.equal(headers["Connection"], "keep-alive");
    assert.equal(headers["X-Accel-Buffering"], "no");
});

test("constructor: Cache-Control is no-store (invariant — no cross-tenant proxy replay)", () => {
    const res = mkRes();
    new SseEmitter(res as never);
    const cc = res.writeHeadCalls[0]!.headers["Cache-Control"];
    assert.match(cc!, /no-store/);
});

test("constructor calls flushHeaders when present", () => {
    const res = mkRes();
    new SseEmitter(res as never);
    assert.equal(res.flushHeadersCalled, 1);
});

test("constructor registers a socket close listener when .on is present", () => {
    const res = mkRes();
    new SseEmitter(res as never);
    assert.ok((res.listeners["close"]?.length ?? 0) >= 1);
});

test("constructor tolerates a double without flushHeaders (no throw)", () => {
    const res = mkRes({ hasFlush: false });
    assert.doesNotThrow(() => new SseEmitter(res as never));
    // still wrote headers
    assert.equal(res.writeHeadCalls.length, 1);
});

test("constructor tolerates a double without .on (no throw, no listener)", () => {
    const res = mkRes({ hasOn: false });
    assert.doesNotThrow(() => new SseEmitter(res as never));
    assert.equal(res.listeners["close"], undefined);
});

test("constructor tolerates a double missing BOTH flushHeaders and on", () => {
    const res = mkRes({ hasFlush: false, hasOn: false });
    assert.doesNotThrow(() => new SseEmitter(res as never));
    assert.equal(res.writeHeadCalls.length, 1);
});

// ── emit: happy path ───────────────────────────────────────────────────────

test("emit writes a single well-formed `data: <json>\\n\\n` frame", () => {
    const res = mkRes();
    const em = new SseEmitter(res as never);
    em.emit(okEvent());
    assert.equal(res.writes.length, 1);
    const frame = res.writes[0]!;
    assert.ok(frame.startsWith("data: "));
    assert.ok(frame.endsWith("\n\n"));
    const payload = parseFrame(frame);
    assert.equal(payload["type"], "run_started");
    assert.equal(payload["run_id"], "run-1");
});

test("emit stamps seq starting at 0 and ts as an ISO-8601 string", () => {
    const res = mkRes();
    const em = new SseEmitter(res as never);
    em.emit(okEvent());
    const p = parseFrame(res.writes[0]!);
    assert.equal(p["seq"], 0);
    assert.equal(typeof p["ts"], "string");
    // round-trips to a real Date and re-serializes identically (ISO canonical)
    const ts = p["ts"] as string;
    assert.equal(new Date(ts).toISOString(), ts);
});

test("emit assigns monotone increasing seq across frames (0,1,2)", () => {
    const res = mkRes();
    const em = new SseEmitter(res as never);
    em.emit(okEvent());
    em.emit(okEvent());
    em.emit(okEvent());
    const seqs = dataFrames(res).map((f) => parseFrame(f)["seq"]);
    assert.deepEqual(seqs, [0, 1, 2]);
});

test("emit does NOT mutate the caller's event object (idempotent template re-emit)", () => {
    const res = mkRes();
    const em = new SseEmitter(res as never);
    const template = okEvent();
    em.emit(template);
    em.emit(template);
    // caller object stays pristine — no seq/ts leaked back onto it
    assert.equal((template as unknown as Record<string, unknown>)["seq"], undefined);
    assert.equal((template as unknown as Record<string, unknown>)["ts"], undefined);
    // but the two wire frames carry distinct seqs
    const seqs = dataFrames(res).map((f) => parseFrame(f)["seq"]);
    assert.deepEqual(seqs, [0, 1]);
});

test("emit preserves a caller-supplied seq? only as overwritten by the emitter", () => {
    const res = mkRes();
    const em = new SseEmitter(res as never);
    // producer pre-stamped seq=999; the emitter must overwrite with its own monotone seq
    em.emit({ type: "run_started", run_id: "x", seq: 999 } as ShinraiEvent);
    const p = parseFrame(res.writes[0]!);
    assert.equal(p["seq"], 0);
});

// ── emit: bilingual + payload fidelity ───────────────────────────────────────

test("emit round-trips bilingual JA+EN content byte-intact (no auto-translate, no mangling)", () => {
    const res = mkRes();
    const em = new SseEmitter(res as never);
    const content = "本日の会議の議事録 — Today's meeting minutes 〜 信頼 (TRUST)";
    em.emit({ type: "message", role: "assistant", content } as ShinraiEvent);
    const p = parseFrame(res.writes[0]!);
    assert.equal(p["content"], content);
});

test("emit JSON-escapes embedded newlines/quotes so the SSE frame boundary stays intact", () => {
    const res = mkRes();
    const em = new SseEmitter(res as never);
    // a delta containing the SSE frame terminator must NOT split the frame
    em.emit({ type: "text_delta", delta: 'line1\n\nline2 "quoted"' } as ShinraiEvent);
    // exactly one frame written, terminated by exactly one \n\n at the end
    assert.equal(res.writes.length, 1);
    const frame = res.writes[0]!;
    // there is exactly one frame-terminating \n\n (the trailing one)
    assert.equal(frame.indexOf("\n\n"), frame.length - 2);
    const p = parseFrame(frame);
    assert.equal(p["delta"], 'line1\n\nline2 "quoted"');
});

// ── emit: fail-closed validation (the wire-safety net) ───────────────────────

test("emit THROWS MalformedShinraiEvent on an unknown event type and writes NOTHING", () => {
    const res = mkRes();
    const em = new SseEmitter(res as never);
    assert.throws(
        () => em.emit({ type: "totally_not_a_frame" } as unknown as ShinraiEvent),
        MalformedShinraiEvent,
    );
    assert.equal(res.writes.length, 0);
});

test("emit THROWS on a missing required field (run_started without run_id) and writes NOTHING", () => {
    const res = mkRes();
    const em = new SseEmitter(res as never);
    assert.throws(
        () => em.emit({ type: "run_started" } as unknown as ShinraiEvent),
        MalformedShinraiEvent,
    );
    assert.equal(res.writes.length, 0);
});

test("emit MOAT: an approval_draft missing required fields THROWS before any socket write (fail-closed)", () => {
    const res = mkRes();
    const em = new SseEmitter(res as never);
    // a malformed approval frame — the moat token guard sits at the emitter edge
    assert.throws(
        () =>
            em.emit({
                type: "approval_draft",
                draft_id: "d1",
                action_kind: "email_send_new_draft",
                title: "件名",
                // summary + expires_at missing → must throw
            } as unknown as ShinraiEvent),
        MalformedShinraiEvent,
    );
    assert.equal(res.writes.length, 0);
});

test("emit MOAT: a well-formed approval_draft serializes (token field is allowed but caller-omitted on SSE)", () => {
    const res = mkRes();
    const em = new SseEmitter(res as never);
    em.emit({
        type: "approval_draft",
        draft_id: "d1",
        action_kind: "email_send_new_draft",
        title: "送信の承認 — Approve send",
        summary: "顧客へメール送信 / send mail to customer",
        expires_at: "2999-01-01T00:00:00Z",
    } as ShinraiEvent);
    const p = parseFrame(res.writes[0]!);
    assert.equal(p["type"], "approval_draft");
    // the emitter does not invent a token; what the caller omits stays omitted
    assert.equal(p["token"], undefined);
});

test("emit does NOT advance seq when validation throws (the bad frame is invisible to ordering)", () => {
    const res = mkRes();
    const em = new SseEmitter(res as never);
    em.emit(okEvent()); // seq 0 ✓
    assert.throws(() => em.emit({ type: "bogus" } as unknown as ShinraiEvent));
    em.emit(okEvent()); // must be seq 1 (NOT 2 — the throw did not consume a seq)
    const seqs = dataFrames(res).map((f) => parseFrame(f)["seq"]);
    assert.deepEqual(seqs, [0, 1]);
});

test("emit rejects a non-object frame (null) fail-closed", () => {
    const res = mkRes();
    const em = new SseEmitter(res as never);
    assert.throws(() => em.emit(null as unknown as ShinraiEvent), MalformedShinraiEvent);
    assert.equal(res.writes.length, 0);
});

test("emit rejects an array frame fail-closed", () => {
    const res = mkRes();
    const em = new SseEmitter(res as never);
    assert.throws(() => em.emit([] as unknown as ShinraiEvent), MalformedShinraiEvent);
    assert.equal(res.writes.length, 0);
});

// ── emit: closed semantics ───────────────────────────────────────────────────

test("emit is a no-op after close() — nothing written, no throw", () => {
    const res = mkRes();
    const em = new SseEmitter(res as never);
    em.close();
    assert.doesNotThrow(() => em.emit(okEvent()));
    assert.equal(dataFrames(res).length, 0);
});

test("emit is a no-op after the socket fires 'close' (client navigated away)", () => {
    const res = mkRes();
    const em = new SseEmitter(res as never);
    res.fireClose(); // socket died; run keeps going server-side but emit() no-ops
    assert.doesNotThrow(() => em.emit(okEvent()));
    assert.equal(dataFrames(res).length, 0);
});

test("emit after socket close does NOT even validate (no throw on a malformed frame post-close)", () => {
    const res = mkRes();
    const em = new SseEmitter(res as never);
    res.fireClose();
    // closed short-circuit happens BEFORE assertShinraiEvent — a bad frame must not throw
    assert.doesNotThrow(() => em.emit({ type: "garbage" } as unknown as ShinraiEvent));
    assert.equal(res.writes.length, 0);
});

test("frames emitted BEFORE socket close are written; frames after are dropped", () => {
    const res = mkRes();
    const em = new SseEmitter(res as never);
    em.emit(okEvent());
    em.emit(okEvent());
    res.fireClose();
    em.emit(okEvent());
    assert.equal(dataFrames(res).length, 2);
});

// ── ping ─────────────────────────────────────────────────────────────────────

test("ping writes a comment heartbeat frame `: ping\\n\\n`", () => {
    const res = mkRes();
    const em = new SseEmitter(res as never);
    em.ping();
    assert.equal(res.writes.length, 1);
    assert.equal(res.writes[0], ": ping\n\n");
});

test("ping comment frame is NOT a data frame (FE decodes only data:)", () => {
    const res = mkRes();
    const em = new SseEmitter(res as never);
    em.ping();
    assert.equal(dataFrames(res).length, 0);
});

test("ping is a no-op after close()", () => {
    const res = mkRes();
    const em = new SseEmitter(res as never);
    em.close();
    assert.doesNotThrow(() => em.ping());
    assert.equal(res.writes.length, 0);
});

test("ping is a no-op after the socket fires 'close'", () => {
    const res = mkRes();
    const em = new SseEmitter(res as never);
    res.fireClose();
    em.ping();
    assert.equal(res.writes.length, 0);
});

test("ping does not consume an emit seq", () => {
    const res = mkRes();
    const em = new SseEmitter(res as never);
    em.emit(okEvent()); // seq 0
    em.ping();
    em.emit(okEvent()); // seq 1
    const seqs = dataFrames(res).map((f) => parseFrame(f)["seq"]);
    assert.deepEqual(seqs, [0, 1]);
});

// ── close ────────────────────────────────────────────────────────────────────

test("close() ends the underlying response stream", () => {
    const res = mkRes();
    const em = new SseEmitter(res as never);
    em.close();
    assert.equal(res.ended, true);
    assert.equal(res.endCalls, 1);
});

test("close() is idempotent — end() called at most once", () => {
    const res = mkRes();
    const em = new SseEmitter(res as never);
    em.close();
    em.close();
    em.close();
    assert.equal(res.endCalls, 1);
});

test("close() after a socket 'close' event does NOT call end() again (already closed)", () => {
    const res = mkRes();
    const em = new SseEmitter(res as never);
    res.fireClose(); // sets closed = true via listener
    em.close();
    // already flagged closed → close() short-circuits, end() never called
    assert.equal(res.endCalls, 0);
});

test("emit and ping after close() never write-after-end (no socket write on dead stream)", () => {
    const res = mkRes();
    const em = new SseEmitter(res as never);
    em.close();
    // FakeResponse.write throws on write-after-end; these must NOT reach write()
    assert.doesNotThrow(() => {
        em.emit(okEvent());
        em.ping();
    });
});

// ── sse() convenience binder ─────────────────────────────────────────────────

test("sse() returns an SseEmitter instance bound to the response", () => {
    const res = mkRes();
    const em = sse(res as never);
    assert.ok(em instanceof SseEmitter);
    // it ran the constructor → headers written
    assert.equal(res.writeHeadCalls.length, 1);
});

test("sse() result emits frames just like a directly-constructed emitter", () => {
    const res = mkRes();
    const em = sse(res as never);
    em.emit(okEvent());
    const p = parseFrame(res.writes[0]!);
    assert.equal(p["type"], "run_started");
    assert.equal(p["seq"], 0);
});

// ══════════════════════════════════════════════════════════════════════════
// ADDED BY COVERAGE CRITIC — gaps the original 37 missed.
// Never weakens an existing assertion; never modifies the source.
// ══════════════════════════════════════════════════════════════════════════

// ── MOAT boundary: WHERE the token strip actually happens ────────────────────
// The original suite proved the emitter does not INVENT a token. It did NOT pin
// the load-bearing fact: the emitter does {...ev} and serializes whatever the
// caller passed — it is NOT the token-stripper. The wire-safety contract (token
// omitted on SSE) is the CALLER's responsibility (the approval_draft producer),
// not the emitter's. Pin the real behavior so any silent future change (the
// emitter starting/stopping stripping) is caught, and the responsibility line
// stays explicit. This is the strongest honest statement of sacred invariant #1
// at THIS layer.
test("MOAT boundary: emitter does NOT strip a caller-supplied token (caller owns omission)", () => {
    const res = mkRes();
    const em = new SseEmitter(res as never);
    em.emit({
        type: "approval_draft",
        draft_id: "d1",
        action_kind: "email_send_new_draft",
        title: "件名",
        summary: "本文 / body",
        expires_at: "2999-01-01T00:00:00Z",
        token: "v1.HMAC-SECRET-DO-NOT-LEAK",
    } as ShinraiEvent);
    const p = parseFrame(res.writes[0]!);
    // Documented reality: a token the caller leaves in IS serialized. The strip
    // is enforced upstream (the producer omits it), NOT here. If this ever
    // changes, this test fails loudly — making the invariant boundary visible.
    assert.equal(p["token"], "v1.HMAC-SECRET-DO-NOT-LEAK");
});

test("MOAT: emitter NEVER re-signs / mutates the token (byte-intact passthrough — invariant #1)", () => {
    const res = mkRes();
    const em = new SseEmitter(res as never);
    const token = "v1.eyJhbGciOiJIUzI1NiJ9.payload.aGVyZS1pcy10aGUtc2lnbmF0dXJl==";
    em.emit({
        type: "approval_draft",
        draft_id: "d1",
        action_kind: "email_send_new_draft",
        title: "t",
        summary: "s",
        expires_at: "2999-01-01T00:00:00Z",
        token,
    } as ShinraiEvent);
    const p = parseFrame(res.writes[0]!);
    // exact byte-for-byte equality — emitter must not canonicalize/re-encode it
    assert.equal(p["token"], token);
});

// ── message: the role-discriminant throw branch (protocol §message) ──────────
test("emit THROWS on a message with role !== 'assistant' (the bus only carries assistant turns)", () => {
    const res = mkRes();
    const em = new SseEmitter(res as never);
    assert.throws(
        () => em.emit({ type: "message", role: "user", content: "hi" } as unknown as ShinraiEvent),
        MalformedShinraiEvent,
    );
    assert.equal(res.writes.length, 0);
});

test("emit THROWS on a message missing content (required string field)", () => {
    const res = mkRes();
    const em = new SseEmitter(res as never);
    assert.throws(
        () => em.emit({ type: "message", role: "assistant" } as unknown as ShinraiEvent),
        MalformedShinraiEvent,
    );
    assert.equal(res.writes.length, 0);
});

test("emit accepts a message with an empty-string content (empty IS a valid string)", () => {
    const res = mkRes();
    const em = new SseEmitter(res as never);
    em.emit({ type: "message", role: "assistant", content: "" } as ShinraiEvent);
    const p = parseFrame(res.writes[0]!);
    assert.equal(p["content"], "");
    assert.equal(p["role"], "assistant");
});

// ── TRUST / citations (agent_sources): the whole validation lane was untested ─
test("emit agent_sources serializes a well-formed citation array (TRUST surface, EN+JA titles)", () => {
    const res = mkRes();
    const em = new SseEmitter(res as never);
    em.emit({
        type: "agent_sources",
        citations: [
            {
                ref: 1,
                document_id: "doc-1",
                title: "契約書 / Contract",
                chunk_id: "c-1",
                chunk_index: 0,
                page_start: 1,
                page_end: 1,
                char_start: 0,
                char_end: 42,
                evidence_type: "chunk",
                quote: "契約書の抜粋 / contract excerpt",
            },
        ],
        trust_score: 0.97,
    } as ShinraiEvent);
    const p = parseFrame(res.writes[0]!);
    const cites = p["citations"] as Array<Record<string, unknown>>;
    assert.equal(cites.length, 1);
    assert.equal(cites[0]!["ref"], 1);
    assert.equal(cites[0]!["title"], "契約書 / Contract");
    // The quote is what the FE anchors the TRUST overlay to. This assertion used to be on
    // a `bbox` field that `AnswerCitation` does not carry — the fixture had invented it,
    // and the emitter passed it through as an unknown extra, so the test proved nothing
    // about the wire.
    assert.equal(cites[0]!["quote"], "契約書の抜粋 / contract excerpt");
});

test("emit agent_sources carries table evidence with its page anchor (TRUST degradation)", () => {
    const res = mkRes();
    const em = new SseEmitter(res as never);
    em.emit({
        type: "agent_sources",
        citations: [
            {
                ref: 1,
                document_id: "doc-1",
                title: "xlsx table",
                chunk_id: "t-1",
                chunk_index: 3,
                page_start: 2,
                page_end: 2,
                char_start: 0,
                char_end: 0,
                evidence_type: "table",
                table_index: 0,
                quote: "表の抜粋 / table excerpt",
            },
        ],
    } as ShinraiEvent);
    const p = parseFrame(res.writes[0]!);
    const cites = p["citations"] as Array<Record<string, unknown>>;
    // Degradation is expressed by the page span and the quote, not by a nullable bbox:
    // a table citation resolves on those alone and is never gated on anything finer.
    assert.equal(cites[0]!["page_start"], 2);
    assert.equal(cites[0]!["quote"], "表の抜粋 / table excerpt");
    assert.equal(cites[0]!["evidence_type"], "table");
});

test("emit THROWS when agent_sources.citations is not an array (fail-closed)", () => {
    const res = mkRes();
    const em = new SseEmitter(res as never);
    assert.throws(
        () => em.emit({ type: "agent_sources", citations: "nope" } as unknown as ShinraiEvent),
        MalformedShinraiEvent,
    );
    assert.equal(res.writes.length, 0);
});

test("emit THROWS when a citation is not an object", () => {
    const res = mkRes();
    const em = new SseEmitter(res as never);
    assert.throws(
        () => em.emit({ type: "agent_sources", citations: [42] } as unknown as ShinraiEvent),
        MalformedShinraiEvent,
    );
    assert.equal(res.writes.length, 0);
});

test("emit THROWS when a citation has an invalid evidence_type (not chunk|table)", () => {
    const res = mkRes();
    const em = new SseEmitter(res as never);
    assert.throws(
        () =>
            em.emit({
                type: "agent_sources",
                citations: [
                    {
                        ref: 1,
                        document_id: "d",
                        chunk_id: "c",
                        evidence_type: "image",
                    },
                ],
            } as unknown as ShinraiEvent),
        MalformedShinraiEvent,
    );
    assert.equal(res.writes.length, 0);
});

test("emit THROWS when a citation has a non-numeric ref (the [n] anchor must be a number)", () => {
    const res = mkRes();
    const em = new SseEmitter(res as never);
    assert.throws(
        () =>
            em.emit({
                type: "agent_sources",
                citations: [
                    {
                        ref: "1",
                        document_id: "d",
                        chunk_id: "c",
                        evidence_type: "chunk",
                    },
                ],
            } as unknown as ShinraiEvent),
        MalformedShinraiEvent,
    );
    assert.equal(res.writes.length, 0);
});

test("emit agent_sources with an empty citations array is valid (a grounded-but-uncited turn)", () => {
    const res = mkRes();
    const em = new SseEmitter(res as never);
    em.emit({ type: "agent_sources", citations: [] } as ShinraiEvent);
    const p = parseFrame(res.writes[0]!);
    assert.deepEqual(p["citations"], []);
});

// ── agent_plan: step-array validation lane (untested) ────────────────────────
test("emit agent_plan serializes well-formed steps", () => {
    const res = mkRes();
    const em = new SseEmitter(res as never);
    em.emit({
        type: "agent_plan",
        steps: [
            { id: "s1", label: "情報収集 / gather", persona: "inbox", status: "active" },
            { id: "s2", label: "produce", persona: "calendar", status: "pending" },
        ],
    } as ShinraiEvent);
    const p = parseFrame(res.writes[0]!);
    assert.equal((p["steps"] as unknown[]).length, 2);
});

test("emit THROWS when agent_plan.steps is not an array", () => {
    const res = mkRes();
    const em = new SseEmitter(res as never);
    assert.throws(
        () => em.emit({ type: "agent_plan", steps: {} } as unknown as ShinraiEvent),
        MalformedShinraiEvent,
    );
    assert.equal(res.writes.length, 0);
});

test("emit THROWS when an agent_plan step is missing a required field (status)", () => {
    const res = mkRes();
    const em = new SseEmitter(res as never);
    assert.throws(
        () =>
            em.emit({
                type: "agent_plan",
                steps: [{ id: "s1", label: "x", persona: "inbox" }],
            } as unknown as ShinraiEvent),
        MalformedShinraiEvent,
    );
    assert.equal(res.writes.length, 0);
});

test("emit THROWS when an agent_plan step is a non-object", () => {
    const res = mkRes();
    const em = new SseEmitter(res as never);
    assert.throws(
        () => em.emit({ type: "agent_plan", steps: ["nope"] } as unknown as ShinraiEvent),
        MalformedShinraiEvent,
    );
    assert.equal(res.writes.length, 0);
});

// ── tool_call_done: the boolean + number required-field lanes (untested) ──────
test("emit tool_call_done serializes with ok=true and a numeric elapsed_ms", () => {
    const res = mkRes();
    const em = new SseEmitter(res as never);
    em.emit({
        type: "tool_call_done",
        tool_id: "t1",
        name: "shinrai_search_brain",
        ok: true,
        elapsed_ms: 123,
    } as ShinraiEvent);
    const p = parseFrame(res.writes[0]!);
    assert.equal(p["ok"], true);
    assert.equal(p["elapsed_ms"], 123);
});

test("emit tool_call_done with ok=false serializes (a tool failure is NOT a fatal run error)", () => {
    const res = mkRes();
    const em = new SseEmitter(res as never);
    em.emit({
        type: "tool_call_done",
        tool_id: "t1",
        name: "shinrai_search_brain",
        ok: false,
        elapsed_ms: 5,
    } as ShinraiEvent);
    const p = parseFrame(res.writes[0]!);
    assert.equal(p["ok"], false);
});

test("emit THROWS when tool_call_done.ok is not a boolean (truthy string rejected)", () => {
    const res = mkRes();
    const em = new SseEmitter(res as never);
    assert.throws(
        () =>
            em.emit({
                type: "tool_call_done",
                tool_id: "t1",
                name: "n",
                ok: "true",
                elapsed_ms: 5,
            } as unknown as ShinraiEvent),
        MalformedShinraiEvent,
    );
    assert.equal(res.writes.length, 0);
});

test("emit THROWS when tool_call_done.elapsed_ms is missing (required number)", () => {
    const res = mkRes();
    const em = new SseEmitter(res as never);
    assert.throws(
        () =>
            em.emit({
                type: "tool_call_done",
                tool_id: "t1",
                name: "n",
                ok: true,
            } as unknown as ShinraiEvent),
        MalformedShinraiEvent,
    );
    assert.equal(res.writes.length, 0);
});

// ── numeric-field hardening: reqNum rejects NaN/Infinity (Number.isFinite) ────
test("emit THROWS when a required number field is NaN (reqNum is finite-only)", () => {
    const res = mkRes();
    const em = new SseEmitter(res as never);
    assert.throws(
        () => em.emit({ type: "thinking_summary", duration_ms: NaN } as unknown as ShinraiEvent),
        MalformedShinraiEvent,
    );
    assert.equal(res.writes.length, 0);
});

test("emit THROWS when a required number field is Infinity", () => {
    const res = mkRes();
    const em = new SseEmitter(res as never);
    assert.throws(
        () => em.emit({ type: "budget_exceeded", limit: Infinity } as unknown as ShinraiEvent),
        MalformedShinraiEvent,
    );
    assert.equal(res.writes.length, 0);
});

test("emit THROWS when a number field is given as a numeric string", () => {
    const res = mkRes();
    const em = new SseEmitter(res as never);
    assert.throws(
        () => em.emit({ type: "compacted", tokens_before: "10", tokens_after: 5 } as unknown as ShinraiEvent),
        MalformedShinraiEvent,
    );
    assert.equal(res.writes.length, 0);
});

// ── run_error: the FAIL-CLOSED fatal frame (invariant #5) — was untested ──────
test("emit run_error serializes (fatal turn frame; run_id optional, code+message required)", () => {
    const res = mkRes();
    const em = new SseEmitter(res as never);
    em.emit({ type: "run_error", code: "E_BRAIN_DOWN", message: "Brain unreachable / 接続不可" } as ShinraiEvent);
    const p = parseFrame(res.writes[0]!);
    assert.equal(p["type"], "run_error");
    assert.equal(p["code"], "E_BRAIN_DOWN");
    assert.equal(p["message"], "Brain unreachable / 接続不可");
});

test("emit THROWS on run_error missing code or message (fail-closed)", () => {
    const res = mkRes();
    const em = new SseEmitter(res as never);
    assert.throws(
        () => em.emit({ type: "run_error", code: "E" } as unknown as ShinraiEvent),
        MalformedShinraiEvent,
    );
    assert.equal(res.writes.length, 0);
});

// ── clarify_request (P9·2): mid-run question frame — was untested ────────────
test("emit clarify_request serializes its required fields + optional choices", () => {
    const res = mkRes();
    const em = new SseEmitter(res as never);
    em.emit({
        type: "clarify_request",
        run_id: "r1",
        clarify_id: "q1",
        question: "どの会議室ですか？ / Which room?",
        choices: ["A", "B"],
    } as ShinraiEvent);
    const p = parseFrame(res.writes[0]!);
    assert.equal(p["clarify_id"], "q1");
    assert.deepEqual(p["choices"], ["A", "B"]);
});

test("emit THROWS on clarify_request missing question", () => {
    const res = mkRes();
    const em = new SseEmitter(res as never);
    assert.throws(
        () => em.emit({ type: "clarify_request", run_id: "r", clarify_id: "q" } as unknown as ShinraiEvent),
        MalformedShinraiEvent,
    );
    assert.equal(res.writes.length, 0);
});

// ── remaining union members: happy-path serialization (breadth coverage) ──────
test("emit serializes the remaining transparency/mesh frames (breadth over the union)", () => {
    const res = mkRes();
    const em = new SseEmitter(res as never);
    const frames: ShinraiEvent[] = [
        { type: "run_finished", run_id: "r" } as ShinraiEvent,
        { type: "thinking_delta", delta: "考え中" } as ShinraiEvent,
        { type: "thinking_summary", duration_ms: 1200, summary: "done" } as ShinraiEvent,
        { type: "tool_call_start", tool_id: "t", name: "search", why: "理由" } as ShinraiEvent,
        { type: "tool_progress", tool_id: "t", name: "search", note: "進行中", pct: 50 } as ShinraiEvent,
        { type: "agent_handover", from_persona: "inbox", to_persona: "calendar", reason: "時間が必要" } as ShinraiEvent,
        { type: "agent_plan_step", id: "s1", status: "done" } as ShinraiEvent,
        { type: "citation_verification", ref: 1, status: "supported", trust_score: 0.9 } as ShinraiEvent,
        { type: "approval_resolved", draft_id: "d1", outcome: "approved" } as ShinraiEvent,
        { type: "memories_used", count: 3 } as ShinraiEvent,
        { type: "model_fallback", from: "genius", to: "fallback", reason: "timeout" } as ShinraiEvent,
        { type: "compacted", tokens_before: 100, tokens_after: 40 } as ShinraiEvent,
        { type: "budget_exceeded", limit: 8192 } as ShinraiEvent,
        { type: "ui_control", action: "refetch", target: "calendar" } as ShinraiEvent,
    ];
    for (const f of frames) em.emit(f);
    const got = dataFrames(res).map((fr) => parseFrame(fr)["type"]);
    assert.deepEqual(got, frames.map((f) => (f as unknown as Record<string, unknown>)["type"]));
    // seqs are still 0..n-1 contiguous across the whole batch
    const seqs = dataFrames(res).map((fr) => parseFrame(fr)["seq"]);
    assert.deepEqual(seqs, frames.map((_, i) => i));
});

// ── envelope hardening: caller-supplied non-finite seq is overwritten cleanly ─
test("emit overwrites a caller-supplied NaN seq with its own monotone integer (no NaN on the wire)", () => {
    const res = mkRes();
    const em = new SseEmitter(res as never);
    // The producer pre-stamped a garbage seq; the emitter must overwrite it, and
    // the resulting wire seq must be a finite integer (else assertShinraiEvent's
    // envelope check would reject it).
    em.emit({ type: "run_started", run_id: "r", seq: NaN } as unknown as ShinraiEvent);
    const p = parseFrame(res.writes[0]!);
    assert.equal(p["seq"], 0);
    assert.equal(Number.isFinite(p["seq"] as number), true);
});

test("emit overwrites a caller-supplied ts (the emitter is the source of truth for ts)", () => {
    const res = mkRes();
    const em = new SseEmitter(res as never);
    em.emit({ type: "run_started", run_id: "r", ts: "not-a-real-time" } as unknown as ShinraiEvent);
    const p = parseFrame(res.writes[0]!);
    const ts = p["ts"] as string;
    // it is a real, canonical ISO timestamp — NOT the caller's garbage
    assert.notEqual(ts, "not-a-real-time");
    assert.equal(new Date(ts).toISOString(), ts);
});

// ── frame fidelity: emoji / surrogate pairs / control chars round-trip ────────
test("emit round-trips emoji + astral surrogate pairs + a literal backslash byte-intact", () => {
    const res = mkRes();
    const em = new SseEmitter(res as never);
    const content = "印鑑 🦊 𠀋 \\ \t end"; // CJK + emoji + astral plane + backslash + tab
    em.emit({ type: "text_delta", delta: content } as ShinraiEvent);
    const p = parseFrame(res.writes[0]!);
    assert.equal(p["delta"], content);
});

test("emit escapes a carriage-return + newline so it cannot forge an SSE frame boundary", () => {
    const res = mkRes();
    const em = new SseEmitter(res as never);
    em.emit({ type: "text_delta", delta: "evil\r\n\r\ndata: injected" } as ShinraiEvent);
    assert.equal(res.writes.length, 1);
    const frame = res.writes[0]!;
    // the only frame terminator is the trailing \n\n; the payload's \r\n is escaped
    assert.equal(frame.indexOf("\n\n"), frame.length - 2);
    const p = parseFrame(frame);
    assert.equal(p["delta"], "evil\r\n\r\ndata: injected");
});

// ── ping: independence from emit / pre-emit / repeatability ───────────────────
test("ping works before any emit and consumes no seq (first emit is still seq 0)", () => {
    const res = mkRes();
    const em = new SseEmitter(res as never);
    em.ping();
    em.ping();
    em.emit(okEvent());
    assert.equal(parseFrame(dataFrames(res)[0]!)["seq"], 0);
    assert.equal(res.writes.filter((w) => w === ": ping\n\n").length, 2);
});

// ── close after emits: stream still ends, prior frames intact ─────────────────
test("close() after emitting frames ends the stream and leaves prior frames untouched", () => {
    const res = mkRes();
    const em = new SseEmitter(res as never);
    em.emit(okEvent());
    em.emit(okEvent());
    em.close();
    assert.equal(dataFrames(res).length, 2);
    assert.equal(res.ended, true);
    assert.equal(res.endCalls, 1);
});

// ── seq stamping survives a validation throw mid-stream (combined invariant) ──

test("full lifecycle: header → frames → ping → bad frame (throws, no seq burn) → frame → close", () => {
    const res = mkRes();
    const em = sse(res as never);
    em.emit({ type: "run_started", run_id: "r" } as ShinraiEvent); // seq 0
    em.emit({ type: "text_delta", delta: "あ" } as ShinraiEvent); // seq 1
    em.ping();
    assert.throws(() => em.emit({ type: "nope" } as unknown as ShinraiEvent));
    em.emit({ type: "run_finished", run_id: "r" } as ShinraiEvent); // seq 2
    em.close();

    const seqs = dataFrames(res).map((f) => parseFrame(f)["seq"]);
    assert.deepEqual(seqs, [0, 1, 2]);
    assert.equal(res.ended, true);
    // one ping comment frame interleaved
    assert.equal(res.writes.filter((w) => w === ": ping\n\n").length, 1);
});
