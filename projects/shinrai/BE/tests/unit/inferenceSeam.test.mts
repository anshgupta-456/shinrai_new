/**
 * inferenceSeam.test.mts — the seam's decision rules, without a gateway.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Everything asserted here is a decision the seam makes BEFORE any network call:
 * whether a surface may cross, which template frames the prompt, and whether a
 * completion is usable. Those are the parts that can silently degrade output, so
 * they are the parts pinned here. The transport itself is Spark's own contract
 * suite and is not re-tested from Core.
 *
 * The load-bearing property throughout: every negative answer is `{ok:false}` with
 * a reason, never a throw. A seam that can throw is a new way for an inbox to fail
 * to triage, which is strictly worse than the slower lane it replaced.
 */

import assert from "node:assert/strict";
import { test } from "node:test";

import {
    extractJson,
    renderPrompt,
    seamComplete,
    seamEnabled,
    seamModel,
    seamWorkloadClass,
    templateFor,
    type InferenceSurface,
} from "../../src/lib/inferenceSeam.ts";
import type { LlmMessage } from "../../src/lib/llm.ts";

const SURFACES: InferenceSurface[] = [
    "email.triage",
    "email.overview",
    "meeting.minutes",
    "meeting.notes",
    "exam.consistency",
    "grading.consistency",
];

const FAMILY_OFF = {
    SHINRAI_INFERENCE_SEAM_EMAIL: undefined,
    SHINRAI_INFERENCE_SEAM_MEETINGS: undefined,
    SHINRAI_INFERENCE_SEAM_EDUCATION: undefined,
} as const;

function withEnv<T>(vars: Record<string, string | undefined>, fn: () => T): T {
    const saved = new Map<string, string | undefined>();
    for (const [k, v] of Object.entries(vars)) {
        saved.set(k, process.env[k]);
        if (v === undefined) delete process.env[k];
        else process.env[k] = v;
    }
    try {
        return fn();
    } finally {
        for (const [k, v] of saved) {
            if (v === undefined) delete process.env[k];
            else process.env[k] = v;
        }
    }
}

// ── the gate ─────────────────────────────────────────────────────────────────

test("seamEnabled is fail-closed: global flag, surface flag AND a gateway, all three", () => {
    const spark = "http://127.0.0.1:8900";
    for (const surface of SURFACES) {
        // nothing set
        withEnv(
            {
                SHINRAI_INFERENCE_SEAM: undefined,
                ...FAMILY_OFF,
                SHINRAI_SPARK_URL: spark,
            },
            () => assert.equal(seamEnabled(surface), false, `${surface}: no flags`),
        );
        // global only
        withEnv(
            {
                SHINRAI_INFERENCE_SEAM: "1",
                ...FAMILY_OFF,
                SHINRAI_SPARK_URL: spark,
            },
            () => assert.equal(seamEnabled(surface), false, `${surface}: global only`),
        );
    }
});

test("a surface flag does not open the OTHER family's surfaces", () => {
    withEnv(
        {
            SHINRAI_INFERENCE_SEAM: "1",
            SHINRAI_INFERENCE_SEAM_EMAIL: "1",
            SHINRAI_INFERENCE_SEAM_MEETINGS: undefined,
            SHINRAI_INFERENCE_SEAM_EDUCATION: undefined,
            SHINRAI_SPARK_URL: "http://127.0.0.1:8900",
        },
        () => {
            assert.equal(seamEnabled("email.triage"), true);
            assert.equal(seamEnabled("email.overview"), true);
            // Minutes are correctness-critical JA — they need their own opt-in.
            assert.equal(seamEnabled("meeting.minutes"), false);
            assert.equal(seamEnabled("meeting.notes"), false);
            // Education advisory checks are fire-and-forget; they must not
            // ride the email flag onto the plane.
            assert.equal(seamEnabled("exam.consistency"), false);
            assert.equal(seamEnabled("grading.consistency"), false);
        },
    );
    withEnv(
        {
            SHINRAI_INFERENCE_SEAM: "1",
            SHINRAI_INFERENCE_SEAM_EMAIL: undefined,
            SHINRAI_INFERENCE_SEAM_MEETINGS: undefined,
            SHINRAI_INFERENCE_SEAM_EDUCATION: "1",
            SHINRAI_SPARK_URL: "http://127.0.0.1:8900",
        },
        () => {
            assert.equal(seamEnabled("exam.consistency"), true);
            assert.equal(seamEnabled("grading.consistency"), true);
            assert.equal(seamEnabled("email.triage"), false);
            assert.equal(seamEnabled("meeting.minutes"), false);
        },
    );
});

test("both flags set but NO gateway → still closed", () => {
    withEnv(
        {
            SHINRAI_INFERENCE_SEAM: "1",
            SHINRAI_INFERENCE_SEAM_EMAIL: "1",
            SHINRAI_INFERENCE_SEAM_MEETINGS: "1",
            SHINRAI_INFERENCE_SEAM_EDUCATION: "1",
            SHINRAI_SPARK_URL: undefined,
        },
        () => {
            for (const s of SURFACES) assert.equal(seamEnabled(s), false, s);
        },
    );
});

