"use client";

/**
 * ComposeModal — structured compose that routes through the moat: the form
 * hands a precise instruction to the email dock agent, which MINTS an
 * email_send_new draft → ApprovalCard. Nothing sends without the human seal.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 */
import { Modal } from "@/components/ui/Modal";
import { dockAsk } from "@/components/dock/AssistantDock";
import { useApp } from "@/lib/app-context";
import { useEffect, useState } from "react";

export type ComposeSeed = {
    mode: "new" | "forward" | "reply";
    to?: string;
    subject: string;
    body: string;
    /** Required for reply drafts (moat: email_send_reply_draft). */
    threadId?: string;
};

interface ComposeModalProps {
    open: boolean;
    onClose: () => void;
    seed?: ComposeSeed | null;
}

export function ComposeModal({ open, onClose, seed = null }: ComposeModalProps) {
    const { messages } = useApp();
    const [to, setTo] = useState("");
    const [subject, setSubject] = useState("");
    const [body, setBody] = useState("");

    useEffect(() => {
        if (!open) return;
        if (seed) {
            setTo(seed.to ?? "");
            setSubject(seed.subject);
            setBody(seed.body);
        } else {
            setTo("");
            setSubject("");
            setBody("");
        }
    }, [open, seed]);

    const isForward = seed?.mode === "forward";
    const isReply = seed?.mode === "reply";

    const submit = (e: React.FormEvent) => {
        e.preventDefault();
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
        onClose();
    };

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
                    <span className="mb-1.5 block font-medium">{messages.composeBody}</span>
                    <textarea
                        name="compose-body"
                        required
                        rows={isForward ? 10 : 5}
                        className="shinrai-field resize-y"
                        placeholder={
                            isForward ? undefined : messages.composeBodyHint
                        }
                        value={body}
                        onChange={(e) => setBody(e.target.value)}
                    />
                </label>
                <div className="flex justify-end gap-2 pt-1">
                    <button type="button" className="shinrai-btn shinrai-btn-ghost" onClick={onClose}>
                        {messages.cancel}
                    </button>
                    <button type="submit" className="shinrai-btn shinrai-btn-primary">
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
