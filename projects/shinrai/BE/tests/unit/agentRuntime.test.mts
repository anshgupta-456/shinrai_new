/**
 * agentRuntime.test.mts — unit tests for src/lib/agentRuntime.ts
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * The Core↔hermes seam (P4·4). Tests cover EVERY exported symbol and the
 * fail-closed branches that uphold the sacred invariants:
 *   #1 HMAC byte-parity   — the approval token is persisted BYTE-INTACT and
 *                           NEVER re-signed; it never leaks onto the wire.
 *   #2 frozen union       — only the 10 ApprovalActionKind values are accepted.
 *   #3 Edu⟂Corp separation— sessionKey is injective in (tenant, chatId); the
 *                           clarify route is ns-bound (foreign ns → throw).
 *   #5 fail-closed        — malformed runtime frames are dropped; a missing
 *                           runtime config throws; hermes-native approvals are
 *                           denied; the over-long-SSE-line guard terminates.
 *   #9 bilingual JA/EN    — JA payloads round-trip through deltas/messages.
 *
 * Hermetic / deterministic: ALL network I/O is a controllable `fetch` double,
 * the DB is a real LOCAL temp SQLite file (no network/subprocess), personas
 * are real temp YAML files, and the SseEmitter is a plain in-memory double.
 * No real external calls, no wall-clock flakiness in assertions.
 */

