/**
 * meeting_audio_session.test.mts — the Phase 1 audio-transport contract.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * The realtime caption lane is only trustworthy if the transport is honest about
 * what it received, so these are the promises worth pinning:
 *   - a retransmitted chunk is reported, never stored twice;
 *   - a gap below the high-water mark is surfaced, never silently tolerated;
 *   - out-of-order arrival is accepted and flagged rather than dropped;
 *   - two meetings — and one meeting across two products — never share state;
 *   - every bound (chunk size, buffer, session count) refuses rather than grows.
 */
import assert from "node:assert/strict";
import test from "node:test";

import {
    activeSessionCount,
    AudioSessionError,
    closeSession,
    drainSession,
    ingestChunk,
    resetAudioSessionsForTests,
    sessionStats,
    type AudioSessionKey,
} from "../../src/lib/meetingAudioSession.ts";

const KEY: AudioSessionKey = {
    tenant: "tenant-corp-0001",
    product: "corporate",
    meetingId: "meeting_a",
    sessionId: "session-aaaaaaaa",
};

function chunk(n = 64): Buffer {
    return Buffer.alloc(n, 1);
}

function fresh(): void {
    resetAudioSessionsForTests();
}

/* ── sequence accounting ────────────────────────────────────────────────── */

test("consecutive chunks are accepted with no gaps reported", () => {
    fresh();
    for (let seq = 0; seq < 5; seq += 1) {
        const r = ingestChunk(KEY, seq, chunk());
        assert.equal(r.status, "accepted");
        assert.deepEqual(r.missing, []);
    }
    assert.equal(sessionStats(KEY)?.received, 5);
});

test("a duplicate chunk is reported and NOT buffered twice", () => {
    fresh();
    ingestChunk(KEY, 0, chunk(100));
    const before = sessionStats(KEY)!.buffered_bytes;

    const dup = ingestChunk(KEY, 0, chunk(100));
    assert.equal(dup.status, "duplicate");
    assert.equal(sessionStats(KEY)!.buffered_bytes, before, "duplicate must not add bytes");
    assert.equal(sessionStats(KEY)!.received, 1, "duplicate must not count as received");
});

test("a missing sequence number is detected", () => {
    fresh();
    ingestChunk(KEY, 41, chunk());
    ingestChunk(KEY, 42, chunk());
    const r = ingestChunk(KEY, 44, chunk()); // 43 never arrived
    assert.ok(r.missing.includes(43), `expected 43 in ${JSON.stringify(r.missing)}`);
});

test("an out-of-order chunk is accepted and flagged, and closes the gap", () => {
    fresh();
    ingestChunk(KEY, 10, chunk());
    ingestChunk(KEY, 12, chunk());
    assert.ok(sessionStats(KEY)!.missing.includes(11));

    const late = ingestChunk(KEY, 11, chunk());
    assert.equal(late.status, "accepted");
    assert.equal(late.out_of_order, true);
    assert.deepEqual(sessionStats(KEY)!.missing, [], "late arrival should close the gap");
});

/* ── isolation: the invariant that matters most ─────────────────────────── */

test("two meetings in one namespace never share audio state", () => {
    fresh();
    const a: AudioSessionKey = { ...KEY, meetingId: "meeting_a" };
    const b: AudioSessionKey = { ...KEY, meetingId: "meeting_b" };

    ingestChunk(a, 0, chunk(100));
    ingestChunk(a, 1, chunk(100));
    ingestChunk(b, 0, chunk(100));

    assert.equal(sessionStats(a)!.received, 2);
    assert.equal(sessionStats(b)!.received, 1);
    assert.equal(sessionStats(b)!.buffered_bytes, 100, "meeting B must not see A's bytes");
});

test("the same meeting id in two products is two separate sessions (Edu⟂Corp)", () => {
    fresh();
    const corp: AudioSessionKey = { ...KEY, product: "corporate" };
    const edu: AudioSessionKey = { ...KEY, product: "education" };

    ingestChunk(corp, 0, chunk(100));
    assert.equal(sessionStats(edu), null, "education must not observe the corporate session");

    ingestChunk(edu, 0, chunk(50));
    assert.equal(sessionStats(corp)!.buffered_bytes, 100);
    assert.equal(sessionStats(edu)!.buffered_bytes, 50);
});

test("the same meeting under two tenants is two separate sessions", () => {
    fresh();
    const t1: AudioSessionKey = { ...KEY, tenant: "tenant-1" };
    const t2: AudioSessionKey = { ...KEY, tenant: "tenant-2" };
    ingestChunk(t1, 0, chunk(100));
    assert.equal(sessionStats(t2), null);
});

