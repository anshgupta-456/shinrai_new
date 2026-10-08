/**
 * replyDraft.test.mts — the deterministic half of the RAG reply drafter (lib/google/replyDraft.ts).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * The model writes the words; everything that decides whether those words can be trusted is pure and pinned here:
 * which language to answer in, who it goes to, what to ask the Brain, which sources the model may cite, how its
 * [n] markers map back to real excerpts, and which figures appear in no source at all.
 */
import assert from "node:assert/strict";
import test from "node:test";

import type { AnswerCitation } from "../../../events/protocol.ts";
import {
    __test,
    autoDraftEnabled,
    finalizeDraft,
    placeholdersIn,
    replyLanguage,
    replyTarget,
    retrievalQuery,
    selectSources,
    stripQuoted,
    unverifiedFigures,
} from "../../src/lib/google/replyDraft.ts";

function cite(ref: number, document_id: string, quote: string, title = document_id): AnswerCitation {
    return {
        ref,
        document_id,
        title,
        chunk_id: `${document_id}-c${ref}`,
        chunk_index: ref - 1,
        page_start: 1,
        page_end: 1,
        char_start: 0,
        char_end: quote.length,
        evidence_type: "chunk",
        quote,
    };
}

function msg(from: string, to: string[], body: string, sent = "2026-10-06T00:00:00.000Z", id = `m-${Math.random()}`) {
    return { message_id: id, from_addr: from, to_addrs: JSON.stringify(to), body_text: body, snippet: "", sent_at: sent };
}

// ── language ─────────────────────────────────────────────────────────────────────────────────────────────────

test("a Japanese email is answered in Japanese, even when it carries English codes", () => {
    assert.equal(replyLanguage("見積依頼：ポンプ部品\nPUMP-JA-MARKER：ポンプ部品の見積をお願いいたします。"), "ja");
});

test("an English email is answered in English, even when it names a Japanese person", () => {
    assert.equal(replyLanguage("Hello, could you send the Q4 invoice? Thanks, 田中"), "en");
});

test("an English email that quotes a Japanese closing is still answered in English", () => {
    assert.equal(
        replyLanguage(
            "Hi team, please send the signed PO and the delivery schedule for next week, as discussed on the call. " +
                "Our Osaka office says よろしくお願いします. Thanks, Aiko",
        ),
        "en",
    );
});

test("a short Japanese note with English product codes is Japanese", () => {
    assert.equal(replyLanguage("Quasar-9 PO-4471 の件、了解です。"), "ja");
});

test("a kanji-heavy note without kana still reads as Japanese", () => {
    assert.equal(replyLanguage("見積書送付依頼 単価 数量 納期"), "ja");
});

// ── who it goes to ───────────────────────────────────────────────────────────────────────────────────────────

const ME = "owner@corp.example";

test("the reply goes to the newest sender who is not the owner", () => {
    const t = replyTarget(
        [msg("Tanaka <tanaka@valve.example>", [ME], "見積をお願いいたします。"), msg("sato@corp-partner.example", [ME], "Any update?")],
        ME,
    );
    assert.equal(t?.to, "sato@corp-partner.example");
    assert.equal(t?.mode, "reply");
});

test("when the owner spoke last, the draft is a follow-up to whom the owner wrote", () => {
    const t = replyTarget(
        [msg("buyer@customer.example", [ME], "Could you quote?"), msg(`Owner <${ME}>`, ["buyer@customer.example"], "Here it is.")],
        ME,
    );
    assert.equal(t?.mode, "follow_up");
    assert.equal(t?.to, "buyer@customer.example");
});

test("an unknown owner (no mailbox address) replies to the last sender", () => {
    const t = replyTarget([msg("a@x.example", ["b@y.example"], "hi")], "");
    assert.equal(t?.to, "a@x.example");
    assert.equal(t?.mode, "reply");
});

test("no messages, no target", () => {
    assert.equal(replyTarget([], ME), null);
});

// ── what to ask the Brain ────────────────────────────────────────────────────────────────────────────────────

test("quoted lines and the quoted thread under a reply header are not the message", () => {
    const body = [
        "Yes, please send the price list.",
        "",
        "> earlier line quoted with a marker",
        "On Mon, 5 Oct 2026 at 10:00, Sato <sato@x.example> wrote:",
        "the whole older message",
    ].join("\n");
    assert.equal(stripQuoted(body), "Yes, please send the price list.");
});

test("a Japanese Gmail quote header ends the message too", () => {
    const body = "承知しました。\n\n2026年10月5日(月) 10:00 Aiko Sato <sato@shristy-trading.example>:\n古いメッセージ";
    assert.equal(stripQuoted(body), "承知しました。");
});

