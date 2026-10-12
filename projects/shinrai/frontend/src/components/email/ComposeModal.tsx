"use client";

/**
 * ComposeModal — structured compose that routes through the moat: the form
 * hands a precise instruction to the email dock agent, which MINTS an
 * email_send_new draft → ApprovalCard. Nothing sends without the human seal.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * A reply can start from an AI draft written from the thread AND the knowledge base (the Brain: files, mail and
 * attachments, meeting transcripts — BE lib/google/replyDraft.ts). The form shows what the draft is grounded on,
 * names figures no source states, and will not prepare a reply while a placeholder the drafter left
 * (【要確認：…】 / [TBD: …]) is still in it. The draft is only text in the box: the user edits it, and sending is
 * the same mint → approve as a reply typed by hand.
 */
import { Modal } from "@/components/ui/Modal";
import { dockAsk } from "@/components/dock/AssistantDock";
import { useApp } from "@/lib/app-context";
import { requestReplyDraft, type ReplyDraft } from "@/lib/coreClient";
import { draftPlaceholders, draftSourceHref, promisesStillIn } from "@/lib/replyDraftView";
import { useEffect, useMemo, useState } from "react";

export type ComposeSeed = {
    mode: "new" | "forward" | "reply";
    to?: string;
    subject: string;
    body: string;
    /** Required for reply drafts (moat: email_send_reply_draft). */
    threadId?: string;
    /** The AI draft the body came from, when it did. */
    draft?: ReplyDraft | null;
};

interface ComposeModalProps {
    open: boolean;
    onClose: () => void;
    seed?: ComposeSeed | null;
}

const VERIFICATION_TONE: Record<string, string> = {
    supported: "border-emerald-200 bg-emerald-50 text-emerald-700",
    partial: "border-amber-200 bg-amber-50 text-amber-700",
    unsupported: "border-rose-200 bg-rose-50 text-rose-700",
};

