/**
 * emailAttachmentIngest.ts — send documents that arrive as email attachments through
 * the SAME ingest pipeline as a Files upload (OCR, bbox chunks, GBrain index), so the
 * Assistant can retrieve and cite them. Best-effort and bounded on every axis; nothing
 * here may throw into, or meaningfully slow, mail sync.
 *
 * Limits (all deliberate):
 *  - at most MAX_PER_MESSAGE attachments per message (an RFQ often carries a dozen drawings);
 *  - inline/related parts are skipped, and images under MIN_IMAGE_BYTES (icons, tracking pixels) — and under
 *    MIN_SIGNATURE_IMAGE_BYTES when named like Outlook's signature pictures (image001.png…), which arrive as
 *    ordinary attachments once a reply is forwarded as plain text. A small screenshot is read;
 *  - a forwarded message attached as a file (.eml, message/rfc822) is read as a document of its own — its
 *    headers and body — and, on the IMAP lane, its own attachments too (Gmail already lists those as parts);
 *  - the type gate runs BEFORE any Gmail download (a download is 5 quota units);
 *  - the file id is derived from message+filename+size, so a re-synced thread, or
 *    Gmail's unstable attachmentIds, never re-ingests the same document;
 *  - Corporate only, with a kill switch (SHINRAI_EMAIL_INGEST=0) — Factory has its own
 *    drawing-intake flow for attachments and must not be flooded by this one.
 *
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 */
import { createHash } from "node:crypto";
import { openMirrorStore } from "../localFirst/index.ts";
import type { Product } from "../product.ts";
import * as gmail from "./gmail.ts";

export const EMAIL_ATTACHMENT_FOLDER = "/Email attachments";
const MAX_PER_MESSAGE = 20;
const MIN_BYTES = 1024;
const MIN_IMAGE_BYTES = 8 * 1024;
const MIN_SIGNATURE_IMAGE_BYTES = 30 * 1024;
const OUTLOOK_SIGNATURE_NAME = /^image\d{3}\.(png|jpe?g|gif|bmp)$/i;
const IMAGE_NAME = /\.(png|jpe?g|gif|bmp|webp|tiff?)$/i;

/** Product + kill-switch gate shared by body and attachment ingest. */
export function emailIngestEnabled(product: Product): boolean {
    return product === "corporate" && process.env.SHINRAI_EMAIL_INGEST !== "0";
}

/** Stable across re-syncs (Gmail attachmentIds are not). */
export function attachmentFileId(messageId: string, filename: string, size: number): string {
    const h = createHash("sha1").update(`${messageId}|${filename}|${size}`).digest("hex");
    return `att_${h.slice(0, 20)}`;
}

function worthIngesting(filename: string, mime: string, size: number): boolean {
    if (!filename.trim() || size < MIN_BYTES) return false;
    if (mime.toLowerCase().startsWith("image/") || IMAGE_NAME.test(filename)) {
        if (size < MIN_IMAGE_BYTES) return false;
        if (OUTLOOK_SIGNATURE_NAME.test(filename) && size < MIN_SIGNATURE_IMAGE_BYTES) return false;
    }
    return true;
}

function isForwardedMessage(filename: string, mime: string): boolean {
    return mime.toLowerCase() === "message/rfc822" || /\.eml$/i.test(filename);
}

type MailAttachment = {
    filename?: string;
    content?: Buffer;
    contentType?: string;
    size?: number;
    related?: boolean;
    contentDisposition?: string;
};

/**
 * A forwarded message as a document: named after its subject, holding who sent it to whom and when, and its body
 * (HTML reduced to text). Null when the bytes are not a readable message.
 */