test("only \"1\" opens the gate; whitespace is tolerated, truthy-looking words are not", () => {
    const spark = "http://127.0.0.1:8900";
    for (const val of ["0", "true", "yes", "", "TRUE", "on", "11"]) {
        withEnv(
            {
                SHINRAI_INFERENCE_SEAM: val,
                SHINRAI_INFERENCE_SEAM_EMAIL: "1",
                SHINRAI_SPARK_URL: spark,
            },
            () => assert.equal(seamEnabled("email.triage"), false, `value ${JSON.stringify(val)}`),
        );
    }
    // Trimmed, matching silStrangler's SIL_ORCHESTRATOR convention: a stray space
    // in an env file should not silently leave the seam off.
    for (const val of ["1", " 1", "1 ", " 1 "]) {
        withEnv(
            {
                SHINRAI_INFERENCE_SEAM: val,
                SHINRAI_INFERENCE_SEAM_EMAIL: "1",
                SHINRAI_SPARK_URL: spark,
            },
            () => assert.equal(seamEnabled("email.triage"), true, `value ${JSON.stringify(val)}`),
        );
    }
});

// ── template selection ───────────────────────────────────────────────────────

test("templateFor recognises the pinned genius alias and the gemma family", () => {
    for (const m of ["genius", "gemma-4-26b-a4b-qat", "GEMMA-4-12B-IT"]) {
        assert.equal(templateFor(m), "gemma", m);
    }
});

test("templateFor returns null for anything unrecognised — it never guesses", () => {
    // A wrong template does not error, it silently costs output quality. So the
    // honest answer to an unknown model is "decline", not "probably chatml".
    for (const m of ["", "   ", "llama-3", "mistral-7b", "some-new-model", "embed"]) {
        assert.equal(templateFor(m), null, JSON.stringify(m));
    }
});

test("seamModel defaults to the topology's pinned alias", () => {
    withEnv({ SHINRAI_SPARK_GENIUS_MODEL: undefined }, () => assert.equal(seamModel(), "genius"));
    withEnv({ SHINRAI_SPARK_GENIUS_MODEL: " gemma-4-12b-it " }, () =>
        assert.equal(seamModel(), "gemma-4-12b-it"),
    );
});

// ── prompt rendering ─────────────────────────────────────────────────────────

test("gemma: system is folded into the first user turn, not given a role of its own", () => {
    // Gemma has no system role. Emitting `<start_of_turn>system` would put a token
    // sequence in front of the model that it never saw in training.
    const msgs: LlmMessage[] = [
        { role: "system", content: "You are terse." },
        { role: "user", content: "Summarise this." },
    ];
    const out = renderPrompt("gemma", msgs);
    assert.ok(!out.includes("<start_of_turn>system"), "must not invent a system turn");
    assert.match(out, /<start_of_turn>user\nYou are terse\.\n\nSummarise this\.<end_of_turn>/);
    assert.ok(out.endsWith("<start_of_turn>model\n"), "must end primed for the model turn");
});

test("gemma: multi-turn keeps assistant turns and folds system only ONCE", () => {
    const msgs: LlmMessage[] = [
        { role: "system", content: "SYS" },
        { role: "user", content: "one" },
        { role: "assistant", content: "first" },
        { role: "user", content: "two" },
    ];
    const out = renderPrompt("gemma", msgs);
    assert.equal(out.match(/SYS/g)?.length, 1, "system folded exactly once");
    assert.match(out, /<start_of_turn>model\nfirst<end_of_turn>/);
    assert.match(out, /<start_of_turn>user\ntwo<end_of_turn>/);
});

test("gemma: a system-only conversation still reaches the model as a user turn", () => {
    const out = renderPrompt("gemma", [{ role: "system", content: "ONLY" }]);
    assert.match(out, /<start_of_turn>user\nONLY<end_of_turn>/);
    assert.ok(out.endsWith("<start_of_turn>model\n"));
});

test("chatml: every role is emitted verbatim and the assistant turn is primed", () => {
    const out = renderPrompt("chatml", [
        { role: "system", content: "S" },
        { role: "user", content: "U" },
    ]);
    assert.match(out, /<\|im_start\|>system\nS<\|im_end\|>/);
    assert.match(out, /<\|im_start\|>user\nU<\|im_end\|>/);
    assert.ok(out.endsWith("<|im_start|>assistant\n"));
});

// ── JSON recovery (stands in for response_format, which /v1/generate lacks) ───

test("extractJson accepts a bare object", () => {
    assert.equal(extractJson('{"a":1}'), '{"a":1}');
});