test("a forward keeps what it forwards — that is the content to act on", () => {
    const body = "FYI below.\n\n---------- Forwarded message ---------\nFrom: x@y.example\nPO 4471: 300 pumps.";
    assert.match(stripQuoted(body), /PO 4471: 300 pumps/);
});

test("the retrieval query is the subject plus the message's own words, flattened and bounded", () => {
    const q = retrievalQuery("Re: 見積依頼：ポンプ部品", "数量は120個、\n\n納期は11月28日を希望します。\n> 古い引用");
    assert.equal(q, "見積依頼：ポンプ部品 数量は120個、 納期は11月28日を希望します。");
    assert.ok(retrievalQuery("s", "x".repeat(5000)).length <= 800);
});

// ── which sources the model may cite ─────────────────────────────────────────────────────────────────────────

test("the thread's own Brain entry and duplicate excerpts are not offered; the rest are renumbered", () => {
    const sources = selectSources(
        [
            cite(1, "email-thread-t1", "the thread itself"),
            cite(2, "att_price", "Quasar-9 pump 4250"),
            cite(3, "att_price", "Quasar-9 pump 4250"),
            cite(4, "file_terms", "net 30 days"),
            cite(5, "file_empty", "   "),
        ],
        new Set(["email-thread-t1"]),
    );
    assert.deepEqual(
        sources.map((s) => [s.ref, s.document_id]),
        [
            [1, "att_price"],
            [2, "file_terms"],
        ],
    );
});

test("at most `max` sources are offered", () => {
    const many = Array.from({ length: 10 }, (_, i) => cite(i + 1, `doc${i}`, `fact ${i}`));
    assert.equal(selectSources(many, new Set(), 6).length, 6);
});

// ── figures no source states ─────────────────────────────────────────────────────────────────────────────────

test("a figure found in the evidence is verified, one found nowhere is flagged", () => {
    const evidence = "Quasar-9 pump 4250 JPY. Seal kit 980. 数量は120個、納期は11月28日";
    assert.deepEqual(unverifiedFigures("The unit price is 4,250 yen for 120 units, delivery 11/28.", evidence), []);
    assert.deepEqual(unverifiedFigures("We can offer 5,000 yen per unit.", evidence), ["5,000"]);
});

test("Japanese units, full-width digits, years, markers and placeholders are handled", () => {
    const evidence = "委託料は月額38万円とし、毎月25日までに支払う";
    assert.deepEqual(unverifiedFigures("委託料は月額380,000円です[1]。", evidence), []);
    assert.deepEqual(unverifiedFigures("月額３８万円、毎月２５日払いです。", evidence), []);
    assert.deepEqual(unverifiedFigures("2026年もよろしくお願いいたします。", evidence), []);
    assert.deepEqual(unverifiedFigures("単価は【要確認：単価 4900】です。", evidence), []);
    assert.deepEqual(unverifiedFigures("値引きは15%です。", evidence), ["15"]);
});

test("placeholders are what the drafter was asked to write, not every 【】 heading", () => {
    assert.deepEqual(placeholdersIn("単価は【要確認：単価】です。【氏名】\n[TBD: delivery date] 【重要】"), [
        "【要確認：単価】",
        "【氏名】",
        "[TBD: delivery date]",
    ]);
});

// ── turning the model's answer into a draft ──────────────────────────────────────────────────────────────────

const SOURCES = [
    cite(1, "file_terms", "Payment terms: net 30 days from delivery."),
    cite(2, "att_price", "Quasar-9 pump 4250 JPY per unit. Seal kit 980 JPY."),
    cite(3, "att_sla", "The service level guarantees 99.7 percent uptime."),
];

