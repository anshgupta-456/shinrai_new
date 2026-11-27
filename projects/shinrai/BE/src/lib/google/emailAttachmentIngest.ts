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
 *  - Corporate and Factory (each into its own Brain), with a kill switch (SHINRAI_EMAIL_INGEST=0). Factory's pictures
 *    are left to its own drawing intake, which must not be flooded by this lane (attachmentForBrain).
 *
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 */
import { createHash } from "node:crypto";
import { openMirrorStore } from "../localFirst/index.ts";
import type { Product } from "../product.ts";
import * as gmail from "./gmail.ts";
import { createLimiter } from "./syncLimits.ts";
import { bareAddress } from "./triage.ts";
import type { DocumentOrigin } from "../../routes/ingest.ts";

export const EMAIL_ATTACHMENT_FOLDER = "/Email attachments";
/** Every attachment's file id starts with this (attachmentFileId), and nothing else's does: the Brain labels it by it. */
export const EMAIL_ATTACHMENT_ID_PREFIX = "att_";
const MAX_PER_MESSAGE = 20;
const MIN_BYTES = 1024;
const MIN_IMAGE_BYTES = 8 * 1024;
const MIN_SIGNATURE_IMAGE_BYTES = 30 * 1024;
const OUTLOOK_SIGNATURE_NAME = /^image\d{3}\.(png|jpe?g|gif|bmp)$/i;
const IMAGE_NAME = /\.(png|jpe?g|gif|bmp|webp|tiff?)$/i;

/**
 * Product + kill-switch gate shared by body and attachment ingest: Corporate's and Factory's mail, each into its own Brain.
 * Education has no mailbox. Factory was left out until 2026-11-27, when its Assistant moved to the harness and the user asked
 * for its mail in its Brain; its pictures stay out (attachmentForBrain).
 */
export function emailIngestEnabled(product: Product): boolean {
    return (product === "corporate" || product === "factory") && process.env.SHINRAI_EMAIL_INGEST !== "0";
}

/**
 * Whether an attachment that passed the size and type gates is read into the Brain. Factory: a picture attached to mail is a
 * sketch or a photo of a part, and the drawing intake (drawingEmailHook.ts, which labels the thread for Cases) is where it
 * goes — reading every one through OCR into the Brain is the flood this lane was once kept out of Factory for. Its documents
 * (PDF, Office, text, a forwarded message) are read like Corporate's. Decided before any download.
 */
export function attachmentForBrain(product: Product, filename: string, mime: string): boolean {
    if (product !== "factory") return true;
    return !(IMAGE_NAME.test(filename) || mime.split(";")[0]!.trim().toLowerCase().startsWith("image/"));
}

/** Stable across re-syncs (Gmail attachmentIds are not). */
export function attachmentFileId(messageId: string, filename: string, size: number): string {
    const h = createHash("sha1").update(`${messageId}|${filename}|${size}`).digest("hex");
    return `${EMAIL_ATTACHMENT_ID_PREFIX}${h.slice(0, 20)}`;
}

/**
 * The provenance an attachment is ingested with: it is what its sender wrote, never a company record (brainClient.ts),
 * and the message it came with, so a verdict of spam reached while it is being read still keeps it out of the Brain.
 */
function attachmentOrigin(sender: string | undefined, messageId: string, threadId?: string): DocumentOrigin {
    const from = bareAddress(sender ?? "");
    return { kind: "email_attachment", ...(from ? { from } : {}), message: messageId, ...(threadId ? { thread: threadId } : {}) };
}

type SpamCache = { getEmailAiCache(messageId: string): { is_spam: number } | null };

function judgedSpam(h: SpamCache, messageId: string): boolean {
    try {
        return h.getEmailAiCache(messageId)?.is_spam === 1;
    } catch {
        return false;
    }
}

/**
 * Mail decoration, by name: banners, logos, headers, social icons, spacers, "Top.png". Newsletters and corporate mail carry
 * a dozen of these each, and they have no text worth indexing (they showed up in Files as "Page 1 could not be read").
 */
const DECORATIVE_IMAGE_NAME =
    /(banner|logo|header|footer|spacer|icon|signature|emoji|facebook|twitter|linkedin|instagram|youtube|whatsapp|badge|button|divider|background|pixel|social|app-?store|play-?store|(^|[-_ ])(top|bottom|bg|do|go)\.(png|jpe?g|gif)$|[a-z]top\.(png|jpe?g|gif)$)/i;
/** "image.png", "img3.jpg", "photo.jpeg": the placeholder names mail clients give pasted pictures. */
const GENERIC_IMAGE_NAME = /^(image|img|photo|picture|pic)\d*\.(png|jpe?g|gif|webp)$/i;
/** Below this a decoratively named image is decoration; above it, a picture someone really sent. */
const MAX_DECORATIVE_IMAGE_BYTES = 120 * 1024;

/**
 * A picture that is mail decoration, not something a person sent: an icon or tracking pixel, an Outlook signature picture,
 * a small banner, logo or pasted placeholder. Shared with the Factory drawing intake (drawingEmailHook.ts).
 */
export function isMailDecoration(filename: string, mime: string, size: number): boolean {
    if (!(mime.toLowerCase().startsWith("image/") || IMAGE_NAME.test(filename))) return false;
    if (size < MIN_IMAGE_BYTES) return true;
    if (OUTLOOK_SIGNATURE_NAME.test(filename) && size < MIN_SIGNATURE_IMAGE_BYTES) return true;
    return (DECORATIVE_IMAGE_NAME.test(filename) || GENERIC_IMAGE_NAME.test(filename)) && size < MAX_DECORATIVE_IMAGE_BYTES;
}

