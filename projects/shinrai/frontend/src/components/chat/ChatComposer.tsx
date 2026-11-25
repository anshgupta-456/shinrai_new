"use client";

/**
 * ChatComposer — unified assistant/dock input (Gemini/ChatGPT pattern):
 * one glass pill, + attach, mic dictation, ↑ send; textarea grows to 7 lines.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 */
import { toast } from "@/components/shell/Toast";
import { useApp } from "@/lib/app-context";
import { transcribeAudio, type ApiOptions } from "@/lib/coreClient";
import { ContextMeter } from "@/components/chat/ContextMeter";
import type { RunContextView, RunUsageView } from "@/lib/runStats";
import { useCallback, useEffect, useRef, useState } from "react";

const MAX_LINES = 7;
const ATTACH_ACCEPT =
    ".pdf,.doc,.docx,.xls,.xlsx,.ppt,.pptx,.txt,.md,.csv,.png,.jpg,.jpeg,.webp,.gif,.heic,image/*";

type AttachmentChip = {
    name: string;
    kind: "doc" | "image" | "other";
    uploading: boolean;
    progress: number;
};

function attachmentKind(file: File): AttachmentChip["kind"] {
    if (file.type.startsWith("image/")) return "image";
    const ext = file.name.split(".").pop()?.toLowerCase() ?? "";
    if (["pdf", "doc", "docx", "xls", "xlsx", "ppt", "pptx", "txt", "md", "csv"].includes(ext)) return "doc";
    return "other";
}

function IconPlus({ className = "h-4 w-4" }: { className?: string }) {
    return (
        <svg className={className} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden>
            <path d="M12 5v14M5 12h14" strokeLinecap="round" />
        </svg>
    );
}

function IconMic({ className = "h-4 w-4" }: { className?: string }) {
    return (
        <svg className={className} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.75" aria-hidden>
            <path d="M12 14a3 3 0 0 0 3-3V6a3 3 0 1 0-6 0v5a3 3 0 0 0 3 3z" strokeLinejoin="round" />
            <path d="M19 11a7 7 0 0 1-14 0M12 18v3" strokeLinecap="round" />
        </svg>
    );
}

function IconSend({ className = "h-4 w-4" }: { className?: string }) {
    return (
        <svg className={className} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden>
            <path d="m12 19V5M5 12l7-7 7 7" strokeLinecap="round" strokeLinejoin="round" />
        </svg>
    );
}

function IconGlobe({ className = "h-4 w-4" }: { className?: string }) {
    return (
        <svg className={className} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.75" aria-hidden>
            <circle cx="12" cy="12" r="9" />
            <path d="M3 12h18M12 3c2.6 2.7 2.6 15.3 0 18M12 3c-2.6 2.7-2.6 15.3 0 18" strokeLinecap="round" />
        </svg>
    );
}

function IconStop({ className = "h-3.5 w-3.5" }: { className?: string }) {
    return (
        <svg className={className} viewBox="0 0 24 24" fill="currentColor" aria-hidden>
            <rect x="6" y="6" width="12" height="12" rx="1" />
        </svg>
    );
}

export interface ChatComposerProps {
    value: string;
    onChange: (value: string) => void;
    onSubmit: () => void;
    placeholder: string;
    disabled?: boolean;
    busy?: boolean;
    onStop?: () => void;
    api?: ApiOptions | null;
    onAttach?: (file: File, onProgress?: (pct: number) => void) => Promise<void>;
    /** When provided, renders the 🌐 web toggle. Outbound web access is opt-in
     *  per turn — on-prem-first; nothing leaves the box unless the user flips it. */
    webEnabled?: boolean;
    onToggleWeb?: () => void;
    /** The newest context reading of this conversation; renders the context meter when known. */
    context?: RunContextView | null;
    /** Tokens of the newest answer, for the meter's panel. */
    lastUsage?: RunUsageView | null;
    name?: string;
    className?: string;
}