test("citations are renumbered to the sources actually cited, in first-use order, and removed from the body", () => {
    const raw = JSON.stringify({
        body: "Dear Tanaka-san,\n\nThe unit price is 4,250 JPY [2]. Payment is net 30 days [1].\n\nBest regards,\n[Your name]",
        missing: [],
    });
    const d = finalizeDraft({ raw, sources: SOURCES, evidence: SOURCES.map((s) => s.quote).join("\n") })!;
    assert.deepEqual(
        d.citations.map((c) => [c.ref, c.document_id]),
        [
            [1, "att_price"],
            [2, "file_terms"],
        ],
    );
    assert.match(d.body_cited, /4,250 JPY \[1\]\. Payment is net 30 days \[2\]\./);
    assert.doesNotMatch(d.body, /\[\d/);
    assert.match(d.body, /The unit price is 4,250 JPY\. Payment is net 30 days\./);
    assert.deepEqual(
        d.verifications.map((v) => [v.ref, v.status]),
        [
            [1, "supported"],
            [2, "supported"],
        ],
    );
    assert.deepEqual(d.missing, ["[Your name]"]);
    assert.deepEqual(d.unverified_figures, []);
});

test("a marker naming no source is dropped and counted; a grouped marker is renumbered", () => {
    const raw = JSON.stringify({ body: "Uptime is 99.7% [3, 9]. Price list attached [7].", missing: [] });
    const d = finalizeDraft({ raw, sources: SOURCES, evidence: SOURCES.map((s) => s.quote).join("\n") })!;
    assert.equal(d.body_cited, "Uptime is 99.7% [1]. Price list attached.");
    assert.equal(d.invalid_refs, 2);
    assert.deepEqual(
        d.citations.map((c) => c.document_id),
        ["att_sla"],
    );
});

test("markers written back to back are one claim citing both sources", () => {
    // "4,250円です [1][2]。" — the verifier reads a lone second marker against the text AFTER it, which marked a
    // supporting source "partial" (2026-10-07, live). Grouped, both are judged on the claim before them.
    const raw = JSON.stringify({ body: "The unit price is 4,250 JPY [2][3]. Uptime is 99.7% [3] [2].", missing: [] });
    const sources = [SOURCES[0]!, SOURCES[1]!, cite(3, "att_price_2", "Quasar-9 pump 4250 list price 99.7")];
    const d = finalizeDraft({ raw, sources, evidence: sources.map((s) => s.quote).join("\n") })!;
    assert.equal(d.body_cited, "The unit price is 4,250 JPY [1, 2]. Uptime is 99.7% [2, 1].");
    assert.deepEqual(
        d.verifications.map((v) => [v.ref, v.status]),
        [
            [1, "supported"],
            [2, "supported"],
        ],
    );
    const notCitations = finalizeDraft({ raw: JSON.stringify({ body: "Box [1,000][2] kept.", missing: [] }), sources, evidence: "" })!;
    assert.match(notCitations.body_cited, /\[1,000\] ?\[1\]/, "a bracketed number is never merged into a citation");
});

test("a cited figure that is not in the cited excerpt is only partially supported", () => {
    const raw = JSON.stringify({ body: "The unit price is 3,900 JPY [2].", missing: [] });
    const d = finalizeDraft({ raw, sources: SOURCES, evidence: SOURCES.map((s) => s.quote).join("\n") })!;
    assert.deepEqual(
        d.verifications.map((v) => v.status),
        ["partial"],
    );
    assert.deepEqual(d.unverified_figures, ["3,900"]);
});

test("a bracketed number that is not a citation stays text", () => {
    const raw = JSON.stringify({ body: "Total [1,000] units as listed.", missing: [] });
    const d = finalizeDraft({ raw, sources: SOURCES, evidence: "1000 units" })!;
    assert.equal(d.body, "Total [1,000] units as listed.");
    assert.equal(d.citations.length, 0);
});

test("prose instead of JSON is still a draft; a subject line and code fences are removed", () => {
    const d = finalizeDraft({ raw: "Subject: Re: quote\n\nThank you for your request.", sources: SOURCES, evidence: "" })!;
    assert.equal(d.body, "Thank you for your request.");
    const fenced = finalizeDraft({
        raw: "```json\n" + JSON.stringify({ body: "件名：Re: 見積\n\nいつもお世話になっております。", missing: [] }) + "\n```",
        sources: SOURCES,
        evidence: "",
    })!;
    assert.equal(fenced.body, "いつもお世話になっております。");
});

test("the placeholders in the body are the gaps; a `missing` item already written as one is not repeated", () => {
    const raw = JSON.stringify({
        body: "単価は【要確認：ポンプ部品の単価】です。納期は【要確認：納期】となります。",
        missing: ["ポンプ部品の単価", "支払条件"],
    });
    const d = finalizeDraft({ raw, sources: SOURCES, evidence: "" })!;
    assert.deepEqual(d.missing, ["【要確認：ポンプ部品の単価】", "【要確認：納期】", "支払条件"]);
});

test("nothing usable is null", () => {
    assert.equal(finalizeDraft({ raw: "", sources: SOURCES, evidence: "" }), null);
    assert.equal(finalizeDraft({ raw: JSON.stringify({ body: "   " }), sources: SOURCES, evidence: "" }), null);
    assert.equal(finalizeDraft({ raw: "{ broken json", sources: SOURCES, evidence: "" }), null);
});

test("first-use order counts each ref once", () => {
    assert.deepEqual(__test.firstUseOrder("a [2] b [1, 2] c [3] d [2]"), [2, 1, 3]);
});

// ── switches ─────────────────────────────────────────────────────────────────────────────────────────────────

test("background drafting is Corporate/Education only and has an off switch", () => {
    assert.equal(autoDraftEnabled("corporate", {}), true);
    assert.equal(autoDraftEnabled("education", {}), true);
    assert.equal(autoDraftEnabled("factory", {}), false);
    assert.equal(autoDraftEnabled("corporate", { SHINRAI_AUTO_REPLY_DRAFTS: "0" }), false);
});
