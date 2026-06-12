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
import { useState } from "react";

interface ComposeModalProps {
    open: boolean;
    onClose: () => void;
}

export function ComposeModal({ open, onClose }: ComposeModalProps) {
    const { messages } = useApp();
    const [to, setTo] = useState("");
    const [subject, setSubject] = useState("");
    const [body, setBody] = useState("");

    const submit = (e: React.FormEvent) => {
        e.preventDefault();
        const prompt =
            `Send a new email using your email tool. To: ${to.trim()}. ` +
            `Subject: "${subject.trim()}". ` +
            `Write the body in the recipient's language, conveying: ${body.trim()} ` +
            `Mint the draft for my approval — do not claim it is sent until I approve.`;
        dockAsk("email", prompt);
        setTo("");
        setSubject("");
        setBody("");
        onClose();
    };

    return (
        <Modal
            open={open}
            title={messages.composeTitle}
            subtitle={messages.composeMoatNote}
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
                        rows={5}
                        className="shinrai-field resize-y"
                        placeholder={messages.composeBodyHint}
                        value={body}
                        onChange={(e) => setBody(e.target.value)}
                    />
                </label>
                <div className="flex justify-end gap-2 pt-1">
                    <button type="button" className="shinrai-btn shinrai-btn-ghost" onClick={onClose}>
                        {messages.cancel}
                    </button>
                    <button type="submit" className="shinrai-btn shinrai-btn-primary">
                        {messages.composeDraft}
                    </button>
                </div>
            </form>
        </Modal>
    );
}
