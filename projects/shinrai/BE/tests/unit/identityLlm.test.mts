/**
 * W4.1 — ingest-time identity LLM rung. Default OFF. Fail-soft.
 * Never mutates cited chunk content.
 */
import { test } from "node:test";
import assert from "node:assert/strict";
import {
    brainDocumentTitle,
    enrichIdentityCard,
    identityLlmEnabled,
    mergeIdentityCard,
    needsIdentityLlm,
    parseIdentityLlm,
    withIdentityIndexArgs,
} from "../../src/lib/identityLlm.ts";

const FALLBACK = {
    source: "filename_fallback",
    title_text: "scan_0042",
    confidence: 0.3,
    lang: "en",
};

test("gate is off unless the env value is exactly 1", () => {
    assert.equal(identityLlmEnabled(undefined), false);
    assert.equal(identityLlmEnabled("0"), false);
    assert.equal(identityLlmEnabled("1"), true);
});

test("needsIdentityLlm is true for filename_fallback and missing issuer", () => {
    assert.equal(needsIdentityLlm(FALLBACK), true);
    assert.equal(needsIdentityLlm({ source: "deterministic", issuer: "VanArsdel Ltd." }), false);
    assert.equal(needsIdentityLlm(undefined), true);
});

test("parseIdentityLlm accepts JSON and ignores junk keys", () => {
    const parsed = parseIdentityLlm(
        '{"issuer":"VanArsdel Ltd.","title_text":"IR Pack","doc_type":"report","lang":"en","period":{"fy":2023,"quarter":"Q2"},"evil":true}',
    );
    assert.deepEqual(parsed, {
        issuer: "VanArsdel Ltd.",
        title_text: "IR Pack",
        doc_type: "report",
        lang: "en",
        period: { fy: 2023, quarter: "Q2" },
    });
    assert.equal(parseIdentityLlm("not json"), null);
    assert.equal(parseIdentityLlm('{"doc_type":"malware"}'), null);
});

test("mergeIdentityCard fills empty fields and does not overwrite deterministic issuer", () => {
    const merged = mergeIdentityCard(
        { source: "deterministic", issuer: "北風工業", lang: "ja" },
        { issuer: "Wrong Co", title_text: "請求書", doc_type: "invoice" },
    );
    assert.equal(merged.issuer, "北風工業");
    assert.equal(merged.source, "deterministic");
    assert.equal(merged.title_text, "請求書");
    assert.equal(merged.doc_type, "invoice");
});

test("mergeIdentityCard replaces filename-stem title_text on filename_fallback", () => {
    const merged = mergeIdentityCard(
        { source: "filename_fallback", title_text: "scan_0042", lang: "en", confidence: 0.3 },
        { issuer: "VanArsdel Ltd.", title_text: "IR Pack" },
    );
    assert.equal(merged.issuer, "VanArsdel Ltd.");
    assert.equal(merged.title_text, "IR Pack");
    assert.equal(merged.source, "llm");
});

test("gate off skips the model and leaves filename_fallback unchanged", async () => {
    let called = 0;
    const out = await enrichIdentityCard(FALLBACK, "cover page", "scan.pdf", {
        enabled: false,
        fastlaneUrl: "http://127.0.0.1:9",
        complete: async () => {
            called += 1;
            return '{"issuer":"Nope"}';
        },
    });
    assert.equal(called, 0);
    assert.equal(out?.source, "filename_fallback");
    assert.equal(out?.title_text, "scan_0042");
});

test("no fastlane skips even when the gate is on", async () => {
    let called = 0;
    const out = await enrichIdentityCard(FALLBACK, "cover", "a.pdf", {
        enabled: true,
        fastlaneUrl: null,
        complete: async () => {
            called += 1;
            return '{"issuer":"Nope"}';
        },
    });
    assert.equal(called, 0);
    assert.equal(out?.source, "filename_fallback");
});

test("gate on fills issuer from JSON and never invents when the model throws", async () => {
    const ok = await enrichIdentityCard(FALLBACK, "VanArsdel Ltd. IR Pack FY2023", "x.pdf", {
        enabled: true,
        fastlaneUrl: "http://127.0.0.1:9",
        complete: async () => '{"issuer":"VanArsdel Ltd.","title_text":"IR Pack","doc_type":"report"}',
    });
    assert.equal(ok?.issuer, "VanArsdel Ltd.");
    assert.equal(ok?.source, "llm");
    assert.equal(ok?.title_text, "IR Pack");

    const fail = await enrichIdentityCard(FALLBACK, "cover", "x.pdf", {
        enabled: true,
        fastlaneUrl: "http://127.0.0.1:9",
        complete: async () => {
            throw new Error("fastlane down");
        },
    });
    assert.equal(fail?.source, "filename_fallback");
    assert.ok(!("issuer" in (fail ?? {})));
});

test("brainDocumentTitle prefers issuer and title_text over the filename", () => {
    assert.equal(
        brainDocumentTitle("scan.pdf", { issuer: "VanArsdel Ltd.", title_text: "IR Pack" }),
        "VanArsdel Ltd. — IR Pack",
    );
    assert.equal(brainDocumentTitle("scan.pdf", { source: "filename_fallback" }), "scan.pdf");
});

test("withIdentityIndexArgs never rewrites cited chunk content", async () => {
    const chunks = [{ index: 0, content: "合計: 1,234", primary_content: "合計: 1,234" }];
    const out = await withIdentityIndexArgs(
        {
            document_id: "d1",
            title: "scan.pdf",
            chunks,
            identity: FALLBACK,
        },
        "VanArsdel Ltd. IR Pack",
        "scan.pdf",
        {
            enabled: true,
            fastlaneUrl: "http://127.0.0.1:9",
            complete: async () => '{"issuer":"VanArsdel Ltd.","title_text":"IR Pack"}',
        },
    );
    // `identity` is whatever the model returned, so the module types it `unknown` on
    // purpose. Reading a field in a test means naming the shape being asserted.
    assert.equal((out.identity as { issuer?: string } | undefined)?.issuer, "VanArsdel Ltd.");
    assert.equal(out.title, "VanArsdel Ltd. — IR Pack");
    assert.equal(out.chunks[0].content, "合計: 1,234");
    assert.equal(chunks[0].content, "合計: 1,234");
});