async function readForwardedMessage(
    bytes: Buffer,
): Promise<{ filename: string; markdown: Buffer; attachments: MailAttachment[] } | null> {
    try {
        const [{ simpleParser }, { htmlToPlainText }] = await Promise.all([import("mailparser"), import("../htmlText.ts")]);
        const p = await simpleParser(bytes);
        const subject = (p.subject || "").trim() || "Forwarded message";
        const body = p.text || (typeof p.html === "string" ? htmlToPlainText(p.html) : "");
        if (!body.trim() && !p.subject) return null;
        const who = (v: unknown) => (v && typeof v === "object" && "text" in v ? String((v as { text: string }).text) : "");
        const attachments = (p.attachments ?? []) as MailAttachment[];
        const lines = [
            `# Forwarded message: ${subject}`,
            "",
            `- From: ${who(p.from)}`,
            `- To: ${who(p.to)}`,
            ...(p.cc ? [`- Cc: ${who(p.cc)}`] : []),
            ...(p.date ? [`- Date: ${p.date.toISOString()}`] : []),
            ...(attachments.length ? [`- Attachments: ${attachments.map((a) => a.filename || "(unnamed)").join(", ")}`] : []),
            "",
            body.trim(),
            "",
        ];
        // a display name, not a path (blobs are stored by file id): keep it readable and bounded
        const name = subject.replace(/[\\/:*?"<>|\u0000-\u001f]+/g, "_").slice(0, 120);
        return { filename: `${name}.md`, markdown: Buffer.from(lines.join("\n"), "utf8"), attachments };
    } catch {
        return null;
    }
}

// routes/ingest.ts owns the queue and the pipeline; imported lazily so lib/ never forms a
// load-time cycle with the route layer.
async function ingestRoute() {
    return import("../../routes/ingest.ts");
}

/** IMAP: the parser already holds every attachment's bytes — no extra network cost. */
export async function ingestImapAttachments(
    tenant: string,
    product: Product,
    messageId: string,
    attachments: MailAttachment[],
): Promise<void> {
    try {
        if (!emailIngestEnabled(product)) return;
        // Most mail has no attachment: do not pull in the whole ingest route module for it.
        if (attachments.length === 0) return;
        const { ingestDocumentBytes, isSupportedDocumentName } = await ingestRoute();
        let taken = 0;
        const consider = async (list: MailAttachment[], nested: boolean): Promise<void> => {
            for (const a of list) {
                if (taken >= MAX_PER_MESSAGE) return;
                if (a.related === true || a.contentDisposition === "inline") continue;
                const bytes = a.content;
                if (!Buffer.isBuffer(bytes)) continue;
                const mime = a.contentType ?? "";
                if (isForwardedMessage(a.filename ?? "", mime)) {
                    const original = a.filename?.trim() || gmail.FORWARDED_MESSAGE_FILENAME;
                    const fwd = await readForwardedMessage(bytes);
                    if (!fwd) continue;
                    taken += 1;
                    ingestDocumentBytes({
                        tenant,
                        product,
                        fileId: attachmentFileId(messageId, original, bytes.length),
                        filename: fwd.filename,
                        bytes: fwd.markdown,
                        folder: EMAIL_ATTACHMENT_FOLDER,
                    });
                    // its own attachments, one level down: a forwarded message inside it is read, not opened
                    if (!nested) await consider(fwd.attachments, true);
                    continue;
                }
                const filename = a.filename ?? "";
                if (!worthIngesting(filename, mime, bytes.length)) continue;
                if (!isSupportedDocumentName(filename)) continue;
                taken += 1;
                ingestDocumentBytes({
                    tenant,
                    product,
                    fileId: attachmentFileId(messageId, filename, bytes.length),
                    filename,
                    bytes,
                    folder: EMAIL_ATTACHMENT_FOLDER,
                });
            }
        };
        await consider(attachments, false);
    } catch (err) {
        // eslint-disable-next-line no-console
        console.warn(`[ingest-email] imap attachments failed for ${messageId}:`, err);
    }
}

/** Gmail: bytes cost an API call each, so skip anything already ingested BEFORE downloading. */
export async function ingestGmailAttachments(
    tenant: string,
    product: Product,
    accessToken: string,
    detail: gmail.InboxThreadDetail,
): Promise<void> {
    try {
        if (!emailIngestEnabled(product)) return;
        // Most threads carry no attachment: skip the route import and the store open for them.
        if (!detail.messages.some((m) => (m.attachments?.length ?? 0) > 0)) return;
        const { ingestDocumentBytes, isSupportedDocumentName } = await ingestRoute();
        const h = openMirrorStore(tenant, product);
        for (const m of detail.messages) {
            let taken = 0;
            for (const a of m.attachments ?? []) {
                if (taken >= MAX_PER_MESSAGE) break;
                const forwarded = isForwardedMessage(a.filename, a.mime_type);
                if (!forwarded) {
                    if (!worthIngesting(a.filename, a.mime_type, a.size)) continue;
                    if (!isSupportedDocumentName(a.filename)) continue;
                }
                const fileId = attachmentFileId(m.message_id, a.filename, a.size);
                if (h.getFile(fileId)) continue;
                taken += 1;
                const bytes = await gmail.getAttachmentBytes(accessToken, m.message_id, a.attachment_id);
                if (!bytes) continue;
                if (forwarded) {
                    // Its own attachments are not opened here: Gmail lists them as parts of this message already.
                    const fwd = await readForwardedMessage(bytes);
                    if (!fwd) continue;
                    ingestDocumentBytes({ tenant, product, fileId, filename: fwd.filename, bytes: fwd.markdown, folder: EMAIL_ATTACHMENT_FOLDER });
                    continue;
                }
                ingestDocumentBytes({
                    tenant,
                    product,
                    fileId,
                    filename: a.filename,
                    bytes,
                    folder: EMAIL_ATTACHMENT_FOLDER,
                });
            }
        }
    } catch (err) {
        // eslint-disable-next-line no-console
        console.warn(`[ingest-email] gmail attachments failed for thread ${detail.thread_id}:`, err);
    }
}