test("extractJson recovers from a code fence and from leading prose", () => {
    assert.equal(extractJson('```json\n{"a":1}\n```'), '{"a":1}');
    assert.equal(extractJson('Sure! Here you go: {"a":1}'), '{"a":1}');
});

test("extractJson returns null when nothing parses — a half-read verdict is worse than none", () => {
    for (const bad of ["", "   ", "not json at all", "{unclosed", '{"a":}']) {
        assert.equal(extractJson(bad), null, JSON.stringify(bad));
    }
});

test("extractJson rejects non-object JSON (a bare scalar is not a verdict)", () => {
    for (const scalar of ["42", '"a string"', "true", "null"]) {
        assert.equal(extractJson(scalar), null, scalar);
    }
});

// ── the fail-soft contract ───────────────────────────────────────────────────

test("advisory education checks are bulk; user-waiting surfaces stay interactive", () => {
    // Spark's classes are interactive / bulk / maintenance — there is no
    // "batch". Fire-and-forget exam/grading passes must not share the
    // interactive queue with triage and minutes (D-010).
    assert.equal(seamWorkloadClass("exam.consistency"), "bulk");
    assert.equal(seamWorkloadClass("grading.consistency"), "bulk");
    assert.equal(seamWorkloadClass("email.triage"), "interactive");
    assert.equal(seamWorkloadClass("email.overview"), "interactive");
    assert.equal(seamWorkloadClass("meeting.minutes"), "interactive");
    assert.equal(seamWorkloadClass("meeting.notes"), "interactive");
});

test("seamComplete resolves (never throws) when the plane is unconfigured", async () => {
    for (const surface of SURFACES) {
        const res = await withEnv(
            { SHINRAI_INFERENCE_SEAM: undefined, SHINRAI_SPARK_URL: undefined },
            () => seamComplete({ surface, messages: [{ role: "user", content: "x" }] }),
        );
        assert.equal(res.ok, false, surface);
        assert.equal(res.ok === false && res.reason, "unconfigured", surface);
    }
});

test("seamComplete declines without a tenant rather than borrowing an identity", async () => {
    // A shared/absent identity would put one tenant's email on another's budget.
    const res = await withEnv(
        {
            SHINRAI_INFERENCE_SEAM: "1",
            SHINRAI_INFERENCE_SEAM_EMAIL: "1",
            SHINRAI_SPARK_URL: "http://127.0.0.1:8900",
        },
        () =>
            seamComplete({
                surface: "email.triage",
                messages: [{ role: "user", content: "x" }],
                tenantId: "   ",
            }),
    );
    assert.equal(res.ok, false);
    assert.equal(res.ok === false && res.reason, "no_tenant");
});

test("seamComplete declines an unknown model family BEFORE reaching the network", async () => {
    const res = await withEnv(
        {
            SHINRAI_INFERENCE_SEAM: "1",
            SHINRAI_INFERENCE_SEAM_MEETINGS: "1",
            SHINRAI_SPARK_URL: "http://127.0.0.1:8900",
            SHINRAI_SPARK_GENIUS_MODEL: "some-unreleased-model",
        },
        () =>
            seamComplete({
                surface: "meeting.minutes",
                messages: [{ role: "user", content: "x" }],
                tenantId: "tenant-corp-0001",
            }),
    );
    assert.equal(res.ok, false);
    assert.equal(res.ok === false && res.reason, "unknown_model_family");
    assert.equal(res.ok === false && res.detail, "some-unreleased-model");
});

test("a disabled surface reports `disabled`, not `unconfigured`, when a gateway exists", async () => {
    const res = await withEnv(
        {
            SHINRAI_INFERENCE_SEAM: "1",
            SHINRAI_INFERENCE_SEAM_MEETINGS: undefined,
            SHINRAI_SPARK_URL: "http://127.0.0.1:8900",
        },
        () =>
            seamComplete({
                surface: "meeting.minutes",
                messages: [{ role: "user", content: "x" }],
                tenantId: "tenant-corp-0001",
            }),
    );
    assert.equal(res.ok, false);
    // The distinction matters operationally: "disabled" is a deliberate hold,
    // "unconfigured" means the plane is missing.
    assert.equal(res.ok === false && res.reason, "disabled");
});

test("an unreachable gateway degrades to `gateway_error` instead of throwing", async () => {
    const res = await withEnv(
        {
            SHINRAI_INFERENCE_SEAM: "1",
            SHINRAI_INFERENCE_SEAM_EMAIL: "1",
            // Port 1 is reserved and refuses fast — no live dependency in this test.
            SHINRAI_SPARK_URL: "http://127.0.0.1:1",
            SHINRAI_SPARK_GENIUS_MODEL: "genius",
        },
        () =>
            seamComplete({
                surface: "email.triage",
                messages: [{ role: "user", content: "x" }],
                tenantId: "tenant-corp-0001",
            }),
    );
    assert.equal(res.ok, false);
    assert.equal(res.ok === false && res.reason, "gateway_error");
});