test("two participants in the SAME meeting keep separate sessions", () => {
    fresh();
    const p1: AudioSessionKey = { ...KEY, sessionId: "session-p1aaaaa" };
    const p2: AudioSessionKey = { ...KEY, sessionId: "session-p2aaaaa" };
    ingestChunk(p1, 0, chunk(100));
    ingestChunk(p2, 0, chunk(20));
    assert.equal(sessionStats(p1)!.buffered_bytes, 100);
    assert.equal(sessionStats(p2)!.buffered_bytes, 20);
});

/* ── refusals: bounds fail closed rather than growing ───────────────────── */

test("a non-integer or negative sequence is refused", () => {
    fresh();
    for (const bad of [-1, 1.5, Number.NaN]) {
        assert.throws(
            () => ingestChunk(KEY, bad, chunk()),
            (err: unknown) => err instanceof AudioSessionError && err.status === 400,
            `seq ${bad} should be refused`,
        );
    }
});

test("an empty chunk is refused", () => {
    fresh();
    assert.throws(
        () => ingestChunk(KEY, 0, Buffer.alloc(0)),
        (err: unknown) => err instanceof AudioSessionError && err.code === "empty_chunk",
    );
});

test("an oversized chunk is refused with 413", () => {
    fresh();
    process.env.SHINRAI_MEETING_CHUNK_MAX_BYTES = "128";
    try {
        assert.throws(
            () => ingestChunk(KEY, 0, chunk(129)),
            (err: unknown) => err instanceof AudioSessionError && err.status === 413,
        );
    } finally {
        delete process.env.SHINRAI_MEETING_CHUNK_MAX_BYTES;
    }
});

test("session capacity refuses rather than evicting a live meeting", () => {
    fresh();
    process.env.SHINRAI_MEETING_MAX_SESSIONS = "2";
    try {
        ingestChunk({ ...KEY, sessionId: "session-00000001" }, 0, chunk());
        ingestChunk({ ...KEY, sessionId: "session-00000002" }, 0, chunk());
        assert.throws(
            () => ingestChunk({ ...KEY, sessionId: "session-00000003" }, 0, chunk()),
            (err: unknown) => err instanceof AudioSessionError && err.status === 429,
        );
        assert.equal(activeSessionCount(), 2, "the two live sessions must survive");
    } finally {
        delete process.env.SHINRAI_MEETING_MAX_SESSIONS;
    }
});

test("the live window drops the OLDEST audio, never the newest", () => {
    fresh();
    process.env.SHINRAI_MEETING_SESSION_BUFFER_BYTES = "200";
    try {
        ingestChunk(KEY, 0, Buffer.alloc(100, 0xaa));
        ingestChunk(KEY, 1, Buffer.alloc(100, 0xbb));
        ingestChunk(KEY, 2, Buffer.alloc(100, 0xcc));
        const held = drainSession(KEY);
        assert.ok(held.length <= 200, "window must respect its ceiling");
        assert.equal(held[held.length - 1], 0xcc, "the newest chunk must be retained");
    } finally {
        delete process.env.SHINRAI_MEETING_SESSION_BUFFER_BYTES;
    }
});

/* ── lifecycle ──────────────────────────────────────────────────────────── */

test("idle sessions are evicted on the next write", () => {
    fresh();
    process.env.SHINRAI_MEETING_SESSION_IDLE_MS = "1000";
    try {
        const t0 = 1_000_000;
        ingestChunk(KEY, 0, chunk(), t0);
        assert.equal(activeSessionCount(), 1);
        // A different session writing much later sweeps the stale one.
        ingestChunk({ ...KEY, sessionId: "session-later001" }, 0, chunk(), t0 + 5000);
        assert.equal(sessionStats(KEY), null, "the idle session should have been evicted");
    } finally {
        delete process.env.SHINRAI_MEETING_SESSION_IDLE_MS;
    }
});

test("drain empties the window and close is idempotent", () => {
    fresh();
    ingestChunk(KEY, 0, chunk(100));
    assert.equal(drainSession(KEY).length, 100);
    assert.equal(sessionStats(KEY)!.buffered_bytes, 0, "drain must clear the window");

    assert.ok(closeSession(KEY));
    assert.equal(sessionStats(KEY), null);
    assert.equal(closeSession(KEY), null, "closing twice must not throw");
});

test("dedup memory stays bounded on a long meeting", () => {
    fresh();
    process.env.SHINRAI_MEETING_SEQ_WINDOW = "16";
    try {
        for (let seq = 0; seq < 200; seq += 1) ingestChunk(KEY, seq, chunk(8));
        const stats = sessionStats(KEY)!;
        assert.equal(stats.received, 200);
        assert.ok(stats.missing.length <= 16, "gap reporting stays inside the window");
    } finally {
        delete process.env.SHINRAI_MEETING_SEQ_WINDOW;
    }
});
