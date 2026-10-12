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
import { replyDraftSig } from "../../src/lib/prompts.ts";
import {
    __test,
    autoDraftEnabled,
    bodyIsInLanguage,
    DraftRefused,
    finalizeDraft,
    localizePlaceholders,
    placeholdersIn,
    replyLanguage,
    replyTarget,
    retrievalQuery,
    selectSources,
    stripQuoted,
    unsupportedCommitments,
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

test("an English reply gets English placeholders; a Japanese one keeps its own", () => {
    const jp = "Best regards,\n\n【氏名】\n【会社名】\n【要確認：納期】";
    assert.equal(localizePlaceholders(jp, "en"), "Best regards,\n\n[Your name]\n[Company]\n[TBD: 納期]");
    assert.equal(localizePlaceholders(jp, "ja"), jp);
    const d = finalizeDraft({
        raw: JSON.stringify({ body: "Dear Mr. Carter,\n\nThanks.\n\n【氏名】", missing: [] }),
        sources: SOURCES,
        evidence: "",
        language: "en",
    })!;
    assert.equal(d.body.includes("【"), false);
    assert.deepEqual(d.missing, ["[Your name]"]);
});

test("[Your company] counts as a placeholder the human must fill", () => {
    assert.deepEqual(placeholdersIn("Regards,"+String.fromCharCode(10)+"[Your name]"+String.fromCharCode(10)+"[Your company]"), ["[Your name]", "[Your company]"]);
});

// ── 2026-10-10: live defects ───────────────────────────────────────────────────────────────────────────────────

test("list numbering and the month in 11月28日 are not unverified figures; a wrong day still is", () => {
    const evidence = "Delivery due by 28 November 2026. 300 units at 4,250 yen.";
    assert.deepEqual(unverifiedFigures("1. The delivery is due 28 November.\n2) The order is 300 units.", evidence), []);
    assert.deepEqual(unverifiedFigures("納期は11月28日、数量300個です。", evidence), []);
    assert.deepEqual(unverifiedFigures("納期は11 月 28 日です。", evidence), []);
    assert.deepEqual(unverifiedFigures("納期は11月29日です。", evidence), ["29"], "the day is still checked");
    assert.deepEqual(unverifiedFigures("There are 12 units.", evidence), ["12"], "a bare number is still checked");
    assert.deepEqual(unverifiedFigures("Item 3. costs 5,000 yen.", evidence), ["3", "5,000"], "only a LINE-opening numeral is list numbering");
});

test("a draft is checked against the language it must be in", () => {
    assert.equal(bodyIsInLanguage("Dear Mr. Carter,\n\nThank you for your message.\n\n[Your name]", "en"), true);
    assert.equal(bodyIsInLanguage("いつもお世話になっております。\n\nご連絡ありがとうございます。\n\n【氏名】", "en"), false);
    assert.equal(bodyIsInLanguage("いつもお世話になっております。\n\nご連絡ありがとうございます。", "ja"), true);
    assert.equal(bodyIsInLanguage("Dear Mr. Carter, thank you.", "ja"), false);
    // Japanese with product codes and an English name is still Japanese; English with one Japanese company name is still English.
    assert.equal(bodyIsInLanguage("Quasar-9 PO-4471 の件、ご連絡ありがとうございます。納期は後ほど確認いたします。", "ja"), true);
    assert.equal(bodyIsInLanguage("Dear team, thank you for the order from 北斗バルブ. We will confirm the schedule shortly.", "en"), true);
});

test("each language gets its own prompt: no Japanese in the English one, no cross-language examples", () => {
    const en = replyDraftSig("en").instruction;
    const ja = replyDraftSig("ja").instruction;
    assert.doesNotMatch(en, /[぀-ヿ㐀-鿿]/, "the English prompt must hold no Japanese to imitate");
    assert.match(ja, /いつもお世話になっております/);
    assert.match(ja, /【要確認：/);
    assert.doesNotMatch(ja, /\[TBD/);
    assert.match(en, /\[TBD: /);
    for (const p of [en, ja]) {
        assert.match(p, /\{ui_locale\}/);
        assert.match(p, /Never commit the company/);
        assert.match(p, /EXAMPLE/);
    }
});

test("an automated sender is refused, with a code the route turns into 422", () => {
    const e = new DraftRefused("automated_sender");
    assert.equal(e.code, "automated_sender");
    assert.ok(e instanceof Error);
});

// ── promises no source states ──────────────────────────────────────────────────────────────────────────────────

test("a firm promise to send, ship or deliver that no source states is flagged (English)", () => {
    const body =
        "Dear Mr. Carter,\n\nThank you for your message. We will send the updated invoice once the schedule is confirmed. " +
        "The delivery will be made in a single batch. We can ship before 30 October.\n\nBest regards,\n[Your name]";
    assert.deepEqual(unsupportedCommitments(body), [
        "We will send the updated invoice once the schedule is confirmed.",
        "The delivery will be made in a single batch.",
        "We can ship before 30 October.",
    ]);
});

test("a follow-up promise, a sourced statement and a placeholder are not flagged", () => {
    assert.deepEqual(unsupportedCommitments("I will confirm these details as soon as they are finalized."), []);
    assert.deepEqual(unsupportedCommitments("We will get back to you shortly, and let you know the plan."), []);
    assert.deepEqual(unsupportedCommitments("We will provide an update shortly. We'll look into it and revert."), []);
    assert.deepEqual(unsupportedCommitments("Delivery will be completed by 20 November 2026 [1]."), [], "a source states it");
    assert.deepEqual(unsupportedCommitments("The shipment will be sent on [TBD: ship date]."), [], "a visible gap, not a promise");
    assert.deepEqual(unsupportedCommitments("Thank you for your order. Our records show a ship date of 12 March [1]."), []);
});

test("a firm promise in Japanese is flagged; keigo courtesy and 'we will check' are not", () => {
    const body =
        "いつもお世話になっております。\n\n別途、請求書をお送りいたします。11月28日に一括で出荷いたします。\n\n" +
        "社内にて確認の上、改めてご連絡いたします。\n何卒よろしくお願い申し上げます。\n【氏名】";
    assert.deepEqual(unsupportedCommitments(body), ["別途、請求書をお送りいたします。", "11月28日に一括で出荷いたします。"]);
    assert.deepEqual(unsupportedCommitments("納期は11月28日です[1]。当日中に発送いたします[1]。"), [], "sourced");
    assert.deepEqual(unsupportedCommitments("出荷日は【要確認：出荷日】に発送いたします。"), [], "a placeholder marks the gap");
});

test("a long answer reports at most five promises, each a bounded sentence", () => {
    const body = Array.from({ length: 9 }, (_, i) => `We will ship order ${i} tomorrow.`).join(" ");
    const out = unsupportedCommitments(body);
    assert.equal(out.length, 5);
    assert.ok(unsupportedCommitments("We will ship " + "x".repeat(400) + ".")[0]!.length <= 160);
});

// A corpus, not an anecdote: the first detector knew nine verbs and was tested on the three sentences it was written
// from. These are the commitments a reply to a customer actually makes (price, terms, deadlines, acceptance, remedies)
// and the harmless sentences every reply also contains. Every sentence is run on its own, so one miss names itself.
const PROMISES_EN = [
    "We will waive the late fee.",
    "We'll extend the payment deadline by two weeks.",
    "We will offer you a 10% discount.",
    "I will make sure the order arrives by Friday.",
    "We guarantee delivery within three business days.",
    "We will replace the damaged units at no charge.",
    "You will receive the goods by the end of next week.",
    "We can provide a volume discount.",
    "We will reduce the unit price to 4,000 JPY.",
    "The order will arrive on Monday.",
    "We will hold the stock until the 30th.",
    "We'll cover the shipping costs.",
    "We will complete the work by the end of the month.",
    "We are able to deliver all 500 units next week.",
    "We will expedite the shipment.",
    "We commit to a delivery date of 12 March.",
    "We will reserve 200 units for you.",
    "Payment terms will be extended to 60 days.",
    "We confirm your order of 500 units.",
    "We agree to the revised price.",
    "We accept your proposal.",
    "We will review your request and ship it tomorrow.",
    "Please be assured that we will refund the full amount.",
    "We would be happy to waive the fee.",
];
const PROMISES_JA = [
    "値引きさせていただきます。",
    "納期を延長いたします。",
    "無償で交換いたします。",
    "11月30日までに対応いたします。",
    "ご注文を承ります。",
    "納期はお約束いたします。",
    "全数を翌週中にお届けできます。",
    "返金対応を行います。",
    "価格は4,000円に変更いたします。",
    "ご要望の仕様で製作いたします。",
    "送料は弊社で負担いたします。",
    "在庫を確保いたします。",
    "品質を保証いたします。",
    "来週中に納品いたします。",
];
const HARMLESS_EN = [
    "Thank you for your email.",
    "We will get back to you by Friday.",
    "We will review your request and let you know.",
    "I will check with our logistics team.",
    "We will be in touch shortly.",
    "We look forward to working with you.",
    "Please find the details below.",
    "We will be happy to answer any questions.",
    "Please let us know if you have any questions.",
    "We will discuss this internally and revert.",
    "We appreciate your patience.",
    "Could you confirm the delivery address?",
    "We confirm receipt of your email.",
    "I will confirm the details as soon as they are finalized.",
    "We will keep you posted.",
    "I'll follow up with the warehouse and update you.",
    "Our team will look into this and respond.",
    "We apologize for the inconvenience.",
    "We will provide an update shortly.",
    "I will be happy to discuss this further.",
];
const HARMLESS_JA = [
    "お問い合わせありがとうございます。",
    "ご確認のほどよろしくお願いいたします。",
    "確認の上、ご連絡いたします。",
    "社内で検討いたします。",
    "担当者に確認いたします。",
    "対応につきましては改めてご連絡いたします。",
    "詳細が決まり次第、お知らせいたします。",
    "ご不明な点がございましたらお知らせください。",
    "何卒よろしくお願い申し上げます。",
    "状況を確認し、改めてご報告いたします。",
];

// A second batch, written after the first detector was tuned and run BEFORE any fix to it: 27 of 30 commitments caught,
// 28 of 30 harmless sentences clean. The five that failed are in here now.
PROMISES_EN.push(
    "Our warehouse will ship the remaining units on Friday.",
    "We will send you a revised quotation with the new price.",
    "I'll arrange for a replacement to be sent right away.",
    "We can offer net-60 payment terms for this order.",
    "We will credit your account for the difference.",
    "I will personally make sure this is resolved by Monday.",
    "We will issue a corrected invoice.",
    "We'd be glad to accommodate the earlier delivery.",
    "We will deliver the full order in two batches.",
    "Rest assured, we will reimburse the shipping fee.",
    "We will have the samples ready by next Tuesday.",
    "The refund will be processed within 5 business days.",
    "We will honor the original price.",
    "We are pleased to offer a 5% discount on your next order.",
    "We will fulfil the order in full.",
    "Your replacement will arrive on Thursday.",
    "We accept your terms.",
    "We approve the change request.",
    "We shall dispatch the goods immediately.",
    "We will provide the signed contract by Friday.",
    "We will arrange a meeting and ship the goods tomorrow.",
);
PROMISES_JA.push(
    "追加分は来週中に発送いたします。",
    "ご指定の納期で対応させていただきます。",
    "代替品を無料でお送りいたします。",
    "請求書を修正のうえ再発行いたします。",
    "本件は弊社で費用を負担いたします。",
    "納期は厳守いたします。",
    "全額返金いたします。",
    "来週月曜日までに納品いたします。",
    "ご希望の数量を確保いたします。",
    "価格を10%値引きいたします。",
);
HARMLESS_EN.push(
    "I hope this email finds you well.",
    "We will look into the matter and get back to you with an update.",
    "Could you please send us the purchase order number?",
    "Please send the invoice to the address below.",
    "If you can ship by Monday, please let us know.",
    "We cannot ship before the 30th.",
    "We are unable to offer a discount at this time.",
    "We will not be able to deliver by Friday.",
    "I will be in the office on Tuesday.",
    "We will try to ship by Friday.",
    "We will check whether we can ship earlier.",
    "I'll discuss the request with my manager.",
    "Our team will review the contract and revert.",
    "We will share the meeting notes after the call.",
    "We will send you a calendar invitation.",
    "Thanks for confirming the delivery address.",
    "I confirm that I received the attachment.",
    "We will schedule a call to go over the details.",
    "We will arrange a meeting next week.",
    "We value your business and look forward to hearing from you.",
);
HARMLESS_JA.push(
    "ご注文ありがとうございます。",
    "資料をお送りいただけますでしょうか。",
    "ご用意いただけますようお願いいたします。",
    "担当者より改めてご連絡いたします。",
    "内容を確認のうえ、折り返しご連絡いたします。",
    "何かご不明な点がございましたら、お気軽にお問い合わせください。",
    "お手数ですが、送付先をご確認ください。",
    "社内で調整のうえ、回答いたします。",
    "ご迷惑をおかけし申し訳ございません。",
    "ご提案の件、検討いたします。",
);

// Each pair pins one rule: what a rule lets through must have a sentence that would be wrong without it.
PROMISES_EN.push(
    "We will prepare the quotation by Friday.",
    "We will send the contract and arrange a call.",
    "We will send you the agenda, and then ship the sample.",
);
PROMISES_JA.push("月末までに作成いたします。");
HARMLESS_EN.push(
    "An update will be provided shortly.",
    "You will receive an update by Friday.",
    "We will be ready to discuss the schedule.",
    "We will prepare a response.",
);
HARMLESS_JA.push("ご用意できますか。", "資料を作成いたします。");

test("the promises a customer reply really makes are flagged (English)", () => {
    const missed = PROMISES_EN.filter((s) => unsupportedCommitments(s).length !== 1);
    assert.deepEqual(missed, []);
});

test("the promises a customer reply really makes are flagged (Japanese)", () => {
    const missed = PROMISES_JA.filter((s) => unsupportedCommitments(s).length !== 1);
    assert.deepEqual(missed, []);
});

test("the sentences every reply contains are not flagged", () => {
    const wrong = [...HARMLESS_EN, ...HARMLESS_JA].filter((s) => unsupportedCommitments(s).length !== 0);
    assert.deepEqual(wrong, []);
});

test("a promise that a source states or a placeholder marks is still not flagged, whatever its wording", () => {
    for (const s of [...PROMISES_EN, ...PROMISES_JA]) {
        assert.deepEqual(unsupportedCommitments(s.replace(/([.。])$/, " [1]$1")), [], `sourced: ${s}`);
        assert.deepEqual(unsupportedCommitments(s.replace(/([.。])$/, " [TBD: detail]$1")), [], `placeholder: ${s}`);
    }
});

test("finalizeDraft reports the promises and keeps citations out of them", () => {
    const raw = JSON.stringify({
        body: "Dear Mr. Carter,\n\nDelivery is due by 20 November 2026 [1]. We will send the updated invoice shortly.\n\n[Your name]",
        missing: [],
    });
    const d = finalizeDraft({ raw, sources: SOURCES, evidence: "20 November 2026", language: "en" })!;
    assert.deepEqual(d.unsupported_commitments, ["We will send the updated invoice shortly."]);
});