export function ChatComposer({
    value,
    onChange,
    onSubmit,
    placeholder,
    disabled = false,
    busy = false,
    onStop,
    api,
    onAttach,
    webEnabled,
    onToggleWeb,
    context,
    lastUsage,
    name = "composer",
    className = "",
}: ChatComposerProps) {
    const { locale, messages } = useApp();
    const textareaRef = useRef<HTMLTextAreaElement>(null);
    const fileRef = useRef<HTMLInputElement>(null);
    const recorderRef = useRef<MediaRecorder | null>(null);
    const chunksRef = useRef<Blob[]>([]);
    const [attachment, setAttachment] = useState<AttachmentChip | null>(null);
    const [voiceState, setVoiceState] = useState<"idle" | "recording" | "transcribing">("idle");

    const keyboardHint = locale === "ja" ? "↵ 送信 · ⇧↵ 改行" : "↵ send · ⇧↵ newline";

    const resizeTextarea = useCallback(() => {
        const el = textareaRef.current;
        if (!el) return;
        el.style.height = "auto";
        const lineHeight = parseFloat(getComputedStyle(el).lineHeight) || 22;
        const maxHeight = lineHeight * MAX_LINES + 12;
        const next = Math.min(el.scrollHeight, maxHeight);
        el.style.height = `${next}px`;
        el.style.overflowY = el.scrollHeight > maxHeight ? "auto" : "hidden";
    }, []);

    useEffect(() => {
        resizeTextarea();
    }, [value, resizeTextarea]);

    useEffect(() => {
        return () => {
            recorderRef.current?.state === "recording" && recorderRef.current.stop();
        };
    }, []);

    const handleSubmit = (e: React.FormEvent) => {
        e.preventDefault();
        if (busy) return;
        if (!value.trim() && !attachment?.uploading) return;
        onSubmit();
    };

    const handleKeyDown = (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
        if (e.key === "Enter" && !e.shiftKey) {
            e.preventDefault();
            if (!busy && value.trim()) onSubmit();
        }
    };

    const pickFile = () => fileRef.current?.click();

    const onFileChange = async (e: React.ChangeEvent<HTMLInputElement>) => {
        const file = e.target.files?.[0];
        e.target.value = "";
        if (!file || !onAttach) return;
        const chip: AttachmentChip = { name: file.name, kind: attachmentKind(file), uploading: true, progress: 0 };
        setAttachment(chip);
        try {
            await onAttach(file, (pct) => {
                setAttachment((prev) => (prev ? { ...prev, progress: pct } : null));
            });
            setAttachment((prev) => (prev ? { ...prev, uploading: false, progress: 100 } : null));
        } catch {
            toast(messages.ingestFailed);
            setAttachment(null);
        } finally {
            window.setTimeout(() => setAttachment(null), 2400);
        }
    };

    const stopRecording = () =>
        new Promise<Blob>((resolve, reject) => {
            const rec = recorderRef.current;
            if (!rec) {
                reject(new Error("no recorder"));
                return;
            }
            rec.onstop = () => {
                const blob = new Blob(chunksRef.current, { type: rec.mimeType || "audio/webm" });
                chunksRef.current = [];
                resolve(blob);
            };
            rec.stop();
        });

    const toggleVoice = async () => {
        if (!api || disabled || busy) return;
        if (voiceState === "transcribing") return;

        if (voiceState === "recording") {
            setVoiceState("transcribing");
            try {
                const blob = await stopRecording();
                recorderRef.current = null;
                const ext = blob.type.includes("mp4") ? "dictation.m4a" : "dictation.webm";
                const { text } = await transcribeAudio(api, blob, ext);
                onChange(value ? `${value.trimEnd()} ${text}` : text);
            } catch {
                toast(messages.transcribeFailed);
            } finally {
                setVoiceState("idle");
            }
            return;
        }

        if (!navigator.mediaDevices?.getUserMedia) {
            toast(messages.voiceUnavailable);
            return;
        }
        try {
            const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
            const mime = MediaRecorder.isTypeSupported("audio/webm;codecs=opus")
                ? "audio/webm;codecs=opus"
                : undefined;
            const rec = mime ? new MediaRecorder(stream, { mimeType: mime }) : new MediaRecorder(stream);
            chunksRef.current = [];
            rec.ondataavailable = (ev) => {
                if (ev.data.size > 0) chunksRef.current.push(ev.data);
            };
            rec.onstop = () => stream.getTracks().forEach((t) => t.stop());
            rec.start();
            recorderRef.current = rec;
            setVoiceState("recording");
        } catch {
            toast(messages.voiceUnavailable);
        }
    };

    const canSend = !disabled && !busy && Boolean(value.trim()) && !attachment?.uploading;
    const inputLocked = disabled || busy;

    return (
        <form className={`shinrai-composer ${className}`.trim()} onSubmit={handleSubmit}>
            <input
                ref={fileRef}
                type="file"
                name={`${name}-attachment`}
                hidden
                accept={ATTACH_ACCEPT}
                disabled={inputLocked || attachment?.uploading}
                onChange={(e) => void onFileChange(e)}
            />
            {attachment && (
                <div className="shinrai-composer-attach-row">
                    <span className="shinrai-composer-attach-chip">
                        {!attachment.uploading && (
                            <span
                                className="flex h-4 w-4 shrink-0 items-center justify-center rounded bg-[color-mix(in_srgb,var(--line)_35%,transparent)] text-[0.625rem] font-semibold uppercase text-[var(--color-muted)]"
                                aria-hidden
                            >
                                {attachment.kind === "image" ? "img" : attachment.kind === "doc" ? "doc" : "file"}
                            </span>
                        )}
                        <span className="shinrai-composer-attach-chip-inner">
                            <span className="max-w-[12rem] truncate">{attachment.name}</span>
                            {attachment.uploading && (
                                <span
                                    className="shinrai-composer-upload-progress"
                                    role="progressbar"
                                    aria-valuemin={0}
                                    aria-valuemax={100}
                                    aria-valuenow={attachment.progress}
                                    aria-label={attachment.name}
                                >
                                    <span style={{ width: `${attachment.progress}%` }} />
                                </span>
                            )}
                        </span>
                    </span>
                </div>
            )}
            <div className="shinrai-composer-row">
                <textarea
                    ref={textareaRef}
                    name={name}
                    rows={1}
                    className="shinrai-composer-input"
                    placeholder={placeholder}
                    aria-label={placeholder}
                    value={value}
                    disabled={inputLocked}
                    onChange={(e) => onChange(e.target.value)}
                    onKeyDown={handleKeyDown}
                />
                <div className="shinrai-composer-actions">
                    {onToggleWeb && (
                        <button
                            type="button"
                            className={`shinrai-composer-icon-btn ${webEnabled ? "shinrai-composer-icon-btn-active" : ""}`}
                            aria-label={messages.webSearch}
                            aria-pressed={Boolean(webEnabled)}
                            title={webEnabled ? messages.webSearchOnHint : messages.webSearchOffHint}
                            disabled={inputLocked}
                            onClick={onToggleWeb}
                        >
                            <IconGlobe />
                        </button>
                    )}
                    {onAttach && (
                        <button
                            type="button"
                            className="shinrai-composer-icon-btn"
                            aria-label={messages.attachFile}
                            title={messages.attachFile}
                            disabled={inputLocked || attachment?.uploading}
                            onClick={pickFile}
                        >
                            <IconPlus />
                        </button>
                    )}
                    {api && (
                        <button
                            type="button"
                            className={`shinrai-composer-icon-btn ${
                                voiceState === "recording"
                                    ? "shinrai-composer-icon-btn-recording"
                                    : voiceState === "transcribing"
                                      ? "shinrai-composer-icon-btn-transcribing"
                                      : ""
                            }`}
                            aria-label={
                                voiceState === "recording"
                                    ? messages.stopRecording
                                    : voiceState === "transcribing"
                                      ? messages.thinkingNow
                                      : messages.voiceInput
                            }
                            title={
                                voiceState === "recording" ? messages.stopRecording : messages.voiceInput
                            }
                            disabled={inputLocked || voiceState === "transcribing"}
                            onClick={() => void toggleVoice()}
                        >
                            {voiceState === "transcribing" ? (
                                <span className="shinrai-spinner" aria-hidden />
                            ) : (
                                <IconMic />
                            )}
                        </button>
                    )}
                    <ContextMeter context={context} usage={lastUsage} />
                    {busy ? (
                        <button
                            type="button"
                            className="shinrai-composer-send shinrai-composer-send-stop"
                            aria-label={messages.stop}
                            onClick={onStop}
                        >
                            <IconStop />
                        </button>
                    ) : (
                        <button
                            type="submit"
                            className="shinrai-composer-send"
                            aria-label={messages.send}
                            disabled={!canSend}
                        >
                            <IconSend />
                        </button>
                    )}
                </div>
            </div>
            <p className="shinrai-composer-hint" aria-hidden="true">
                {keyboardHint}
            </p>
        </form>
    );
}
