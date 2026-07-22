/**
 * Email drawing detection hook — deck Use case ① Step 1–2 (M2.3 starter).
 * Tags synced inbox threads that carry sketch/drawing attachments.
 *
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 */
import type { InboxThreadDetail } from "./google/gmail.ts";
import { filterDrawingAttachments, partnerFolderFromEmail } from "./drawingAttachments.ts";

export const DRAWING_THREAD_LABEL = "drawing";

export type DrawingThreadHint = {
    thread_id: string;
    subject: string;
    partner_folder: string;
    attachments: Array<{ filename: string; mime: string }>;
    email_context: string;
};

/** Scan a Gmail thread for drawing-like attachments. */
export function scanThreadForDrawings(detail: InboxThreadDetail): DrawingThreadHint | null {
    const files: Array<{ filename: string; mime: string }> = [];
    let fromHeader = "";
    let bodyContext = "";

    for (const msg of detail.messages) {
        if (!fromHeader && msg.from) fromHeader = msg.from;
        if (msg.body_text?.trim()) bodyContext = msg.body_text.trim().slice(0, 800);
        for (const att of msg.attachments ?? []) {
            files.push({ filename: att.filename, mime: att.mime_type });
        }
    }

    const drawings = filterDrawingAttachments(files, fromHeader);
    if (drawings.length === 0) return null;

    return {
        thread_id: detail.thread_id,
        subject: detail.subject || detail.messages[0]?.subject || "(no subject)",
        partner_folder: partnerFolderFromEmail(fromHeader),
        attachments: drawings.map((d) => ({ filename: d.filename, mime: d.mime })),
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
