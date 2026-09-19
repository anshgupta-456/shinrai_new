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
    seamComplete,
    seamEnabled,
    seamModel,
    seamWorkloadClass,
    type InferenceSurface,
} from "../../src/lib/inferenceSeam.ts";
import {
    clearTemplateCache,
    renderWithTemplate,
    type ChatTemplate,
} from "../../src/lib/chatTemplate.ts";
import type { LlmMessage } from "../../src/lib/llm.ts";

// The two framings the shipped manifests declare, verbatim. They are DATA here for the
// same reason they are data there: naming a family is the bug this whole change removed,
// so a test that re-derived them from a family label would be re-introducing it.
const FOLDED: ChatTemplate = {
    system_role: "folded",
    user: { prefix: "<start_of_turn>user\n", suffix: "<end_of_turn>\n" },
    assistant: { prefix: "<start_of_turn>model\n", suffix: "<end_of_turn>\n" },
    generation_prefix: "<start_of_turn>model\n",
    stop: ["<end_of_turn>"],
};

const NATIVE: ChatTemplate = {
    system_role: "native",
    system: { prefix: "<|im_start|>system\n", suffix: "<|im_end|>\n" },
    user: { prefix: "<|im_start|>user\n", suffix: "<|im_end|>\n" },
    assistant: { prefix: "<|im_start|>assistant\n", suffix: "<|im_end|>\n" },
    generation_prefix: "<|im_start|>assistant\n",
    stop: ["<|im_end|>"],
};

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

test("a folded template never invents a system turn", () => {
    // The replacement for the old name-based `templateFor`. There is no table to recognise
    // a family with any more: the manifest declares the framing and Spark publishes it per
    // alias, so the only thing left to pin is that the renderer honours what it is handed.
    // `folded` is structural — a model with no system turn that is handed one sees tokens it
    // never saw in training, and the output degrades rather than erroring.
    const out = renderWithTemplate(FOLDED, [
        { role: "system", content: "S" },
        { role: "user", content: "U" },
    ]);
    assert.ok(!out.includes("system"), "a folded model has no system turn to emit");
});

test("a native template emits the system turn it declares", () => {
    const out = renderWithTemplate(NATIVE, [
        { role: "system", content: "S" },
        { role: "user", content: "U" },
    ]);
    assert.match(out, /<\|im_start\|>system\nS<\|im_end\|>/);
});

test("seamModel defaults to the topology's pinned alias", () => {
    withEnv({ SHINRAI_SPARK_GENIUS_MODEL: undefined }, () => assert.equal(seamModel(), "genius"));
    withEnv({ SHINRAI_SPARK_GENIUS_MODEL: " gemma-4-12b-it " }, () =>
        assert.equal(seamModel(), "gemma-4-12b-it"),
    );
});

// ── prompt rendering ─────────────────────────────────────────────────────────

test("folded: the system prompt joins the first user turn, not a role of its own", () => {
    // This family has no system role. Emitting `<start_of_turn>system` would put a token
    // sequence in front of the model that it never saw in training.
    const msgs: LlmMessage[] = [
        { role: "system", content: "You are terse." },
        { role: "user", content: "Summarise this." },
    ];
    const out = renderWithTemplate(FOLDED, msgs);
    assert.ok(!out.includes("<start_of_turn>system"), "must not invent a system turn");
    assert.match(out, /<start_of_turn>user\nYou are terse\.\n\nSummarise this\.<end_of_turn>/);
    assert.ok(out.endsWith("<start_of_turn>model\n"), "must end primed for the model turn");
});

test("folded: multi-turn keeps assistant turns and folds system only ONCE", () => {
    const msgs: LlmMessage[] = [
        { role: "system", content: "SYS" },
        { role: "user", content: "one" },
        { role: "assistant", content: "first" },
        { role: "user", content: "two" },
    ];
    const out = renderWithTemplate(FOLDED, msgs);
    assert.equal(out.match(/SYS/g)?.length, 1, "system folded exactly once");
    assert.match(out, /<start_of_turn>model\nfirst<end_of_turn>/);
    assert.match(out, /<start_of_turn>user\ntwo<end_of_turn>/);
});

test("folded: a system-only conversation still reaches the model as a user turn", () => {
    const out = renderWithTemplate(FOLDED, [{ role: "system", content: "ONLY" }]);
    assert.match(out, /<start_of_turn>user\nONLY<end_of_turn>/);
    assert.ok(out.endsWith("<start_of_turn>model\n"));
});

test("native: every role is emitted verbatim and the assistant turn is primed", () => {
    const out = renderWithTemplate(NATIVE, [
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

test("seamComplete declines when the role declares no framing, before generating", async () => {
    // The replacement for "unknown model family". There is no family list to be unknown to
    // any more: /v1/status either publishes a framing for this alias or it does not, and
    // refusing beats rendering with a framing the model never saw — a wrong template does
    // not raise, it quietly costs output quality, which no test downstream would catch.
    const realFetch = globalThis.fetch;
    clearTemplateCache();
    let generated = false;
    globalThis.fetch = (async (url: string | URL) => {
        const u = String(url);
        if (u.includes("/v1/status")) {
            return new Response(
                JSON.stringify({ aliases: [{ alias: "genius" }, { alias: "embed" }] }),
                { status: 200, headers: { "content-type": "application/json" } },
            );
        }
        generated = true;
        throw new Error("must not generate without a declared framing");
    }) as unknown as typeof fetch;
    try {
        const res = await withEnv(
            {
                SHINRAI_INFERENCE_SEAM: "1",
                SHINRAI_INFERENCE_SEAM_MEETINGS: "1",
                SHINRAI_SPARK_URL: "http://127.0.0.1:8900",
                SHINRAI_SPARK_GENIUS_MODEL: "genius",
            },
            () =>
                seamComplete({
                    surface: "meeting.minutes",
                    messages: [{ role: "user", content: "x" }],
                    tenantId: "tenant-corp-0001",
                }),
        );
        assert.equal(res.ok, false);
        assert.equal(res.ok === false && res.reason, "no_template_declared");
        assert.equal(generated, false, "nothing may be sent before the framing is known");
    } finally {
        globalThis.fetch = realFetch;
        clearTemplateCache();
    }
});

test("an unreachable plane is a gateway error, not an undeclared template", async () => {
    // These two used to collapse into one reason, which sends an operator to the manifest
    // hunting a missing field when the actual fault is that the gateway is down — the same
    // two-planes-that-look-alike confusion this module was rewritten to remove.
    clearTemplateCache();
    const res = await withEnv(
        {
            SHINRAI_INFERENCE_SEAM: "1",
            SHINRAI_INFERENCE_SEAM_MEETINGS: "1",
            // Port 1 is reserved and refuses fast — no live dependency in this test.
            SHINRAI_SPARK_URL: "http://127.0.0.1:1",
            SHINRAI_SPARK_GENIUS_MODEL: "genius",
        },
        () =>
            seamComplete({
                surface: "meeting.minutes",
                messages: [{ role: "user", content: "x" }],
                tenantId: "tenant-corp-0001",
            }),
    );
    clearTemplateCache();
    assert.equal(res.ok, false);
    assert.equal(res.ok === false && res.reason, "gateway_error");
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