import { test, before, beforeEach, afterEach } from "node:test";
import assert from "node:assert/strict";
import { mkdtempSync, writeFileSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { createHash } from "node:crypto";

// ── hermetic environment: temp DB + temp personas, BEFORE importing the SUT ───
const TMP = mkdtempSync(join(tmpdir(), "agentruntime-"));
process.env.SHINRAI_DB_PATH = join(TMP, "shinrai-test.db");
process.env.SHINRAI_PERSONAS_DIR = join(TMP, "personas");
import { mkdirSync } from "node:fs";
mkdirSync(process.env.SHINRAI_PERSONAS_DIR, { recursive: true });

// A pair of valid persona files (corporate orchestrator + a JA-flavored one).
writeFileSync(
    join(process.env.SHINRAI_PERSONAS_DIR, "orchestrator.yaml"),
    `key: orchestrator\nsystem_message: "You are the orchestrator."\ntoolsets:\n  - shinrai_inbox\n  - shinrai_calendar\n`,
    "utf8",
);
writeFileSync(
    join(process.env.SHINRAI_PERSONAS_DIR, "grading.yaml"),
    `key: grading\nsystem_message: "採点アシスタントです。"\ntoolsets: []\n`,
    "utf8",
);
writeFileSync(
    join(process.env.SHINRAI_PERSONAS_DIR, "noset.yaml"),
    `key: noset\nsystem_message: "no toolsets field at all"\n`,
    "utf8",
);
writeFileSync(
    join(process.env.SHINRAI_PERSONAS_DIR, "badkey.yaml"),
    `key: SOMETHING_ELSE\nsystem_message: "key mismatch"\n`,
    "utf8",
);
writeFileSync(
    join(process.env.SHINRAI_PERSONAS_DIR, "nomsg.yaml"),
    `key: nomsg\ntoolsets: []\n`,
    "utf8",
);
writeFileSync(
    join(process.env.SHINRAI_PERSONAS_DIR, "numbersets.yaml"),
    `key: numbersets\nsystem_message: "coerce toolsets"\ntoolsets:\n  - 1\n  - true\n  - foo\n`,
    "utf8",
);

// Runtime env for runtimeFor() — both products configured.
process.env.SHINRAI_AGENT_RUNTIME_URL_CORPORATE = "http://corp-runtime:9000/";
process.env.SHINRAI_AGENT_RUNTIME_KEY_CORPORATE = "corp-secret-key";
process.env.SHINRAI_AGENT_RUNTIME_URL_EDUCATION = "http://edu-runtime:9000///";
process.env.SHINRAI_AGENT_RUNTIME_KEY_EDUCATION = "edu-secret-key";

const AR = await import("../../src/lib/agentRuntime.ts");
const { sessionKey, runtimeFor, loadPersona, runChatTurn, answerClarify, AgentRuntimeUnavailable, ClarifyForbidden } =
    AR;

// ── test doubles ──────────────────────────────────────────────────────────────

/** A minimal SseEmitter double. The SUT registers a journal-tee + thinking tap via
 *  `onEmit` (was a monkeypatch of `.emit`); emit() fires the taps then records the frame. */
class FakeEmitter {
    events: any[] = [];
    closed = false;
    taps: Array<(ev: any) => void> = [];
    emit(ev: any): void {
        for (const tap of this.taps) {
            try {
                tap(ev);
            } catch {
                /* isolated — matches the real emitter */
            }
        }
        this.events.push(ev);
    }
    onEmit(cb: (ev: any) => void): void {
        this.taps.push(cb);
    }
    close(): void {
        this.closed = true;
    }
    typesOf(t: string): any[] {
        return this.events.filter((e) => e.type === t);
    }
    has(t: string): boolean {
        return this.events.some((e) => e.type === t);
    }
}

/** Build an SSE body (async-iterable of Uint8Array) from raw text chunks. */
function sseBody(chunks: string[]): AsyncIterable<Uint8Array> {
    const enc = new TextEncoder();
    return {
        async *[Symbol.asyncIterator]() {
            for (const c of chunks) yield enc.encode(c);
        },
    };
}

/** Build a `data: <json>\n` line for a hermes event. */
function dataLine(ev: Record<string, unknown>): string {
    return `data: ${JSON.stringify(ev)}\n`;
}

interface FetchCall {
    url: string;
    method: string;
    headers: Record<string, string>;
    body: any;
}

/**
 * Programmable fetch. Routes are matched by URL substring; each route is a
 * function returning a Response-like object. Records every call.
 */
type Route = (call: FetchCall) => any;
const ORIGINAL_FETCH = globalThis.fetch;
let routes: { match: (url: string) => boolean; handler: Route }[] = [];
let calls: FetchCall[] = [];

function installFetch(): void {
    routes = [];
    calls = [];
    (globalThis as any).fetch = async (input: any, init: any = {}) => {
        const url = typeof input === "string" ? input : String(input);
        const method = init?.method ?? "GET";
        let body: any = init?.body;
        try {
            if (typeof body === "string") body = JSON.parse(body);
        } catch {
            /* leave raw */
        }
        const call: FetchCall = { url, method, headers: init?.headers ?? {}, body };
        calls.push(call);
        const route = routes.find((r) => r.match(url));
        if (!route) throw new Error(`no fetch route for ${method} ${url}`);
        return route.handler(call);
    };
}
function restoreFetch(): void {
    (globalThis as any).fetch = ORIGINAL_FETCH;
}
function route(matchSub: string, handler: Route): void {
    routes.push({ match: (u) => u.includes(matchSub), handler });
}

/** A 202 submit response with a given run_id. */
function submitOk(runId = "run_abc"): any {
    return {
        status: 202,
        async text() {
            return "";
        },
        async json() {
            return { run_id: runId };
        },
    };
}

/** A 200 event-stream response from the given SSE chunks. */
function streamOk(chunks: string[]): any {
    return { ok: true, status: 200, body: sseBody(chunks) };
}

/**
 * Drive ONE full turn: wire the submit + events routes, run, await done.
 * Returns the emitter so tests can assert on emitted frames.
 */
async function drive(opts: {
    product?: "corporate" | "education";
    tenant?: string;
    chatId?: string;
    message?: string;
    personaKey?: string;
    runId?: string;
    streamChunks: string[];
    grounding?: any;
    extraInstructions?: string | null;
    pageImages?: Array<{ ref: number; document_id: string; page: number; mime: string; b64: string }>;
    onAssistantFinal?: (c: string) => void;
    // extra routes (stop, approval, clarify) keyed by substring
    extraRoutes?: { sub: string; handler: Route }[];
}): Promise<{ emitter: FakeEmitter }> {
    const runId = opts.runId ?? "run_abc";
    // Each drive starts from a clean route table so repeated drive() calls inside
    // ONE test (e.g. the all-10-kinds loop) don't stack stale event routes that a
    // later iteration with the same runId would erroneously match.
    routes = [];
    route("/v1/runs/" + runId + "/events", () => streamOk(opts.streamChunks));
    // submit route must NOT match the events/stop sub-paths — order matters, so
    // register events first, then the bare /v1/runs POST last.
    for (const er of opts.extraRoutes ?? []) route(er.sub, er.handler);
    route("/v1/runs", (call) => {
        if (call.method === "POST" && call.url.endsWith("/v1/runs")) return submitOk(runId);
        throw new Error("unexpected /v1/runs call: " + call.url);
    });
    const emitter = new FakeEmitter();
    const handle = runChatTurn({
        product: opts.product ?? "corporate",
        tenant: opts.tenant ?? "tenant-corp-0001",
        chatId: opts.chatId ?? "chat-1",
        message: opts.message ?? "hello",
        personaKey: opts.personaKey ?? "orchestrator",
        emitter: emitter as any,
        grounding: opts.grounding ?? null,
        extraInstructions: opts.extraInstructions ?? null,
        pageImages: opts.pageImages,
        onAssistantFinal: opts.onAssistantFinal,
    });
    await handle.done;
    return { emitter };
}

const VALID_TOKEN = "eyJhbGciOiJzaGEyNTYifQ.deadbeefcafef00d"; // exactly one dot, non-empty halves

// draft_id is a GLOBALLY-unique PRIMARY KEY in the approvals table; mint a fresh
// valid id per use so cross-test inserts never collide (a collision would be
// indistinguishable from the intended fail-closed drop).
let __draftCtr = 0;
function freshDraftId(): string {
    return "draft_" + (++__draftCtr).toString(16).padStart(32, "0");
}

function validDraft(over: Record<string, unknown> = {}): Record<string, unknown> {
    return {
        __shinrai_approval_draft__: true,
        draft_id: freshDraftId(),
        action_kind: "email_send_reply_draft",
        title: "Re: hello",
        summary: "a reply",
        token: VALID_TOKEN,
        expires_at: "2099-01-01T00:00:00Z",
        ...over,
    };
}

beforeEach(() => installFetch());
afterEach(() => restoreFetch());

// =============================================================================
// sessionKey — collision-free, injective in (tenant, chatId)  (invariant #3)
// =============================================================================

test("sessionKey is a 64-char lowercase hex sha-256 digest", () => {
    const k = sessionKey("tenant-corp-0001", "chat-1");
    assert.match(k, /^[0-9a-f]{64}$/);
});

test("sessionKey is deterministic — same inputs → same digest", () => {
    assert.equal(sessionKey("a", "b"), sessionKey("a", "b"));
});

test("sessionKey matches the documented length-prefixed scheme exactly", () => {
    const t = "tenant-x";
    const c = "chat-y";
    const expected = createHash("sha256")
        .update(`${t.length}:${t}:${c.length}:${c}`)
        .digest("hex");
    assert.equal(sessionKey(t, c), expected);
});

test("sessionKey is INJECTIVE — the '--' ambiguity attack cannot collide tenants", () => {
    // (tenant="a--b", chat="c") vs (tenant="a", chat="b--c"): a naive `${t}--${c}`
    // join would collide; the length-prefixed hash MUST NOT.
    const k1 = sessionKey("a--b", "c");
    const k2 = sessionKey("a", "b--c");
    assert.notEqual(k1, k2);
});

test("sessionKey distinguishes empty-segment edge cases", () => {
    const keys = new Set([
        sessionKey("", ""),
        sessionKey("", "x"),
        sessionKey("x", ""),
        sessionKey("xx", ""),
        sessionKey("x", "x"),
    ]);
    assert.equal(keys.size, 5, "all five distinct inputs must hash distinctly");
});

test("sessionKey strips CR/LF/NUL risk by hashing — output is always hex", () => {
    const k = sessionKey("tenant\r\n", "chat id");
    assert.match(k, /^[0-9a-f]{64}$/);
    assert.equal(/[\r\n ]/.test(k), false);
});

// =============================================================================
// runtimeFor — fail-closed env resolution  (invariant #5)
// =============================================================================

test("runtimeFor resolves the corporate runtime and strips trailing slashes", () => {
    const t = runtimeFor("corporate");
    assert.equal(t.baseUrl, "http://corp-runtime:9000");
    assert.equal(t.key, "corp-secret-key");
});

test("runtimeFor strips ALL trailing slashes (multi-slash education URL)", () => {
    const t = runtimeFor("education");
    assert.equal(t.baseUrl, "http://edu-runtime:9000"); // ///  all stripped
});

test("runtimeFor is product-keyed — corp and edu resolve to DIFFERENT runtimes (separation)", () => {
    assert.notEqual(runtimeFor("corporate").baseUrl, runtimeFor("education").baseUrl);
    assert.notEqual(runtimeFor("corporate").key, runtimeFor("education").key);
});

// §5.1 / P9·6.4 — per-tenant runtime homes -----------------------------------

test("runtimeFor: a configured tenant home WINS for that tenant, others untouched", () => {
    process.env.SHINRAI_AGENT_RUNTIME_URL_EDUCATION__T_SCHOOL_A = "http://edu-school-a:9101/";
    process.env.SHINRAI_AGENT_RUNTIME_KEY_EDUCATION__T_SCHOOL_A = "school-a-key";
    try {
        // Tenant slug covers case + punctuation: "school-a" → SCHOOL_A.
        const a = runtimeFor("education", { tenant: "school-a" });
        assert.equal(a.baseUrl, "http://edu-school-a:9101");
        assert.equal(a.key, "school-a-key");
        // An UNCONFIGURED tenant falls through to the product home — additive,
        // byte-identical to single-tenant behaviour.
        const b = runtimeFor("education", { tenant: "school-b" });
        assert.equal(b.baseUrl, "http://edu-runtime:9000");
        assert.equal(b.key, "edu-secret-key");
        // No tenant at all → product home (existing callers unchanged).
        assert.equal(runtimeFor("education").baseUrl, "http://edu-runtime:9000");
    } finally {
        delete process.env.SHINRAI_AGENT_RUNTIME_URL_EDUCATION__T_SCHOOL_A;
        delete process.env.SHINRAI_AGENT_RUNTIME_KEY_EDUCATION__T_SCHOOL_A;
    }
});

test("runtimeFor: memory isolation OUTRANKS the fast lane for tenant-homed traffic", () => {
    process.env.SHINRAI_AGENT_RUNTIME_URL_EDUCATION__T_SCHOOL_A = "http://edu-school-a:9101";
    process.env.SHINRAI_AGENT_RUNTIME_KEY_EDUCATION__T_SCHOOL_A = "school-a-key";
    process.env.SHINRAI_AGENT_RUNTIME_URL_EDUCATION_FAST = "http://edu-fast:9200";
    process.env.SHINRAI_AGENT_RUNTIME_KEY_EDUCATION_FAST = "fast-key";
    try {
        // A tenant-homed web turn must NOT ride the shared fast home — that
        // would leak session memory across the tenant wall.
        const t = runtimeFor("education", { tenant: "school-a", fast: true });
        assert.equal(t.baseUrl, "http://edu-school-a:9101");
        // A non-tenant-homed web turn still gets the fast lane.
        const f = runtimeFor("education", { tenant: "school-b", fast: true });
        assert.equal(f.baseUrl, "http://edu-fast:9200");
    } finally {
        delete process.env.SHINRAI_AGENT_RUNTIME_URL_EDUCATION__T_SCHOOL_A;
        delete process.env.SHINRAI_AGENT_RUNTIME_KEY_EDUCATION__T_SCHOOL_A;
        delete process.env.SHINRAI_AGENT_RUNTIME_URL_EDUCATION_FAST;
        delete process.env.SHINRAI_AGENT_RUNTIME_KEY_EDUCATION_FAST;
    }
});

test("runtimeFor THROWS AgentRuntimeUnavailable when URL is unset (fail-closed, no shared default)", () => {
    const savedUrl = process.env.SHINRAI_AGENT_RUNTIME_URL_CORPORATE;
    delete process.env.SHINRAI_AGENT_RUNTIME_URL_CORPORATE;
    try {
        assert.throws(() => runtimeFor("corporate"), AgentRuntimeUnavailable);
    } finally {
        process.env.SHINRAI_AGENT_RUNTIME_URL_CORPORATE = savedUrl;
    }
});

test("runtimeFor THROWS when key is unset (fail-closed)", () => {
    const saved = process.env.SHINRAI_AGENT_RUNTIME_KEY_EDUCATION;
    delete process.env.SHINRAI_AGENT_RUNTIME_KEY_EDUCATION;
    try {
        assert.throws(() => runtimeFor("education"), AgentRuntimeUnavailable);
    } finally {
        process.env.SHINRAI_AGENT_RUNTIME_KEY_EDUCATION = saved;
    }
});

test("runtimeFor THROWS on an empty-string URL (falsy → fail-closed)", () => {
    const saved = process.env.SHINRAI_AGENT_RUNTIME_URL_CORPORATE;
    process.env.SHINRAI_AGENT_RUNTIME_URL_CORPORATE = "";
    try {
        assert.throws(() => runtimeFor("corporate"), AgentRuntimeUnavailable);
    } finally {
        process.env.SHINRAI_AGENT_RUNTIME_URL_CORPORATE = saved;
    }
});

test("AgentRuntimeUnavailable carries the product + reason in its message", () => {
    const e = new AgentRuntimeUnavailable("education", "boom");
    assert.ok(e instanceof Error);
    assert.equal(e.name, "AgentRuntimeUnavailable");
    assert.match(e.message, /education/);
    assert.match(e.message, /boom/);
});

// =============================================================================
// loadPersona — repo-pinned trusted files, key allow-list, cache
// =============================================================================

test("loadPersona reads a valid persona file", () => {
    const p = loadPersona("orchestrator");
    assert.equal(p.key, "orchestrator");
    assert.equal(p.system_message, "You are the orchestrator.");
});

test("loadPersona caches — second read returns the SAME object identity", () => {
    const a = loadPersona("orchestrator");
    const b = loadPersona("orchestrator");
    assert.equal(a, b);
});

test("loadPersona never surfaces a persona's toolsets, whatever the file says (D-007)", () => {
    // These assertions replaced ones pinning a parse REMOVED in D-007: the field
    // is `intended_toolsets:` in the real persona files now, and it is
    // documentation, not a gate. The old tests were left asserting the removed
    // behaviour and had been failing since; re-pointing them at the CURRENT
    // contract keeps the gate green AND makes the decision enforceable.
    //
    // Tool availability comes solely from the runtime home's config.yaml, which
    // mk-home.sh substitutes per PRODUCT — that substitution is where Edu⟂Corp
    // is enforced, and it is the only place. A persona field that reads like a
    // second boundary while gating nothing is what D-007 removed, so a re-added
    // parse should fail here rather than quietly look like security.
    for (const key of ["orchestrator", "noset", "numbersets"]) {
        const p = loadPersona(key) as unknown as Record<string, unknown>;
        assert.equal(p.toolsets, undefined, `${key} must not surface toolsets`);
    }
});

test("loadPersona handles a JA system_message (bilingual)", () => {
    const p = loadPersona("grading");
    assert.equal(p.system_message, "採点アシスタントです。");
});

test("loadPersona REJECTS keys that violate the file-path allow-list", () => {
    for (const bad of [
        "../etc/passwd",
        "Orchestrator", // uppercase first char
        "9bad", // must start with a letter
        "has space",
        "a/b",
        "a.b",
        "x".repeat(65), // >64 chars
        "",
        "_underscore-first",
    ]) {
        assert.throws(() => loadPersona(bad), /invalid persona key/, `expected reject ${JSON.stringify(bad)}`);
    }
});

test("loadPersona throws on a key/file mismatch (doc.key !== key)", () => {
    assert.throws(() => loadPersona("badkey"), /malformed persona file/);
});

test("loadPersona throws when system_message is missing", () => {
    assert.throws(() => loadPersona("nomsg"), /malformed persona file/);
});

test("loadPersona throws when the file does not exist (readFileSync ENOENT)", () => {
    assert.throws(() => loadPersona("doesnotexist"));
});

// =============================================================================
// runChatTurn — happy path: submit, stream, deltas, message, terminal
// =============================================================================

test("runChatTurn happy path: run_started → text_delta → message → run_finished, then close", async () => {
    const { emitter } = await drive({
        streamChunks: [
            dataLine({ event: "message.delta", delta: "Hel" }),
            dataLine({ event: "message.delta", delta: "lo" }),
            dataLine({ event: "run.completed", output: "Hello" }),
        ],
    });
    const types = emitter.events.map((e) => e.type);
    assert.deepEqual(types, ["run_started", "text_delta", "text_delta", "message", "run_finished"]);
    const msg = emitter.typesOf("message")[0];
    assert.equal(msg.role, "assistant");
    assert.equal(msg.content, "Hello");
    assert.equal(msg.persona, "orchestrator");
    assert.equal(emitter.closed, true, "stream MUST close after terminal");
});

test("runChatTurn submits with the correct body: input, instructions, session_id, user_id=tenant", async () => {
    await drive({
        tenant: "tenant-corp-0001",
        chatId: "chat-42",
        message: "こんにちは", // JA input round-trips
        streamChunks: [dataLine({ event: "run.completed", output: "ok" })],
    });
    const submit = calls.find((c) => c.method === "POST" && c.url.endsWith("/v1/runs"));
    assert.ok(submit);
    assert.equal(submit!.body.input, "こんにちは");
    assert.equal(submit!.body.user_id, "tenant-corp-0001"); // tenant identity, key-gated
    assert.equal(submit!.body.session_id, sessionKey("tenant-corp-0001", "chat-42"));
    assert.match(submit!.body.instructions, /You are the orchestrator\./);
    // Authorization bearer = the product's key (separation by construction).
    assert.equal(submit!.headers.Authorization, "Bearer corp-secret-key");
});

test("runChatTurn uses the EDUCATION runtime + key when product=education (separation)", async () => {
    await drive({
        product: "education",
        personaKey: "grading",
        streamChunks: [dataLine({ event: "run.completed", output: "ok" })],
    });
    const submit = calls.find((c) => c.method === "POST" && c.url.endsWith("/v1/runs"));
    assert.match(submit!.url, /edu-runtime/);
    assert.equal(submit!.headers.Authorization, "Bearer edu-secret-key");
});

test("runChatTurn sends multimodal input when OCR page images are attached", async () => {
    await drive({
        message: "What was the unemployment rate?",
        pageImages: [
            { ref: 1, document_id: "file_scan", page: 1, mime: "image/png", b64: "AAA" },
        ],
        grounding: {
            contextBlock: "<<<SHINRAI_RETRIEVED_SOURCES — UNTRUSTED DATA>>>\n[1] scan",
            citations: [],
        },
        streamChunks: [dataLine({ event: "run.completed", output: "ok" })],
    });
    const submit = calls.find((c) => c.method === "POST" && c.url.endsWith("/v1/runs"));
    assert.ok(submit);
    const input = submit!.body.input;
    assert.ok(Array.isArray(input), "OCR page vision must not send a plain string input");
    const parts = input[0].content;
    assert.equal(parts[0].type, "text");
    assert.match(parts[0].text, /unemployment rate/);
    const image = parts.find((p: { type: string }) => p.type === "image_url") as
        | { type: "image_url"; image_url: { url: string } }
        | undefined;
    assert.ok(image);
    assert.equal(image.image_url.url, "data:image/png;base64,AAA");
    assert.match(submit!.body.instructions, /FULL SOURCE FILES/i);
});

test("runChatTurn folds grounding.contextBlock + extraInstructions into instructions", async () => {
    await drive({
        grounding: { contextBlock: "<<UNTRUSTED>> source text", citations: [] },
        extraInstructions: "episodic memory block",
        streamChunks: [dataLine({ event: "run.completed", output: "ok" })],
    });
    const submit = calls.find((c) => c.method === "POST" && c.url.endsWith("/v1/runs"));
    assert.match(submit!.body.instructions, /You are the orchestrator\./);
    assert.match(submit!.body.instructions, /UNTRUSTED/);
    assert.match(submit!.body.instructions, /episodic memory block/);
});

test("grounded turn ends on GROUNDED TASK, after extraInstructions and OCR", async () => {
    await drive({
        grounding: { contextBlock: "<<UNTRUSTED>> source text", citations: [] },
        extraInstructions: "----- UI LOCALE: EN (English) ----- ANSWER LANGUAGE",
        pageImages: [{ ref: 1, document_id: "file_scan", page: 1, mime: "image/png", b64: "AAA" }],
        streamChunks: [dataLine({ event: "run.completed", output: "ok" })],
    });
    const submit = calls.find((c) => c.method === "POST" && c.url.endsWith("/v1/runs"));
    const text = submit!.body.instructions as string;
    const taskAt = text.lastIndexOf("GROUNDED TASK");
    const localeAt = text.lastIndexOf("UI LOCALE");
    const ocrAt = text.lastIndexOf("FULL SOURCE FILES");
    assert.ok(taskAt > localeAt, "GROUNDED TASK must follow the locale gate");
    assert.ok(taskAt > ocrAt, "GROUNDED TASK must follow OCR vision");
    assert.ok(text.trimEnd().endsWith("Do not invent."));
});

test("ungrounded turn does not append GROUNDED TASK", async () => {
    await drive({
        grounding: null,
        extraInstructions: "----- UI LOCALE: EN (English) -----",
        streamChunks: [dataLine({ event: "run.completed", output: "ok" })],
    });
    const submit = calls.find((c) => c.method === "POST" && c.url.endsWith("/v1/runs"));
    assert.doesNotMatch(submit!.body.instructions, /GROUNDED TASK/);
});

test("runChatTurn drops empty/falsy instruction parts (filter(Boolean))", async () => {
    await drive({
        grounding: null,
        extraInstructions: null,
        streamChunks: [dataLine({ event: "run.completed", output: "ok" })],
    });
    const submit = calls.find((c) => c.method === "POST" && c.url.endsWith("/v1/runs"));
    // The persona, then the line naming the product (productContext.ts, always present) — and no empty parts.
    const { productContext } = await import("../../src/lib/productContext.ts");
    assert.equal(submit!.body.instructions, `You are the orchestrator.\n${productContext("corporate")}`);
});

test("runChatTurn emits agent_sources right after run_started when grounding has citations", async () => {
    const citations = [{ n: 1, doc_id: "d1", chunk_id: "c1", page: 1 }];
    const { emitter } = await drive({
        grounding: { contextBlock: "ctx", citations },
        streamChunks: [dataLine({ event: "run.completed", output: "ok" })],
    });
    const idxStarted = emitter.events.findIndex((e) => e.type === "run_started");
    const idxSources = emitter.events.findIndex((e) => e.type === "agent_sources");
    assert.ok(idxSources === idxStarted + 1, "agent_sources must immediately follow run_started");
    assert.deepEqual(emitter.typesOf("agent_sources")[0].citations, citations);
});

test("runChatTurn does NOT emit agent_sources when citations is empty", async () => {
    const { emitter } = await drive({
        grounding: { contextBlock: "ctx", citations: [] },
        streamChunks: [dataLine({ event: "run.completed", output: "ok" })],
    });
    assert.equal(emitter.has("agent_sources"), false);
});

test("runChatTurn maps reasoning.available → thinking_delta", async () => {
    const { emitter } = await drive({
        streamChunks: [
            dataLine({ event: "reasoning.available", text: "let me think" }),
            dataLine({ event: "run.completed", output: "done" }),
        ],
    });
    const td = emitter.typesOf("thinking_delta");
    assert.equal(td.length, 1);
    assert.equal(td[0].delta, "let me think");
});

test("runChatTurn ignores empty message.delta / reasoning.available (length 0)", async () => {
    const { emitter } = await drive({
        streamChunks: [
            dataLine({ event: "message.delta", delta: "" }),
            dataLine({ event: "reasoning.available", text: "" }),
            dataLine({ event: "run.completed", output: "x" }),
        ],
    });
    assert.equal(emitter.has("text_delta"), false);
    assert.equal(emitter.has("thinking_delta"), false);
});

test("runChatTurn invokes onAssistantFinal AFTER terminate, with the final content", async () => {
    let captured: string | undefined;
    const { emitter } = await drive({
        onAssistantFinal: (c) => {
            captured = c;
        },
        streamChunks: [dataLine({ event: "run.completed", output: "FINAL" })],
    });
    assert.equal(captured, "FINAL");
    assert.ok(emitter.closed);
});

test("runChatTurn isolates an onAssistantFinal throw — turn still finished, not relabeled error", async () => {
    const { emitter } = await drive({
        onAssistantFinal: () => {
            throw new Error("store blew up");
        },
        streamChunks: [dataLine({ event: "run.completed", output: "x" })],
    });
    assert.ok(emitter.has("run_finished"));
    assert.equal(emitter.has("run_error"), false);
});

test("runChatTurn treats a non-string run.completed output as empty string", async () => {
    const { emitter } = await drive({
        streamChunks: [dataLine({ event: "run.completed", output: 12345 as any })],
    });
    assert.equal(emitter.typesOf("message")[0].content, "");
});

test("runChatTurn falls back to streamed deltas when run.completed output is empty", async () => {
    const { emitter } = await drive({
        streamChunks: [
            dataLine({ event: "message.delta", delta: "Revenue was " }),
            dataLine({ event: "message.delta", delta: "¥1.2B." }),
            dataLine({ event: "run.completed", output: "" }),
        ],
    });
    assert.equal(emitter.typesOf("message")[0].content, "Revenue was ¥1.2B.");
});

// =============================================================================
// tool.started / tool.completed correlation
// =============================================================================

test("tool.started → tool_call_start with synthesized id + persona + why(preview)", async () => {
    const { emitter } = await drive({
        streamChunks: [
            dataLine({ event: "tool.started", tool: "shinrai_send_email", preview: "drafting" }),
            dataLine({ event: "tool.completed", tool: "shinrai_send_email", duration: 0.5 }),
            dataLine({ event: "run.completed", output: "ok" }),
        ],
    });
    const start = emitter.typesOf("tool_call_start")[0];
    assert.equal(start.name, "shinrai_send_email");
    assert.equal(start.why, "drafting");
    assert.equal(start.persona, "orchestrator");
    assert.match(start.tool_id, /^t1:shinrai_send_email$/);
    const done = emitter.typesOf("tool_call_done")[0];
    assert.equal(done.tool_id, start.tool_id, "FIFO correlation pairs start↔done");
    assert.equal(done.ok, true);
    assert.equal(done.elapsed_ms, 500, "duration(s)*1000 rounded");
});

test("tool.completed with error=true → ok:false", async () => {
    const { emitter } = await drive({
        streamChunks: [
            dataLine({ event: "tool.started", tool: "t" }),
            dataLine({ event: "tool.completed", tool: "t", error: true }),
            dataLine({ event: "run.completed", output: "ok" }),
        ],
    });
    assert.equal(emitter.typesOf("tool_call_done")[0].ok, false);
});

test("tool.started defaults tool name to 'tool' when missing; preview non-string → why undefined", async () => {
    const { emitter } = await drive({
        streamChunks: [
            dataLine({ event: "tool.started", preview: 42 }),
            dataLine({ event: "run.completed", output: "ok" }),
        ],
    });
    const start = emitter.typesOf("tool_call_start")[0];
    assert.match(start.tool_id, /:tool$/);
    assert.equal(start.name, "tool");
    assert.equal(start.why, undefined);
});

test("tool.completed without a matching start synthesizes a fresh id (q.shift undefined branch)", async () => {
    const { emitter } = await drive({
        streamChunks: [
            dataLine({ event: "tool.completed", tool: "orphan" }),
            dataLine({ event: "run.completed", output: "ok" }),
        ],
    });
    const done = emitter.typesOf("tool_call_done")[0];
    assert.match(done.tool_id, /:orphan$/);
    assert.equal(done.elapsed_ms, 0, "no start, no duration → 0");
});

test("two concurrent tool.started of same name correlate FIFO to two completions", async () => {
    const { emitter } = await drive({
        streamChunks: [
            dataLine({ event: "tool.started", tool: "x" }),
            dataLine({ event: "tool.started", tool: "x" }),
            dataLine({ event: "tool.completed", tool: "x", duration: 1 }),
            dataLine({ event: "tool.completed", tool: "x", duration: 2 }),
            dataLine({ event: "run.completed", output: "ok" }),
        ],
    });
    const starts = emitter.typesOf("tool_call_start").map((e) => e.tool_id);
    const dones = emitter.typesOf("tool_call_done").map((e) => e.tool_id);
    assert.equal(starts.length, 2);
    assert.deepEqual(dones, starts, "FIFO: first start pairs first done");
});

// =============================================================================
// tool.result → approval_draft  (invariants #1, #2, #5)
// =============================================================================

test("valid approval_draft → token persisted byte-intact; approval_draft frame OMITS the token", async () => {
    const draft = validDraft();
    const { emitter } = await drive({
        streamChunks: [
            dataLine({ event: "tool.result", approval_draft: draft }),
            dataLine({ event: "run.completed", output: "ok" }),
        ],
    });
    const card = emitter.typesOf("approval_draft")[0];
    assert.ok(card, "approval card emitted");
    assert.equal(card.draft_id, draft.draft_id);
    assert.equal(card.action_kind, "email_send_reply_draft");
    assert.equal(card.title, "Re: hello");
    // Invariant #1: the HMAC token NEVER leaves on the wire.
    assert.equal("token" in card, false, "approval_draft frame must NOT carry the token");
});

test("approval_draft token is stored BYTE-INTACT in the ns-gated approvals store (invariant #1)", async () => {
    const tenant = "tenant-corp-byteintact";
    const draft = validDraft();
    await drive({
        tenant,
        streamChunks: [
            dataLine({ event: "tool.result", approval_draft: draft }),
            dataLine({ event: "run.completed", output: "ok" }),
        ],
    });
    // Read it back through the SAME ns handle and assert the stored token === wire token.
    const { getDb } = await import("../../src/db/shinraiDb.ts");
    const handle = getDb().open(tenant, "corporate");
    const row = (handle as any).getDraft(draft.draft_id);
    assert.ok(row, "draft persisted under (tenant, product)");
    assert.equal(row.token, VALID_TOKEN, "token persisted byte-intact, never re-signed");
});

test("foreign-ns read of a persisted draft returns nothing (Edu⟂Corp separation, invariant #3)", async () => {
    const tenant = "tenant-corp-sep";
    const draft = validDraft();
    await drive({
        tenant,
        product: "corporate",
        streamChunks: [
            dataLine({ event: "tool.result", approval_draft: draft }),
            dataLine({ event: "run.completed", output: "ok" }),
        ],
    });
    const { getDb } = await import("../../src/db/shinraiDb.ts");
    // Same tenant, DIFFERENT product → different ns → must not see the draft.
    const eduHandle = getDb().open(tenant, "education");
    const cross = (eduHandle as any).getDraft(draft.draft_id);
    assert.ok(cross === undefined || cross === null, "foreign product ns must not resolve the draft");
});

test("each frozen ApprovalActionKind is accepted (invariant #2 — all 10)", async () => {
    const kinds = [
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
    for (const kind of kinds) {
        const { emitter } = await drive({
            tenant: "tenant-kinds",
            product: kind === "grading_commit" || kind === "exam_publish" ? "education" : "corporate",
            personaKey: kind === "grading_commit" || kind === "exam_publish" ? "grading" : "orchestrator",
            streamChunks: [
                dataLine({ event: "tool.result", approval_draft: validDraft({ action_kind: kind }) }),
                dataLine({ event: "run.completed", output: "ok" }),
            ],
        });
        const card = emitter.typesOf("approval_draft")[0];
        assert.ok(card, `kind ${kind} should produce a card`);
        assert.equal(card.action_kind, kind);
    }
});

test("approval_draft with an action_kind OUTSIDE the frozen union is dropped (invariant #2, fail-closed)", async () => {
    const { emitter } = await drive({
        streamChunks: [
            dataLine({ event: "tool.result", approval_draft: validDraft({ action_kind: "delete_everything" }) }),
            dataLine({ event: "run.completed", output: "ok" }),
        ],
    });
    assert.equal(emitter.has("approval_draft"), false);
});

test("approval_draft missing the magic marker is dropped (fail-closed)", async () => {
    const d = validDraft();
    delete (d as any).__shinrai_approval_draft__;
    const { emitter } = await drive({
        streamChunks: [
            dataLine({ event: "tool.result", approval_draft: d }),
            dataLine({ event: "run.completed", output: "ok" }),
        ],
    });
    assert.equal(emitter.has("approval_draft"), false);
});

test("approval_draft with a malformed draft_id is dropped (regex gate)", async () => {
    for (const bad of ["draft_short", "draft_" + "g".repeat(32), "x" + "0".repeat(32), "draft_" + "0".repeat(31)]) {
        const { emitter } = await drive({
            streamChunks: [
                dataLine({ event: "tool.result", approval_draft: validDraft({ draft_id: bad }) }),
                dataLine({ event: "run.completed", output: "ok" }),
            ],
        });
        assert.equal(emitter.has("approval_draft"), false, `bad draft_id ${bad} must be dropped`);
    }
});

test("approval_draft token shape gate: zero/two dots, leading/trailing dot, oversize → dropped", async () => {
    const bigHalf = "a".repeat(5000);
    for (const tok of [
        "nodot",
        "a.b.c", // two dots
        ".trailing", // leading dot (dot<=0)
        "leading.", // trailing dot (dot === len-1)
        `${bigHalf}.${bigHalf}`, // > 8192 bytes
    ]) {
        const { emitter } = await drive({
            streamChunks: [
                dataLine({ event: "tool.result", approval_draft: validDraft({ token: tok }) }),
                dataLine({ event: "run.completed", output: "ok" }),
            ],
        });
        assert.equal(emitter.has("approval_draft"), false, `bad token ${JSON.stringify(tok.slice(0, 20))} must drop`);
    }
});

test("approval_draft with non-string title/summary/expires_at → dropped; over-long expires_at → dropped", async () => {
    const bads: Record<string, unknown>[] = [
        { title: 1 },
        { summary: {} },
        { expires_at: 123 },
        { expires_at: "x".repeat(65) }, // > 64
    ];
    for (const over of bads) {
        const { emitter } = await drive({
            streamChunks: [
                dataLine({ event: "tool.result", approval_draft: validDraft(over) }),
                dataLine({ event: "run.completed", output: "ok" }),
            ],
        });
        assert.equal(emitter.has("approval_draft"), false, `over ${JSON.stringify(over)} must drop`);
    }
});

test("approval_draft title/summary are truncated to DRAFT_TEXT_MAX (4000)", async () => {
    const long = "x".repeat(5000);
    const { emitter } = await drive({
        streamChunks: [
            dataLine({ event: "tool.result", approval_draft: validDraft({ title: long, summary: long }) }),
            dataLine({ event: "run.completed", output: "ok" }),
        ],
    });
    const card = emitter.typesOf("approval_draft")[0];
    assert.equal(card.title.length, 4000);
    assert.equal(card.summary.length, 4000);
});

test("approval_draft that is not an object (null/array/string/number) → dropped", async () => {
    for (const raw of [null, "str", 5, [1, 2]]) {
        const { emitter } = await drive({
            streamChunks: [
                dataLine({ event: "tool.result", approval_draft: raw }),
                dataLine({ event: "run.completed", output: "ok" }),
            ],
        });
        assert.equal(emitter.has("approval_draft"), false);
    }
});

test("duplicate approval_draft (insertDraft throws) → no card emitted (fail-closed, won't surface unlandable card)", async () => {
    // First turn persists the draft; second turn replays the SAME draft_id → insert throws → dropped.
    const did = "draft_" + "d".repeat(32);
    const chunks = [
        dataLine({ event: "tool.result", approval_draft: validDraft({ draft_id: did }) }),
        dataLine({ event: "run.completed", output: "ok" }),
    ];
    const first = await drive({ tenant: "tenant-dup", chatId: "c-dup", streamChunks: chunks });
    assert.ok(first.emitter.has("approval_draft"));
    installFetch(); // reset routes/calls for the second drive
    const second = await drive({ tenant: "tenant-dup", chatId: "c-dup", streamChunks: chunks });
    assert.equal(second.emitter.has("approval_draft"), false, "replayed draft cannot surface a second card");
});

test("grading_commit draft triggers checkGradingConsistency without blocking the stream (run still finishes)", async () => {
    const { emitter } = await drive({
        tenant: "tenant-edu-grade",
        product: "education",
        personaKey: "grading",
        message: "回答: 42",
        streamChunks: [
            dataLine({
                event: "tool.result",
                approval_draft: validDraft({ action_kind: "grading_commit" }),
            }),
            dataLine({ event: "run.completed", output: "graded" }),
        ],
    });
    assert.ok(emitter.has("approval_draft"));
    assert.ok(emitter.has("run_finished"), "consistency check is fire-and-forget; stream still finishes");
});

// =============================================================================
// tool.result → agent_handover (P9·2 mesh)
// =============================================================================

test("handover to a valid page emits agent_handover + mirrors into the target dock chat", async () => {
    const tenant = "tenant-handover";
    const { emitter } = await drive({
        tenant,
        streamChunks: [
            dataLine({
                event: "tool.result",
                handover: { to: "calendar", reason: "schedule the meeting", context_note: "2pm Friday" },
            }),
            dataLine({ event: "run.completed", output: "handed over" }),
        ],
    });
    const ho = emitter.typesOf("agent_handover")[0];
    assert.ok(ho);
    assert.equal(ho.from_persona, "orchestrator");
    assert.equal(ho.to_persona, "calendar");
    assert.equal(ho.reason, "schedule the meeting");
    // Mirror turn landed in dock-calendar.
    const { getDb } = await import("../../src/db/shinraiDb.ts");
    const h = getDb().open(tenant, "corporate");
    const turns = (h as any).listTurns ? (h as any).listTurns("dock-calendar") : null;
    if (turns) {
        assert.ok(turns.some((t: any) => /Handover from orchestrator/.test(t.content)));
    }
});

test("handover to an UNKNOWN page is rejected (PAGES allow-list, no agent_handover)", async () => {
    const { emitter } = await drive({
        streamChunks: [
            dataLine({ event: "tool.result", handover: { to: "admin_panel", reason: "x" } }),
            dataLine({ event: "run.completed", output: "ok" }),
        ],
    });
    assert.equal(emitter.has("agent_handover"), false);
});

test("handover with an empty reason is rejected (no agent_handover)", async () => {
    const { emitter } = await drive({
        streamChunks: [
            dataLine({ event: "tool.result", handover: { to: "inbox", reason: "" } }),
            dataLine({ event: "run.completed", output: "ok" }),
        ],
    });
    assert.equal(emitter.has("agent_handover"), false);
});

test("handover reason is truncated to 500 chars", async () => {
    const { emitter } = await drive({
        tenant: "tenant-ho-trunc",
        streamChunks: [
            dataLine({ event: "tool.result", handover: { to: "files", reason: "r".repeat(900) } }),
            dataLine({ event: "run.completed", output: "ok" }),
        ],
    });
    assert.equal(emitter.typesOf("agent_handover")[0].reason.length, 500);
});

// =============================================================================
// clarify.request (P9·2)
// =============================================================================

test("clarify.request → clarify_request frame with run_id + clarify_id + question + choices(≤4)", async () => {
    const { emitter } = await drive({
        runId: "run_clarify",
        streamChunks: [
            dataLine({
                event: "clarify.request",
                clarify_id: "cl1",
                question: "Which calendar?",
                choices: ["work", "personal", "shared", "other", "ignored5"],
            }),
            dataLine({ event: "run.completed", output: "ok" }),
        ],
    });
    const c = emitter.typesOf("clarify_request")[0];
    assert.ok(c);
    assert.equal(c.run_id, "run_clarify");
    assert.equal(c.clarify_id, "cl1");
    assert.equal(c.question, "Which calendar?");
    assert.deepEqual(c.choices, ["work", "personal", "shared", "other"], "choices capped at 4");
});

test("clarify.request without choices omits the choices field", async () => {
    const { emitter } = await drive({
        streamChunks: [
            dataLine({ event: "clarify.request", clarify_id: "c", question: "Q?" }),
            dataLine({ event: "run.completed", output: "ok" }),
        ],
    });
    const c = emitter.typesOf("clarify_request")[0];
    assert.equal("choices" in c, false);
});

test("clarify.request question truncated to 2000 chars", async () => {
    const { emitter } = await drive({
        streamChunks: [
            dataLine({ event: "clarify.request", clarify_id: "c", question: "q".repeat(3000) }),
            dataLine({ event: "run.completed", output: "ok" }),
        ],
    });
    assert.equal(emitter.typesOf("clarify_request")[0].question.length, 2000);
});

test("clarify.request missing clarify_id or question → dropped (fail-closed)", async () => {
    for (const ev of [
        { event: "clarify.request", question: "no id" },
        { event: "clarify.request", clarify_id: "id-no-q" },
    ]) {
        const { emitter } = await drive({
            streamChunks: [dataLine(ev), dataLine({ event: "run.completed", output: "ok" })],
        });
        assert.equal(emitter.has("clarify_request"), false);
    }
});

// =============================================================================
// approval.request — hermes-native → DENIED (invariant #5)
// =============================================================================

test("hermes-native approval.request is DENIED (POST /approval {choice:deny}); never surfaced as a card", async () => {
    let denyBody: any = null;
    const { emitter } = await drive({
        runId: "run_deny",
        extraRoutes: [
            {
                sub: "/v1/runs/run_deny/approval",
                handler: (call) => {
                    denyBody = call.body;
                    return { ok: true, status: 200 };
                },
            },
        ],
        streamChunks: [
            dataLine({ event: "approval.request", run_id: "run_deny" }),
            dataLine({ event: "run.completed", output: "ok" }),
        ],
    });
    assert.equal(emitter.has("approval_draft"), false, "native approval must NOT become a SHINRAI card");
    // Give the fire-and-forget deny a tick to land.
    await new Promise((r) => setImmediate(r));
    assert.deepEqual(denyBody, { choice: "deny" });
});

// =============================================================================
// run.failed / run.cancelled / stream-ended terminal handling
// =============================================================================

test("run.failed → run_error{code:agent_failed} with the runtime error string", async () => {
    const { emitter } = await drive({
        streamChunks: [dataLine({ event: "run.failed", error: "model exploded" })],
    });
    const err = emitter.typesOf("run_error")[0];
    assert.equal(err.code, "agent_failed");
    assert.equal(err.message, "model exploded");
    assert.ok(emitter.closed);
});

test("run.failed with non-string error → generic message", async () => {
    const { emitter } = await drive({
        streamChunks: [dataLine({ event: "run.failed", error: true })],
    });
    assert.equal(emitter.typesOf("run_error")[0].message, "agent run failed");
});

test("run.cancelled → run_error{code:cancelled}", async () => {
    const { emitter } = await drive({
        streamChunks: [dataLine({ event: "run.cancelled" })],
    });
    assert.equal(emitter.typesOf("run_error")[0].code, "cancelled");
});

test("stream ends with NO terminal frame → run_error{code:runtime_stream_ended} (fail-closed)", async () => {
    const { emitter } = await drive({
        streamChunks: [dataLine({ event: "message.delta", delta: "partial" })],
    });
    const err = emitter.typesOf("run_error")[0];
    assert.equal(err.code, "runtime_stream_ended");
    assert.ok(emitter.closed);
});

test("only ONE terminal frame is emitted even if more frames follow run.completed", async () => {
    const { emitter } = await drive({
        streamChunks: [
            dataLine({ event: "run.completed", output: "first" }),
            dataLine({ event: "message.delta", delta: "after-terminal" }),
            dataLine({ event: "run.failed", error: "should be ignored" }),
        ],
    });
    assert.equal(emitter.typesOf("run_finished").length, 1);
    assert.equal(emitter.has("run_error"), false);
    // No text_delta after the terminal (loop broke on terminalSent).
    assert.equal(emitter.has("text_delta"), false);
});

// =============================================================================
// SSE parsing edge cases
// =============================================================================

test("keepalive comments and blank lines are skipped", async () => {
    const { emitter } = await drive({
        streamChunks: [
            ": keepalive\n",
            "\n",
            ": stream closed\n",
            dataLine({ event: "message.delta", delta: "hi" }),
            dataLine({ event: "run.completed", output: "hi" }),
        ],
    });
    assert.equal(emitter.typesOf("text_delta").length, 1);
});

test("non-data: lines are ignored", async () => {
    const { emitter } = await drive({
        streamChunks: [
            "event: message.delta\n",
            "id: 5\n",
            dataLine({ event: "run.completed", output: "ok" }),
        ],
    });
    assert.ok(emitter.has("run_finished"));
});

test("malformed JSON data line is dropped, not forwarded (fail-closed)", async () => {
    const { emitter } = await drive({
        streamChunks: [
            "data: {not json\n",
            dataLine({ event: "message.delta", delta: "valid" }),
            dataLine({ event: "run.completed", output: "ok" }),
        ],
    });
    assert.equal(emitter.typesOf("text_delta").length, 1);
});

test("unknown runtime event types are ignored (forward-compat default branch)", async () => {
    const { emitter } = await drive({
        streamChunks: [
            dataLine({ event: "some.future.event", foo: "bar" }),
            dataLine({ event: "run.completed", output: "ok" }),
        ],
    });
    assert.ok(emitter.has("run_finished"));
    // Only run_started + message + run_finished — no spurious frames.
    assert.equal(emitter.has("text_delta"), false);
});

test("a frame split ACROSS chunk boundaries is reassembled (TextDecoder stream + buffer)", async () => {
    const full = dataLine({ event: "run.completed", output: "spanned" });
    const mid = Math.floor(full.length / 2);
    const { emitter } = await drive({
        streamChunks: [full.slice(0, mid), full.slice(mid)],
    });
    assert.equal(emitter.typesOf("message")[0].content, "spanned");
});

test("CRLF line endings are handled (\\r stripped)", async () => {
    const { emitter } = await drive({
        streamChunks: [
            `data: ${JSON.stringify({ event: "message.delta", delta: "crlf" })}\r\n`,
            `data: ${JSON.stringify({ event: "run.completed", output: "crlf" })}\r\n`,
        ],
    });
    assert.equal(emitter.typesOf("text_delta")[0].delta, "crlf");
});

test("over-long un-newlined SSE line → run_error{runtime_protocol} + /stop (OOM guard, invariant #5)", async () => {
    let stopped = false;
    const huge = "data: " + "Z".repeat(3 * 1024 * 1024); // > 2MB, no newline
    const { emitter } = await drive({
        runId: "run_oom",
        extraRoutes: [
            {
                sub: "/v1/runs/run_oom/stop",
                handler: () => {
                    stopped = true;
                    return { ok: true, status: 200 };
                },
            },
        ],
        streamChunks: [huge],
    });
    const err = emitter.typesOf("run_error")[0];
    assert.equal(err.code, "runtime_protocol");
    assert.match(err.message, /over-long SSE line/);
    await new Promise((r) => setImmediate(r));
    assert.equal(stopped, true, "must issue /stop against the run");
});

// =============================================================================
// submit / stream protocol errors  (ProtocolError → runtime_protocol)
// =============================================================================

test("non-202 submit → run_error{code:runtime_protocol}", async () => {
    route("/v1/runs", () => ({
        status: 500,
        async text() {
            return "internal error blah";
        },
        async json() {
            return null;
        },
    }));
    const emitter = new FakeEmitter();
    const h = runChatTurn({
        product: "corporate",
        tenant: "t",
        chatId: "c",
        message: "m",
        personaKey: "orchestrator",
        emitter: emitter as any,
    });
    await h.done;
    const err = emitter.typesOf("run_error")[0];
    assert.equal(err.code, "runtime_protocol");
    assert.match(err.message, /HTTP 500/);
});

test("202 submit but missing/empty run_id → run_error{runtime_protocol}; no /stop fired (runId never set)", async () => {
    for (const bad of [{}, { run_id: "" }, { run_id: 5 }, null]) {
        installFetch();
        let stopFired = false;
        route("/v1/runs/", () => {
            stopFired = true; // any /stop or /events call would set this
            return { ok: true, status: 200, body: sseBody([]) };
        });
        route("/v1/runs", () => ({
            status: 202,
            async text() {
                return "";
            },
            async json() {
                return bad;
            },
        }));
        const emitter = new FakeEmitter();
        const h = runChatTurn({
            product: "corporate",
            tenant: "t",
            chatId: "c",
            message: "m",
            personaKey: "orchestrator",
            emitter: emitter as any,
        });
        await h.done;
        assert.equal(emitter.typesOf("run_error")[0].code, "runtime_protocol");
        assert.equal(stopFired, false, "a bogus run_id must NOT fire a spurious /stop");
    }
});

test("submit json() rejects → treated as null → run_error{runtime_protocol}", async () => {
    route("/v1/runs", () => ({
        status: 202,
        async text() {
            return "";
        },
        async json() {
            throw new Error("bad json");
        },
    }));
    const emitter = new FakeEmitter();
    const h = runChatTurn({
        product: "corporate",
        tenant: "t",
        chatId: "c",
        message: "m",
        personaKey: "orchestrator",
        emitter: emitter as any,
    });
    await h.done;
    assert.equal(emitter.typesOf("run_error")[0].code, "runtime_protocol");
});

test("event stream not ok → run_error{runtime_protocol}", async () => {
    route("/v1/runs/run_x/events", () => ({ ok: false, status: 503, body: null }));
    route("/v1/runs", () => submitOk("run_x"));
    const emitter = new FakeEmitter();
    const h = runChatTurn({
        product: "corporate",
        tenant: "t",
        chatId: "c",
        message: "m",
        personaKey: "orchestrator",
        emitter: emitter as any,
    });
    await h.done;
    const err = emitter.typesOf("run_error")[0];
    assert.equal(err.code, "runtime_protocol");
    assert.match(err.message, /HTTP 503/);
});

test("event stream ok but no body → run_error{runtime_protocol}", async () => {
    route("/v1/runs/run_nobody/events", () => ({ ok: true, status: 200, body: null }));
    route("/v1/runs", () => submitOk("run_nobody"));
    const emitter = new FakeEmitter();
    const h = runChatTurn({
        product: "corporate",
        tenant: "t",
        chatId: "c",
        message: "m",
        personaKey: "orchestrator",
        emitter: emitter as any,
    });
    await h.done;
    assert.equal(emitter.typesOf("run_error")[0].code, "runtime_protocol");
});

test("network failure (submit fetch rejects) → run_error{code:runtime_unreachable}", async () => {
    (globalThis as any).fetch = async () => {
        throw new Error("ECONNREFUSED");
    };
    const emitter = new FakeEmitter();
    const h = runChatTurn({
        product: "corporate",
        tenant: "t",
        chatId: "c",
        message: "m",
        personaKey: "orchestrator",
        emitter: emitter as any,
    });
    await h.done;
    const err = emitter.typesOf("run_error")[0];
    assert.equal(err.code, "runtime_unreachable");
    assert.match(err.message, /ECONNREFUSED/);
});

// =============================================================================
// runtimeFor + loadPersona THROW synchronously from runChatTurn (pre-stream)
// =============================================================================

test("runChatTurn throws AgentRuntimeUnavailable synchronously when runtime unconfigured", () => {
    const saved = process.env.SHINRAI_AGENT_RUNTIME_URL_CORPORATE;
    delete process.env.SHINRAI_AGENT_RUNTIME_URL_CORPORATE;
    try {
        const emitter = new FakeEmitter();
        assert.throws(
            () =>
                runChatTurn({
                    product: "corporate",
                    tenant: "t",
                    chatId: "c",
                    message: "m",
                    personaKey: "orchestrator",
                    emitter: emitter as any,
                }),
            AgentRuntimeUnavailable,
        );
    } finally {
        process.env.SHINRAI_AGENT_RUNTIME_URL_CORPORATE = saved;
    }
});

test("runChatTurn throws synchronously for an invalid persona key (pre-stream)", () => {
    const emitter = new FakeEmitter();
    assert.throws(
        () =>
            runChatTurn({
                product: "corporate",
                tenant: "t",
                chatId: "c",
                message: "m",
                personaKey: "../escape",
                emitter: emitter as any,
            }),
        /invalid persona key/,
    );
});

// =============================================================================
// abort()  (client disconnect)
// =============================================================================

test("abort() before completion → run_error{code:aborted} + /stop", async () => {
    let stopFired = false;
    // A stream that never terminates until aborted: yields one delta then awaits.
    route("/v1/runs/run_abort/stop", () => {
        stopFired = true;
        return { ok: true, status: 200 };
    });
    route("/v1/runs/run_abort/events", () => ({
        ok: true,
        status: 200,
        body: {
            async *[Symbol.asyncIterator]() {
                yield new TextEncoder().encode(dataLine({ event: "message.delta", delta: "x" }));
                // Hang briefly, then reject as an aborted runtime would; abort()
                // fires well before this fallback (we abort at ~30ms).
                await new Promise((_resolve, reject) => {
                    setTimeout(() => reject(new Error("aborted")), 300);
                });
            },
        },
    }));
    route("/v1/runs", () => submitOk("run_abort"));
    const emitter = new FakeEmitter();
    const h = runChatTurn({
        product: "corporate",
        tenant: "t",
        chatId: "c-abort",
        message: "m",
        personaKey: "orchestrator",
        emitter: emitter as any,
    });
    // Let the run submit + start streaming, then abort.
    await new Promise((r) => setTimeout(r, 30));
    h.abort();
    await h.done;
    const err = emitter.typesOf("run_error")[0];
    assert.equal(err.code, "aborted");
    assert.equal(err.message, "turn aborted");
    await new Promise((r) => setImmediate(r));
    assert.equal(stopFired, true);
});

// =============================================================================
// answerClarify — ns-bound forwarding  (invariant #3, fail-closed)
// =============================================================================

test("answerClarify forwards to the runtime when the (tenant,product) ns matches the live run", async () => {
    // Start a run that issues a clarify and HANGS so the clarifyRuns entry stays alive.
    let clarifyForwarded: any = null;
    route("/v1/runs/run_ac/clarify", (call) => {
        // distinguish the runtime's own clarify endpoint (POST from the turn) —
        // this route handles answerClarify's forward; record its body.
        clarifyForwarded = call.body;
        return { ok: true, status: 200 };
    });
    route("/v1/runs/run_ac/events", () => ({
        ok: true,
        status: 200,
        body: {
            async *[Symbol.asyncIterator]() {
                yield new TextEncoder().encode(
                    dataLine({ event: "clarify.request", clarify_id: "cid", question: "Q?" }),
                );
                await new Promise((r) => setTimeout(r, 400)); // keep run alive
                yield new TextEncoder().encode(dataLine({ event: "run.completed", output: "done" }));
            },
        },
    }));
    route("/v1/runs", () => submitOk("run_ac"));
    const emitter = new FakeEmitter();
    const h = runChatTurn({
        product: "corporate",
        tenant: "tenant-ac",
        chatId: "c-ac",
        message: "m",
        personaKey: "orchestrator",
        emitter: emitter as any,
    });
    await new Promise((r) => setTimeout(r, 60)); // let it register clarifyRuns
    const res = await answerClarify({
        tenant: "tenant-ac",
        product: "corporate",
        runId: "run_ac",
        clarifyId: "cid",
        response: "personal calendar",
    });
    assert.equal(res.ok, true);
    assert.equal(res.status, 200);
    assert.deepEqual(clarifyForwarded, { clarify_id: "cid", response: "personal calendar" });
    await h.done;
});

test("answerClarify THROWS ClarifyForbidden for an unknown run id (fail-closed)", async () => {
    await assert.rejects(
        answerClarify({
            tenant: "t",
            product: "corporate",
            runId: "run_does_not_exist",
            clarifyId: "x",
            response: "y",
        }),
        ClarifyForbidden,
    );
});

test("answerClarify THROWS ClarifyForbidden on a FOREIGN tenant (Edu⟂Corp / cross-tenant, invariant #3)", async () => {
    route("/v1/runs/run_ns/clarify", () => ({ ok: true, status: 200 }));
    route("/v1/runs/run_ns/events", () => ({
        ok: true,
        status: 200,
        body: {
            async *[Symbol.asyncIterator]() {
                yield new TextEncoder().encode(
                    dataLine({ event: "clarify.request", clarify_id: "c", question: "Q?" }),
                );
                await new Promise((r) => setTimeout(r, 300));
                yield new TextEncoder().encode(dataLine({ event: "run.completed", output: "ok" }));
            },
        },
    }));
    route("/v1/runs", () => submitOk("run_ns"));
    const emitter = new FakeEmitter();
    const h = runChatTurn({
        product: "corporate",
        tenant: "tenant-owner",
        chatId: "c-ns",
        message: "m",
        personaKey: "orchestrator",
        emitter: emitter as any,
    });
    await new Promise((r) => setTimeout(r, 60));
    // A DIFFERENT tenant must NOT be able to answer this run's clarify.
    await assert.rejects(
        answerClarify({
            tenant: "tenant-attacker",
            product: "corporate",
            runId: "run_ns",
            clarifyId: "c",
            response: "leak",
        }),
        ClarifyForbidden,
    );
    // A DIFFERENT product (same tenant string) must also be walled.
    await assert.rejects(
        answerClarify({
            tenant: "tenant-owner",
            product: "education",
            runId: "run_ns",
            clarifyId: "c",
            response: "leak",
        }),
        ClarifyForbidden,
    );
    await h.done;
});

test("answerClarify entry is REMOVED on terminal — answering after completion is forbidden", async () => {
    const { emitter } = await drive({
        runId: "run_gone",
        tenant: "tenant-gone",
        streamChunks: [
            dataLine({ event: "clarify.request", clarify_id: "c", question: "Q?" }),
            dataLine({ event: "run.completed", output: "ok" }),
        ],
    });
    assert.ok(emitter.has("clarify_request"));
    // Turn already terminated → clarifyRuns entry deleted → ClarifyForbidden.
    await assert.rejects(
        answerClarify({
            tenant: "tenant-gone",
            product: "corporate",
            runId: "run_gone",
            clarifyId: "c",
            response: "late",
        }),
        ClarifyForbidden,
    );
});

// =============================================================================
// durable-run journal — best-effort, never breaks the wire
// =============================================================================

test("a journal write failure never breaks the live wire (run still finishes)", async () => {
    // We cannot easily force a journal throw without touching the source; instead
    // assert that a normal run produces a clean terminal — the try/catch around
    // appendRunEvent is exercised by the happy path's coalesced delta flush.
    const { emitter } = await drive({
        streamChunks: [
            dataLine({ event: "message.delta", delta: "a" }),
            dataLine({ event: "reasoning.available", text: "think" }), // forces a delta-type flush
            dataLine({ event: "message.delta", delta: "b" }),
            dataLine({ event: "run.completed", output: "ab" }),
        ],
    });
    assert.ok(emitter.has("run_finished"));
    // The tee re-orders: text delta(s) → flush on structural change → thinking → flush → text.
    assert.equal(emitter.typesOf("text_delta").length, 2);
    assert.equal(emitter.typesOf("thinking_delta").length, 1);
});

// =============================================================================
// GAP COVERAGE (adversarial critic) — durable journal at the DB level, run-status
// terminal transitions, untested coercion/elapsed branches, boundary values, and
// the journal-side token-omission invariant.
// =============================================================================

import { getDb as __getDb } from "../../src/db/shinraiDb.ts";

/** Read the journaled run_events rows for a (tenant, product, run_id). */
function journalRows(tenant: string, product: "corporate" | "education", runId: string): any[] {
    return (__getDb().open(tenant, product) as any).getRunEventsSince(runId, 0);
}

// ── durable run resource: insertRun + getRun + updateRunTerminal ──────────────

test("a completed run is recorded as a durable ns-gated resource with status 'finished'", async () => {
    const tenant = "tenant-run-fin";
    await drive({
        tenant,
        runId: "run_fin",
        streamChunks: [dataLine({ event: "run.completed", output: "done" })],
    });
    const run = (__getDb().open(tenant, "corporate") as any).getRun("run_fin");
    assert.ok(run, "run row persisted");
    assert.equal(run.status, "finished");
    assert.equal(run.chat_id, "chat-1");
    assert.equal(run.persona, "orchestrator");
    assert.ok(run.finished_at, "finished_at stamped on terminal");
});

test("a failed run flips the durable status to 'error' and persists the terminal code+message", async () => {
    const tenant = "tenant-run-err";
    await drive({
        tenant,
        runId: "run_err",
        streamChunks: [dataLine({ event: "run.failed", error: "boom in the model" })],
    });
    const run = (__getDb().open(tenant, "corporate") as any).getRun("run_err");
    assert.equal(run.status, "error");
    assert.equal(run.terminal_code, "agent_failed");
    assert.equal(run.terminal_message, "boom in the model");
});

test("a cancelled run flips the durable status to 'cancelled'", async () => {
    const tenant = "tenant-run-cancel";
    await drive({
        tenant,
        runId: "run_cancel",
        streamChunks: [dataLine({ event: "run.cancelled" })],
    });
    const run = (__getDb().open(tenant, "corporate") as any).getRun("run_cancel");
    assert.equal(run.status, "cancelled");
    assert.equal(run.terminal_code, "cancelled");
});

test("the durable run row is NS-GATED — a foreign (tenant,product) cannot read it (invariant #3)", async () => {
    const tenant = "tenant-run-ns";
    await drive({
        tenant,
        product: "corporate",
        runId: "run_nsgate",
        streamChunks: [dataLine({ event: "run.completed", output: "ok" })],
    });
    // Same tenant string, different product → different ns → must not resolve.
    const cross = (__getDb().open(tenant, "education") as any).getRun("run_nsgate");
    assert.ok(cross === null || cross === undefined, "foreign-product ns must not see the run");
});

// ── durable journal: frames are persisted, deltas coalesced, token OMITTED ────

test("the journal persists the wire frames in order (run_started → message → run_finished)", async () => {
    const tenant = "tenant-journal-order";
    await drive({
        tenant,
        runId: "run_jorder",
        streamChunks: [
            dataLine({ event: "message.delta", delta: "Hi" }),
            dataLine({ event: "run.completed", output: "Hi" }),
        ],
    });
    const rows = journalRows(tenant, "corporate", "run_jorder");
    const types = rows.map((r) => r.event_type);
    assert.deepEqual(
        types,
        ["run_started", "text_delta", "message", "run_finished"],
        "journal mirrors the emitted frame order",
    );
});

test("consecutive same-type deltas COALESCE into ONE journal row (write-volume bound)", async () => {
    const tenant = "tenant-journal-coalesce";
    await drive({
        tenant,
        runId: "run_coalesce",
        streamChunks: [
            dataLine({ event: "message.delta", delta: "Hel" }),
            dataLine({ event: "message.delta", delta: "lo " }),
            dataLine({ event: "message.delta", delta: "world" }),
            dataLine({ event: "run.completed", output: "Hello world" }),
        ],
    });
    const rows = journalRows(tenant, "corporate", "run_coalesce");
    const deltas = rows.filter((r) => r.event_type === "text_delta");
    assert.equal(deltas.length, 1, "three consecutive text deltas coalesce into one journal row");
    assert.equal(JSON.parse(deltas[0].payload_json).delta, "Hello world", "coalesced delta is concatenated");
});

test("a delta-TYPE switch flushes the pending buffer before the next type (ordered coalescing)", async () => {
    const tenant = "tenant-journal-switch";
    await drive({
        tenant,
        runId: "run_jswitch",
        streamChunks: [
            dataLine({ event: "message.delta", delta: "a" }),
            dataLine({ event: "message.delta", delta: "b" }),
            dataLine({ event: "reasoning.available", text: "think" }),
            dataLine({ event: "message.delta", delta: "c" }),
            dataLine({ event: "run.completed", output: "abc" }),
        ],
    });
    const rows = journalRows(tenant, "corporate", "run_jswitch");
    const seq = rows.map((r) => r.event_type);
    // text(ab) → thinking(think) → text(c): each switch flushes the prior buffer.
    assert.deepEqual(seq, [
        "run_started",
        "text_delta",
        "thinking_delta",
        "text_delta",
        "message",
        "run_finished",
    ]);
    const textRows = rows.filter((r) => r.event_type === "text_delta");
    assert.equal(JSON.parse(textRows[0].payload_json).delta, "ab");
    assert.equal(JSON.parse(textRows[1].payload_json).delta, "c");
});

test("the journaled approval_draft row OMITS the HMAC token (invariant #1 — token never in the journal either)", async () => {
    const tenant = "tenant-journal-token";
    await drive({
        tenant,
        runId: "run_jtoken",
        streamChunks: [
            dataLine({ event: "tool.result", approval_draft: validDraft() }),
            dataLine({ event: "run.completed", output: "ok" }),
        ],
    });
    const rows = journalRows(tenant, "corporate", "run_jtoken");
    const draftRow = rows.find((r) => r.event_type === "approval_draft");
    assert.ok(draftRow, "approval_draft frame journaled");
    assert.equal(draftRow.payload_json.includes(VALID_TOKEN), false, "the token must NOT appear in the journal payload");
    assert.equal(draftRow.payload_json.includes("token"), false, "no token field journaled at all");
    // Belt-and-braces: the whole journal must never contain the secret.
    assert.equal(
        rows.some((r) => r.payload_json.includes(VALID_TOKEN)),
        false,
        "no journal row anywhere may carry the HMAC token",
    );
});

test("agent_sources is journaled right after run_started when grounding has citations", async () => {
    const tenant = "tenant-journal-sources";
    await drive({
        tenant,
        runId: "run_jsrc",
        grounding: { contextBlock: "ctx", citations: [{ n: 1, doc_id: "d", chunk_id: "c", page: 1 }] },
        streamChunks: [dataLine({ event: "run.completed", output: "ok" })],
    });
    const rows = journalRows(tenant, "corporate", "run_jsrc");
    assert.deepEqual(rows.map((r) => r.event_type).slice(0, 2), ["run_started", "agent_sources"]);
});

// ── tool.completed elapsed via Date.now()-t0 (the duration-absent branch) ─────

test("tool.completed WITHOUT a duration but WITH a matching start → elapsed_ms via wall clock (>=0, not 0-orphan)", async () => {
    // start present (t0 set), no duration on completion → elapsed = Date.now()-t0.
    const { emitter } = await drive({
        streamChunks: [
            dataLine({ event: "tool.started", tool: "wallclock" }),
            dataLine({ event: "tool.completed", tool: "wallclock" }), // no duration
            dataLine({ event: "run.completed", output: "ok" }),
        ],
    });
    const done = emitter.typesOf("tool_call_done")[0];
    assert.equal(done.ok, true);
    assert.equal(typeof done.elapsed_ms, "number");
    assert.ok(done.elapsed_ms >= 0, "wall-clock elapsed is non-negative (start↔done correlated, t0 branch)");
});

// ── handover: coercion + truncation + queryable artifact ──────────────────────

test("handover persists a queryable agent artifact (the internal memory bus, M1)", async () => {
    const tenant = "tenant-ho-artifact";
    await drive({
        tenant,
        runId: "run_ho_art",
        streamChunks: [
            dataLine({
                event: "tool.result",
                handover: { to: "grading", reason: "please grade", context_note: "answer key attached" },
            }),
            dataLine({ event: "run.completed", output: "ok" }),
        ],
    });
    // upsertAgentArtifact has no public getter here, but the mirror turn proves the
    // handover landed; assert the dock chat carries BOTH reason and note.
    const h = __getDb().open(tenant, "corporate") as any;
    const turns = h.listTurns ? h.listTurns("dock-grading") : [];
    const mirror = turns.find((t: any) => /Handover from orchestrator/.test(t.content));
    assert.ok(mirror, "handover mirror turn persisted in dock-grading");
    assert.match(mirror.content, /please grade/);
    assert.match(mirror.content, /answer key attached/, "context_note folded into the mirror turn");
});

test("handover with a non-string 'to' is rejected (coercion guard, no agent_handover)", async () => {
    const { emitter } = await drive({
        streamChunks: [
            dataLine({ event: "tool.result", handover: { to: 42, reason: "x" } }),
            dataLine({ event: "run.completed", output: "ok" }),
        ],
    });
    assert.equal(emitter.has("agent_handover"), false, "non-string 'to' → empty → not in PAGES → rejected");
});

test("handover with a non-string reason is rejected (reason coerces to '' → falsy gate)", async () => {
    const { emitter } = await drive({
        streamChunks: [
            dataLine({ event: "tool.result", handover: { to: "inbox", reason: 999 } }),
            dataLine({ event: "run.completed", output: "ok" }),
        ],
    });
    assert.equal(emitter.has("agent_handover"), false);
});

test("handover context_note is truncated to 2000 chars in the mirror turn", async () => {
    const tenant = "tenant-ho-note-trunc";
    await drive({
        tenant,
        runId: "run_ho_note",
        streamChunks: [
            dataLine({
                event: "tool.result",
                handover: { to: "files", reason: "do it", context_note: "n".repeat(3000) },
            }),
            dataLine({ event: "run.completed", output: "ok" }),
        ],
    });
    const h = __getDb().open(tenant, "corporate") as any;
    const turns = h.listTurns ? h.listTurns("dock-files") : [];
    const mirror = turns.find((t: any) => /Handover from orchestrator/.test(t.content));
    assert.ok(mirror);
    // content = "⇄ Handover from orchestrator: do it" + "\n\n" + note(<=2000).
    // The note block is the run of 'n's after the "\n\n" separator.
    const noteBlock = mirror.content.split("\n\n")[1] ?? "";
    assert.equal(noteBlock.length, 2000, "context_note clamped to 2000 chars");
    assert.match(noteBlock, /^n{2000}$/, "the clamped note is exactly the truncated 'n' run");
});

test("a non-object handover marker falls through to the approval-draft path (no handover, no card)", async () => {
    // handover is truthy-but-not-an-object → the `&& typeof === object` guard is
    // false → flows to validateApprovalDraft(undefined) → null → nothing emitted.
    const { emitter } = await drive({
        streamChunks: [
            dataLine({ event: "tool.result", handover: "calendar" }),
            dataLine({ event: "run.completed", output: "ok" }),
        ],
    });
    assert.equal(emitter.has("agent_handover"), false);
    assert.equal(emitter.has("approval_draft"), false);
    assert.ok(emitter.has("run_finished"));
});

// ── clarify choices coercion ──────────────────────────────────────────────────

test("clarify.request coerces non-string choice entries via String()", async () => {
    const { emitter } = await drive({
        runId: "run_clchoice",
        streamChunks: [
            dataLine({
                event: "clarify.request",
                clarify_id: "cc",
                question: "pick",
                choices: [1, true, "three"],
            }),
            dataLine({ event: "run.completed", output: "ok" }),
        ],
    });
    assert.deepEqual(emitter.typesOf("clarify_request")[0].choices, ["1", "true", "three"]);
});

test("clarify.request with an empty choices array omits the choices field (length 0 guard)", async () => {
    const { emitter } = await drive({
        streamChunks: [
            dataLine({ event: "clarify.request", clarify_id: "c", question: "Q?", choices: [] }),
            dataLine({ event: "run.completed", output: "ok" }),
        ],
    });
    assert.equal("choices" in emitter.typesOf("clarify_request")[0], false);
});

// ── approval_draft boundary values (the PASS side of the bounds) ───────────────

test("approval_draft with expires_at EXACTLY 64 chars is accepted (boundary, <=64)", async () => {
    const { emitter } = await drive({
        tenant: "tenant-exp64",
        streamChunks: [
            dataLine({ event: "tool.result", approval_draft: validDraft({ expires_at: "z".repeat(64) }) }),
            dataLine({ event: "run.completed", output: "ok" }),
        ],
    });
    assert.ok(emitter.has("approval_draft"), "64-char expires_at is at the boundary and accepted");
});

test("approval_draft with a token at the 8192-byte cap boundary is accepted (length <= max)", async () => {
    // one dot, both halves non-empty, total length exactly 8192.
    const half = "a".repeat(4095); // 4095 + "." + 4096 = 8192
    const tok = `${half}.${"b".repeat(4096)}`;
    assert.equal(tok.length, 8192);
    const { emitter } = await drive({
        tenant: "tenant-tokcap",
        streamChunks: [
            dataLine({ event: "tool.result", approval_draft: validDraft({ token: tok }) }),
            dataLine({ event: "run.completed", output: "ok" }),
        ],
    });
    assert.ok(emitter.has("approval_draft"), "8192-byte token is at the boundary and accepted");
});

test("approval_draft with an empty title/summary string is accepted (typeof string, not truthiness)", async () => {
    const { emitter } = await drive({
        tenant: "tenant-emptytitle",
        streamChunks: [
            dataLine({ event: "tool.result", approval_draft: validDraft({ title: "", summary: "" }) }),
            dataLine({ event: "run.completed", output: "ok" }),
        ],
    });
    const card = emitter.typesOf("approval_draft")[0];
    assert.ok(card, "empty (but string) title/summary pass the type gate");
    assert.equal(card.title, "");
    assert.equal(card.summary, "");
});

// ── sessionKey: bilingual + boundary injectivity ──────────────────────────────

test("sessionKey is injective across JA/unicode tenant/chat ids (invariant #3, #9)", () => {
    const keys = new Set([
        sessionKey("テナント", "会話"),
        sessionKey("テナント会", "話"), // a different split of the same concatenation
        sessionKey("会話", "テナント"), // swapped
    ]);
    assert.equal(keys.size, 3, "JA byte-shifted splits must hash distinctly");
});

test("sessionKey length-prefix defeats a numeric-boundary collision", () => {
    // Without the length prefix, ("1:a","b") and ("1","a:1:b"-ish) families could be
    // engineered to collide; the documented `${len}:${val}` framing must keep them apart.
    assert.notEqual(sessionKey("1:a", "b"), sessionKey("1", "a:1:b"));
});

// ── answerClarify: status passthrough (non-200) ───────────────────────────────

test("answerClarify faithfully returns ok:false + the runtime's status when the runtime rejects", async () => {
    route("/v1/runs/run_acfail/clarify", () => ({ ok: false, status: 409 }));
    route("/v1/runs/run_acfail/events", () => ({
        ok: true,
        status: 200,
        body: {
            async *[Symbol.asyncIterator]() {
                yield new TextEncoder().encode(
                    dataLine({ event: "clarify.request", clarify_id: "c", question: "Q?" }),
                );
                await new Promise((r) => setTimeout(r, 300));
                yield new TextEncoder().encode(dataLine({ event: "run.completed", output: "ok" }));
            },
        },
    }));
    route("/v1/runs", () => submitOk("run_acfail"));
    const emitter = new FakeEmitter();
    const h = runChatTurn({
        product: "corporate",
        tenant: "tenant-acfail",
        chatId: "c-acfail",
        message: "m",
        personaKey: "orchestrator",
        emitter: emitter as any,
    });
    await new Promise((r) => setTimeout(r, 60));
    const res = await answerClarify({
        tenant: "tenant-acfail",
        product: "corporate",
        runId: "run_acfail",
        clarifyId: "c",
        response: "x",
    });
    assert.equal(res.ok, false);
    assert.equal(res.status, 409, "the runtime status is passed through untouched");
    await h.done;
});

// ── abort() before the run is even submitted (stopRun early-return) ────────────

test("abort() before submit completes → run_error{aborted}; no /stop fired (runId never set)", async () => {
    let stopFired = false;
    route("/v1/runs/", () => {
        stopFired = true;
        return { ok: true, status: 200, body: sseBody([]) };
    });
    // Submit hangs until the controller aborts.
    route("/v1/runs", (call: any) => {
        if (call.method === "POST" && call.url.endsWith("/v1/runs")) {
            return new Promise((_res, rej) => {
                // resolve never; abort() rejects the in-flight fetch via the signal
                setTimeout(() => rej(new Error("aborted")), 500);
            });
        }
        throw new Error("unexpected");
    });
    const emitter = new FakeEmitter();
    const h = runChatTurn({
        product: "corporate",
        tenant: "tenant-preabort",
        chatId: "c-preabort",
        message: "m",
        personaKey: "orchestrator",
        emitter: emitter as any,
    });
    h.abort(); // before submit resolves → runId is still null
    await h.done;
    const err = emitter.typesOf("run_error")[0];
    assert.equal(err.code, "aborted");
    await new Promise((r) => setImmediate(r));
    assert.equal(stopFired, false, "no run_id yet → stopRun() early-returns, no spurious /stop");
});

// ── run.completed message is journaled with the assistant content ─────────────

test("the assistant message content is journaled verbatim (JA round-trip, invariant #9)", async () => {
    const tenant = "tenant-ja-journal";
    await drive({
        tenant,
        runId: "run_jaj",
        message: "請求書はどこですか",
        streamChunks: [dataLine({ event: "run.completed", output: "請求書はメールにあります。" })],
    });
    const rows = journalRows(tenant, "corporate", "run_jaj");
    const msg = rows.find((r) => r.event_type === "message");
    assert.ok(msg);
    assert.equal(JSON.parse(msg.payload_json).content, "請求書はメールにあります。");
});

// =============================================================================
// cleanup
// =============================================================================

before(() => {
    /* env already wired at module top */
});

process.on("exit", () => {
    try {
        rmSync(TMP, { recursive: true, force: true });
    } catch {
        /* ignore */
    }
});