export function ComposeModal({ open, onClose, seed = null }: ComposeModalProps) {
    const { messages, session, product, locale } = useApp();
    const [to, setTo] = useState("");
    const [subject, setSubject] = useState("");
    const [body, setBody] = useState("");
    const [draft, setDraft] = useState<ReplyDraft | null>(null);
    const [drafting, setDrafting] = useState(false);
    const [draftError, setDraftError] = useState(false);

    useEffect(() => {
        if (!open) return;
        setDraftError(false);
        setDrafting(false);
        if (seed) {
            setTo(seed.to ?? "");
            setSubject(seed.subject);
            setBody(seed.body);
            setDraft(seed.draft ?? null);
        } else {
            setTo("");
            setSubject("");
            setBody("");
            setDraft(null);
        }
    }, [open, seed]);

    const isForward = seed?.mode === "forward";
    const isReply = seed?.mode === "reply";
    const threadId = seed?.threadId;

    const placeholders = useMemo(() => draftPlaceholders(body), [body]);
    // The BE checked these figures against the thread and every retrieved source; show the ones still in the text.
    const uncheckedFigures = useMemo(
        () => (draft?.unverified_figures ?? []).filter((f) => body.includes(f)),
        [draft, body],
    );
    const uncheckedPromises = useMemo(
        () => promisesStillIn(body, draft?.unsupported_commitments),
        [draft, body],
    );
    const verdict = useMemo(() => new Map((draft?.verifications ?? []).map((v) => [v.ref, v.status])), [draft]);

    const draftWithAi = async () => {
        if (!session || !threadId || drafting) return;
        setDrafting(true);
        setDraftError(false);
        const next = await requestReplyDraft(
            { token: session.token, product, locale },
            threadId,
            draft !== null,
        );
        setDrafting(false);
        if (!next) {
            setDraftError(true);
            return;
        }
        setDraft(next);
        setBody(next.body);
        if (!to.trim() && next.to) setTo(next.to);
        if (!subject.trim() && next.subject) setSubject(next.subject);
    };

    const submit = (e: React.FormEvent) => {
        e.preventDefault();
        if (placeholders.length > 0) return;
        const toVal = to.trim();
        const subjectVal = subject.trim();
        const bodyVal = body.trim();

        if (isReply && seed?.threadId) {
            const prompt =
                `Mint email_send_reply_draft exactly as written — do not rewrite, translate, or improve the body. ` +
                `Thread ID: ${seed.threadId}. To: ${toVal}. Subject: "${subjectVal}". ` +
                `Body (verbatim):\n${bodyVal || "(draft a courteous reply conveying the intent above)"}\n` +
                `Mint the draft for my approval — do not claim it is sent until I approve.`;
            dockAsk("email", prompt);
        } else if (isForward) {
            const prompt =
                `Mint email_send_new_draft exactly as written — do not rewrite, translate, or improve the body. ` +
                `To: ${toVal}. Subject: "${subjectVal}". ` +
                `Body (verbatim):\n${bodyVal}\n` +
                `Mint the draft for my approval — do not claim it is sent until I approve.`;
            dockAsk("email", prompt);
        } else {
            const prompt =
                `Send a new email using your email tool. To: ${toVal}. ` +
                `Subject: "${subjectVal}". ` +
                `Write the body in the recipient's language, conveying: ${bodyVal} ` +
                `Mint the draft for my approval — do not claim it is sent until I approve.`;
            dockAsk("email", prompt);
        }

        setTo("");
        setSubject("");
        setBody("");
        setDraft(null);
        onClose();
    };

    const brain = draft?.grounded_on.brain;

    return (
        <Modal
            open={open}
            title={
                isReply
                    ? messages.composeReplyTitle
                    : isForward
                      ? messages.composeForwardTitle
                      : messages.composeTitle
            }
            subtitle={
                isReply
                    ? messages.composeReplyMoatNote
                    : isForward
                      ? messages.composeForwardMoatNote
                      : messages.composeMoatNote
            }
            onClose={onClose}
        >
            <form className="space-y-4" onSubmit={submit}>
                <label className="block text-sm">
                    <span className="mb-1.5 block font-medium">{messages.composeTo}</span>
                    <input
                        name="compose-to"
                        type="email"
                        required
                        autoFocus
                        className="shinrai-field"
                        placeholder="name@example.com"
                        value={to}
                        onChange={(e) => setTo(e.target.value)}
                    />
                </label>
                <label className="block text-sm">
                    <span className="mb-1.5 block font-medium">{messages.composeSubject}</span>
                    <input
                        name="compose-subject"
                        required
                        className="shinrai-field"
                        value={subject}
                        onChange={(e) => setSubject(e.target.value)}
                    />
                </label>
                <label className="block text-sm">
                    <span className="mb-1.5 flex items-center justify-between gap-2">
                        <span className="font-medium">{messages.composeBody}</span>
                        {isReply && threadId && (
                            <button
                                type="button"
                                onClick={() => void draftWithAi()}
                                disabled={drafting || !session}
                                aria-label={draft ? messages.composeAiRedraft : messages.composeAiDraft}
                                className="inline-flex items-center gap-1 rounded-full border border-indigo-200 bg-indigo-50 px-2.5 py-1 text-xs font-semibold text-indigo-700 hover:bg-indigo-100 disabled:opacity-60"
                            >
                                <span aria-hidden>✦</span>
                                {drafting
                                    ? messages.composeAiDrafting
                                    : draft
                                      ? messages.composeAiRedraft
                                      : messages.composeAiDraft}
                            </button>
                        )}
                    </span>
                    <textarea
                        name="compose-body"
                        required
                        rows={isForward ? 10 : draft ? 12 : 5}
                        className="shinrai-field resize-y"
                        placeholder={
                            isForward ? undefined : isReply ? messages.composeReplyBodyHint : messages.composeBodyHint
                        }
                        value={body}
                        onChange={(e) => setBody(e.target.value)}
                    />
                </label>

                {draftError && (
                    <p role="alert" className="rounded-lg border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-800">
                        {messages.composeAiDraftFailed}
                    </p>
                )}

                {draft && (
                    <section
                        aria-label={messages.composeGroundedOn}
                        className="space-y-2 rounded-xl border border-slate-200 bg-slate-50/70 px-3 py-2.5 text-xs text-slate-600"
                    >
                        <p className="text-[11px] text-slate-500">{messages.composeAiDraftNote}</p>
                        {brain === "unavailable" && <p className="text-amber-700">{messages.composeBrainUnavailable}</p>}
                        {(brain === "no_match" || brain === "off") && <p>{messages.composeNoSources}</p>}
                        {draft.citations.length > 0 && (
                            <div>
                                <div className="mb-1 text-[11px] font-semibold uppercase tracking-wider text-slate-400">
                                    {messages.composeGroundedOn}
                                </div>
                                <ol className="space-y-1.5">
                                    {draft.citations.map((c) => {
                                        const status = verdict.get(c.ref);
                                        return (
                                            <li key={c.ref} className="flex items-start gap-2">
                                                <span className="mt-0.5 shrink-0 font-mono text-[11px] text-slate-400">[{c.ref}]</span>
                                                <div className="min-w-0 flex-1">
                                                    <div className="flex flex-wrap items-center gap-1.5">
                                                        <span className="truncate font-medium text-slate-700">{c.title || c.document_id}</span>
                                                        {status && (
                                                            <span
                                                                className={`rounded-full border px-1.5 text-[10px] ${VERIFICATION_TONE[status] ?? ""}`}
                                                            >
                                                                {status === "supported"
                                                                    ? messages.verificationSupported
                                                                    : status === "partial"
                                                                      ? messages.verificationPartial
                                                                      : messages.verificationUnsupported}
                                                            </span>
                                                        )}
                                                        <a
                                                            href={draftSourceHref(product, c.document_id)}
                                                            target="_blank"
                                                            rel="noreferrer"
                                                            className="text-[11px] font-semibold text-indigo-600 hover:text-indigo-800"
                                                        >
                                                            {messages.composeOpenSource}
                                                        </a>
                                                    </div>
                                                    <p className="line-clamp-2 text-[11px] text-slate-500">{c.quote}</p>
                                                </div>
                                            </li>
                                        );
                                    })}
                                </ol>
                            </div>
                        )}
                        {uncheckedFigures.length > 0 && (
                            <p className="text-amber-700">
                                {messages.composeCheckFigures} {uncheckedFigures.join(", ")}
                            </p>
                        )}
                        {uncheckedPromises.length > 0 && (
                            <div className="text-amber-700">
                                <p>{messages.composeCheckPromises}</p>
                                <ul className="mt-0.5 list-disc pl-4">
                                    {uncheckedPromises.map((p) => (
                                        <li key={p}>{p}</li>
                                    ))}
                                </ul>
                            </div>
                        )}
                    </section>
                )}

                {placeholders.length > 0 && (
                    <div role="status" className="rounded-lg border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-800">
                        <div>{messages.composeFillPlaceholders.replace("{n}", String(placeholders.length))}</div>
                        <ul className="mt-1 list-disc pl-4">
                            {placeholders.map((p) => (
                                <li key={p}>{p}</li>
                            ))}
                        </ul>
                    </div>
                )}

                <div className="flex justify-end gap-2 pt-1">
                    <button type="button" className="shinrai-btn shinrai-btn-ghost" onClick={onClose}>
                        {messages.cancel}
                    </button>
                    <button type="submit" className="shinrai-btn shinrai-btn-primary" disabled={placeholders.length > 0}>
                        {isReply
                            ? messages.composeReplyDraft
                            : isForward
                              ? messages.composeForwardDraft
                              : messages.composeDraft}
                    </button>
                </div>
            </form>
        </Modal>
    );
}
