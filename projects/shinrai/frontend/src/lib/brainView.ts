/**
 * brainView.ts — what the Brain page shows for a search hit: its tab, its label, and a readable excerpt.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Pure functions (tests/unit/brain_view.test.mts). Core labels every hit with `source_kind`; a hit from an older Core
 * without it is told apart by the ids Core gives mail (`email-thread-…`) and mail attachments (`att_…`).
 */
import type { BrainSearchResult } from "./coreClient";

export type BrainTab = "all" | "documents" | "mail" | "meetings" | "memory";
export type BrainSourceKind = NonNullable<BrainSearchResult["source_kind"]>;

export function sourceKindOf(r: Pick<BrainSearchResult, "document_id" | "source_kind">): BrainSourceKind {
    if (r.source_kind) return r.source_kind;
    if (r.document_id.startsWith("email-thread-")) return "email";
    if (r.document_id.startsWith("att_")) return "email_attachment";
    return "document";
}

/** The tab a hit belongs to (every hit is also in "all"). An attachment came by mail, so it is under Mail. */
export function tabOf(kind: BrainSourceKind): Exclude<BrainTab, "all" | "memory"> {
    if (kind === "email" || kind === "email_attachment") return "mail";
    if (kind === "meeting_transcript") return "meetings";
    return "documents";
}

export function sourceLabel(kind: BrainSourceKind, evidenceType: BrainSearchResult["evidence_type"], locale: string): string {
    const ja = locale === "ja";
    if (kind === "email") return ja ? "メール" : "Email";
    if (kind === "email_attachment") return ja ? "メール添付" : "Email attachment";
    if (kind === "meeting_transcript") return ja ? "会議の文字起こし" : "Meeting transcript";
    if (evidenceType === "table") return ja ? "表" : "Table";
    return ja ? "文書" : "Document";
}

/** The hit's location: a page for a document, nothing for mail or a transcript (they have no pages). */
export function locationLabel(r: Pick<BrainSearchResult, "page_start" | "page_end">, kind: BrainSourceKind): string {
    if (kind !== "document" && kind !== "email_attachment") return "";
    if (!r.page_start) return "";
    return r.page_end && r.page_end !== r.page_start ? `p.${r.page_start}–${r.page_end}` : `p.${r.page_start}`;
}

/**
 * The excerpt as a person reads it. The stored chunk starts with lines written for the model — the
 * `[Email thread_id: … | Subject: …]` stamp and each message's `From: … Date: …` header — and mail indexed before HTML
 * was converted can still hold markup. Those are dropped here; what remains is the text itself, on one line.
 */
export function readableExcerpt(content: string): string {
    return content
        .replace(/^\s*\[Email thread_id:[^\]\n]*\]\s*/u, "")
        .replace(/^From: [^\n]{0,300}?  Date: \S+[ \t]*$/gmu, " ")
        .replace(/<!--[\s\S]*?-->/g, " ")
        .replace(/<!doctype\b[^>]*>/gi, " ")
        .replace(/<(script|style|head)\b[^>]*>[\s\S]*?<\/\1\s*>/gi, " ")
        .replace(/<\/?[a-z][^>]*>/gi, " ")
        .replace(/&nbsp;/gi, " ")
        .replace(/&(?:zwnj|zwj|shy);/gi, "")
        .replace(/[\u034F\u200B-\u200D\u2060\uFEFF\u00AD]+/gu, "")
        .replace(/\s+/g, " ")
        .trim();
}