export function worthIngesting(filename: string, mime: string, size: number): boolean {
    if (!filename.trim() || size < MIN_BYTES) return false;
    return !isMailDecoration(filename, mime, size);
}

/**
 * The same file attached to several mails (a monthly statement forwarded, a PDF in every reply of a thread) is stored once:
 * same name and same size as one already in the folder. `known` holds `name|size` keys of the files already stored.
 */
export function attachmentKey(filename: string, size: number): string {
    return `${filename.trim().toLowerCase()}|${size}`;
}
export function isDuplicateAttachment(known: ReadonlySet<string>, filename: string, size: number): boolean {
    return known.has(attachmentKey(filename, size));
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

/**
 * IMAP: the parser already holds every attachment's bytes — no extra network cost. `sender` is the message's From,
 * kept as the documents' provenance.
 */
export async function ingestImapAttachments(
    tenant: string,
    product: Product,
    messageId: string,
    attachments: MailAttachment[],
    sender?: string,
): Promise<void> {
    try {
        if (!emailIngestEnabled(product)) return;
        // Most mail has no attachment: do not pull in the whole ingest route module for it.
        if (attachments.length === 0) return;
        // Mail already judged spam (a re-sync) brings nothing into the Brain.
        if (judgedSpam(openMirrorStore(tenant, product), messageId)) return;
        const origin = attachmentOrigin(sender, messageId);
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
                        origin,
                    });
                    // its own attachments, one level down: a forwarded message inside it is read, not opened
                    if (!nested) await consider(fwd.attachments, true);
                    continue;
                }
                const filename = a.filename ?? "";
                if (!worthIngesting(filename, mime, bytes.length)) continue;
                if (!isSupportedDocumentName(filename)) continue;
                if (!attachmentForBrain(product, filename, mime)) continue;
                taken += 1;
                ingestDocumentBytes({
                    tenant,
                    product,
                    fileId: attachmentFileId(messageId, filename, bytes.length),
                    filename,
                    bytes,
                    folder: EMAIL_ATTACHMENT_FOLDER,
                    origin,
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
/**
 * At most two threads' attachments are fetched at once. Each call is fire-and-forget, so a backfill (or a busy delta) used
 * to start dozens in parallel and Gmail answered the burst with 403 rate-limit errors for everything else.
 */
const attachmentSlots = createLimiter(Number(process.env.SHINRAI_EMAIL_ATTACHMENT_PARALLEL) || 2);

export function ingestGmailAttachments(
    tenant: string,
    product: Product,
    accessToken: string,
    detail: gmail.InboxThreadDetail,
): Promise<void> {
    // Nothing to fetch: do not take a slot (most threads carry no attachment).
    if (!detail.messages.some((m) => (m.attachments?.length ?? 0) > 0)) return Promise.resolve();
    return attachmentSlots(() => ingestGmailAttachmentsNow(tenant, product, accessToken, detail));
}

async function ingestGmailAttachmentsNow(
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
        // name|size of what the folder already holds: the same file attached to another mail is not stored again
        const storedKeys = new Set(
            h.listFiles().filter((f) => f.folder === EMAIL_ATTACHMENT_FOLDER).map((f) => attachmentKey(f.name, f.size_bytes)),
        );
        // A thread whose newest message was judged spam brings nothing into the Brain; nor does a message judged spam.
        const newest = detail.messages.at(-1);
        if (newest && judgedSpam(h, newest.message_id)) return;
        for (const m of detail.messages) {
            if (judgedSpam(h, m.message_id)) continue;
            const origin = attachmentOrigin(m.from, m.message_id, detail.thread_id);
            let taken = 0;
            for (const a of m.attachments ?? []) {
                if (taken >= MAX_PER_MESSAGE) break;
                const forwarded = isForwardedMessage(a.filename, a.mime_type);
                if (!forwarded) {
                    if (!worthIngesting(a.filename, a.mime_type, a.size)) continue;
                    if (!isSupportedDocumentName(a.filename)) continue;
                    if (!attachmentForBrain(product, a.filename, a.mime_type)) continue;
                }
                const fileId = attachmentFileId(m.message_id, a.filename, a.size);
                if (h.getFile(fileId)) continue;
                if (isDuplicateAttachment(storedKeys, a.filename ?? "", a.size)) continue;
                taken += 1;
                const bytes = await gmail.getAttachmentBytes(accessToken, m.message_id, a.attachment_id);
                if (!bytes) continue;
                if (forwarded) {
                    // Its own attachments are not opened here: Gmail lists them as parts of this message already.
                    const fwd = await readForwardedMessage(bytes);
                    if (!fwd) continue;
                    ingestDocumentBytes({ tenant, product, fileId, filename: fwd.filename, bytes: fwd.markdown, folder: EMAIL_ATTACHMENT_FOLDER, origin });
                    continue;
                }
                ingestDocumentBytes({
                    tenant,
                    product,
                    fileId,
                    filename: a.filename,
                    bytes,
                    folder: EMAIL_ATTACHMENT_FOLDER,
                    origin,
                });
            }
        }
    } catch (err) {
        // eslint-disable-next-line no-console
        console.warn(`[ingest-email] gmail attachments failed for thread ${detail.thread_id}:`, err);
    }
}
