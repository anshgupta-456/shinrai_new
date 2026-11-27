/**
 * Email drawing detection hook — deck Use case ① Step 1–2 (M2.3 starter).
 * Tags synced inbox threads that carry sketch/drawing attachments; the RFQ Cockpit lists them as case candidates.
 *
 * A thread is a candidate only when a PERSON sent the mailbox a drawing: a message that is not the owner's own (sent, a
 * draft), not a mailing (Gmail's Promotions / Social / Forums tabs, List-Unsubscribe, Precedence: bulk), not a system
 * notice or bounce (Auto-Submitted, no-reply, mailer-daemon), carrying a real picture or PDF (not an icon, banner, logo or
 * signature picture), and written about a drawing or a quote (図面, 見積, 加工, drawing, sketch, RFQ, quotation …).
 * Found live 2026-11-27: Factory's Gmail is the owner's own mailbox, and "any PNG, JPEG or PDF" listed 152 of its threads in
 * the RFQ Cockpit — newsletters with a logo, bounces of the owner's applications with the résumé attached, phone bills,
 * broker statements, textbooks the owner mailed to themself. Not one was a drawing.
 *
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 */
import type { InboxAttachment, InboxMessage, InboxThreadDetail } from "./google/gmail.ts";
import type { InboxMessageRow, ShinraiHandle } from "../types/shinraiDb.d.ts";
import { filterDrawingAttachments, partnerFolderFromEmail } from "./drawingAttachments.ts";
import { isMailDecoration } from "./google/emailAttachmentIngest.ts";
import { isAutoSubmitted, isListMail, parseSignals } from "./google/mailSignals.ts";
import { sameAddress } from "./google/triage.ts";
import { isStrongMachineSender } from "./google/smartInbox.ts";

export const DRAWING_THREAD_LABEL = "drawing";

export type DrawingThreadHint = {
    thread_id: string;
    subject: string;
    partner_folder: string;
    attachments: Array<{ filename: string; mime: string }>;
    email_context: string;
};

/** Gmail's own tabs for mail nobody wrote to the reader in person. (Updates is left out: a supplier's system can land there.) */
const MAILING_CATEGORIES = new Set(["CATEGORY_PROMOTIONS", "CATEGORY_SOCIAL", "CATEGORY_FORUMS"]);

/**
 * Words a drawing or a request for a quote is sent with, in the subject, the message or a file name. Whole words in English
 * ("quote", not "quoted"), bounded by anything but a letter or digit so a file name's `_` or `-` separates them
 * (`KS-452_drawing.pdf`); no bare 図 (地図, 意図) and no bare 注文 (every shop's "ご注文").
 */
export const DRAWING_EVIDENCE =
    /図面|図番|製図|スケッチ|見積|加工|板金|曲げ|寸法|公差|材質|部品|品番|発注|注文書|(?<![a-z0-9])(drawings?|dwg|dxf|sketch(es)?|blueprints?|cad|rfqs?|quotes?|quotations?|estimates?|machining|fabrication|sheet[- _]?metal|tolerances?)(?![a-z0-9])/i;

type MessageLike = Pick<InboxMessage, "from" | "label_ids" | "signals" | "body_text" | "attachments"> & { subject?: string };

/**
 * A message a person sent this mailbox: not the owner's own, not a mailing, a system notice or a bounce. `owner` is the
 * mailbox's own address: a message the owner sent from another client can be stored with no SENT label.
 */
export function sentByAPerson(m: Pick<MessageLike, "from" | "label_ids" | "signals">, owner = ""): boolean {
    const labels = m.label_ids ?? [];
    if (labels.includes("SENT") || labels.includes("DRAFT")) return false;
    if (owner && sameAddress(m.from ?? "", owner)) return false;
    if (labels.some((l) => MAILING_CATEGORIES.has(l))) return false;
    const signals = m.signals ?? null;
    if (isListMail(signals) || isAutoSubmitted(signals)) return false;
    return !isStrongMachineSender(m.from ?? "");
}

/** Scan a Gmail thread for drawings a person sent in (see the header for what counts). */
export function scanThreadForDrawings(
    detail: Pick<InboxThreadDetail, "thread_id" | "subject"> & { messages: MessageLike[] },
    owner = "",
): DrawingThreadHint | null {
    const found: Array<{ filename: string; mime: string }> = [];
    let fromHeader = "";
    let bodyContext = "";

    for (const msg of detail.messages) {
        if (!sentByAPerson(msg, owner)) continue;
        const files = (msg.attachments ?? [])
            .filter((a) => !isMailDecoration(a.filename, a.mime_type, a.size ?? 0))
            .map((a) => ({ filename: a.filename, mime: a.mime_type }));
        const drawings = filterDrawingAttachments(files, msg.from);
        if (drawings.length === 0) continue;
        const said = [detail.subject, msg.subject ?? "", (msg.body_text ?? "").slice(0, 4000), ...drawings.map((d) => d.filename)].join("\n");
        if (!DRAWING_EVIDENCE.test(said)) continue;
        if (!fromHeader) fromHeader = msg.from;
        if (msg.body_text?.trim()) bodyContext = msg.body_text.trim().slice(0, 800);
        for (const d of drawings) found.push({ filename: d.filename, mime: d.mime });
    }
    if (found.length === 0) return null;

    return {
        thread_id: detail.thread_id,
        subject: detail.subject || detail.messages[0]?.subject || "(no subject)",
        partner_folder: partnerFolderFromEmail(fromHeader),
        attachments: found,
        email_context: bodyContext,
    };
}

/** Merge the synthetic `drawing` label into Gmail label ids when sketches are present. */
export function mergeDrawingLabel(labelIds: string[], detected: boolean): string[] {
    const set = new Set(labelIds);
    if (detected) set.add(DRAWING_THREAD_LABEL);
    else set.delete(DRAWING_THREAD_LABEL);
    return [...set];
}

function parseList<T>(raw: string | null | undefined): T[] {
    try {
        const v = JSON.parse(raw || "[]") as unknown;
        return Array.isArray(v) ? (v as T[]) : [];
    } catch {
        return [];
    }
}

/** A stored message, read back into what the scan reads. */
function storedMessage(row: InboxMessageRow): MessageLike {
    return {
        from: row.from_addr ?? "",
        label_ids: parseList<string>(row.labels),
        signals: parseSignals(row.headers) ?? undefined,
        body_text: row.body_text ?? "",
        attachments: parseList<InboxAttachment>(row.attachments),
    };
}

/**
 * Look again at every stored thread labelled `drawing`, with the rule above, and take the label off those it no longer
 * holds for. A label is written only when a thread is synced, so without this every thread labelled under an older rule
 * stays in the RFQ Cockpit until new mail arrives in it. Returns how many lost the label. Never adds one.
 */
export function recheckDrawingLabels(
    h: Pick<ShinraiHandle, "listInboxThreadsByLabel" | "listThreadMessagesLite" | "upsertInboxThread">,
    owner = "",
): number {
    let dropped = 0;
    for (const t of h.listInboxThreadsByLabel(DRAWING_THREAD_LABEL, 100_000)) {
        const messages = h.listThreadMessagesLite(t.thread_id).map(storedMessage);
        if (scanThreadForDrawings({ thread_id: t.thread_id, subject: t.subject, messages }, owner) !== null) continue;
        h.upsertInboxThread({ ...t, labels: JSON.stringify(mergeDrawingLabel(parseList<string>(t.labels), false)) });
        dropped += 1;
    }
    return dropped;
}
