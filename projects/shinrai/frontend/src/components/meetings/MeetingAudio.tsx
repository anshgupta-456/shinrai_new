"use client";

/**
 * MeetingAudio — record/upload → ASR → transcript → minutes (P9·1 slice 4).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 * Recording: MediaRecorder webm/opus. Status rides the files-meta poll the
 * meetings page already runs. Minutes: a normal agent turn (the moat path) on
 * the dedicated chat `minutes-<meeting>` with the transcript inlined.
 */
import { useApp } from "@/lib/app-context";
import {
    postTurn,
    uploadMeetingAudio,
    upsertChat,
    type FileRow,
} from "@/lib/coreClient";
import { useEffect, useRef, useState } from "react";

interface TranscriptSegment {
    start: number;
    end: number;
    text: string;
    speaker: string;
}

function metaOf(row: FileRow): Record<string, unknown> {
    try {
        return JSON.parse(row.meta) as Record<string, unknown>;
    } catch {
        return {};
    }
}

function ts(sec: number): string {
    return `${Math.floor(sec / 60)}:${String(Math.floor(sec % 60)).padStart(2, "0")}`;
}

/** Stable, distinct color per speaker label (diarization timeline). */
const SPEAKER_HUES = [210, 280, 150, 30, 340, 190, 90, 260];
function speakerColor(speaker: string, order: string[]): string {
    const idx = Math.max(0, order.indexOf(speaker));
    return `hsl(${SPEAKER_HUES[idx % SPEAKER_HUES.length]} 70% 45%)`;
}

export function MeetingAudio({
    meetingId,
    meetingTitle,
    files,
    onChanged,
}: {
    meetingId: string;
    meetingTitle: string;
    files: FileRow[];
    onChanged: () => void;
}) {
    const { session, product, locale, messages } = useApp();
    const [recording, setRecording] = useState(false);
    const [elapsed, setElapsed] = useState(0);
    const [uploading, setUploading] = useState(false);
    const [generating, setGenerating] = useState(false);
    const recorder = useRef<MediaRecorder | null>(null);
    const chunks = useRef<Blob[]>([]);
    const timer = useRef<ReturnType<typeof setInterval> | null>(null);
    const fileInput = useRef<HTMLInputElement>(null);

    useEffect(() => () => {
        if (timer.current) clearInterval(timer.current);
        recorder.current?.stream.getTracks().forEach((t) => t.stop());
    }, []);

    if (!session) return null;
    const opts = { token: session.token, product };

    const recordings = files.filter(
        (f) => f.kind === "recording" && metaOf(f).meeting_id === meetingId,
    );
    const transcripts = files.filter(
        (f) => f.kind === "transcript" && metaOf(f).meeting_id === meetingId,
    );

    const upload = async (blob: Blob, filename: string) => {
        setUploading(true);
        try {
            await uploadMeetingAudio(opts, meetingId, blob, filename, locale);
            onChanged();
        } finally {
            setUploading(false);
        }
    };

    const startRecording = async () => {
        const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
        const rec = new MediaRecorder(stream, { mimeType: "audio/webm;codecs=opus" });
        chunks.current = [];
        rec.ondataavailable = (e) => e.data.size > 0 && chunks.current.push(e.data);
        rec.onstop = () => {
            stream.getTracks().forEach((t) => t.stop());
            const blob = new Blob(chunks.current, { type: "audio/webm" });
            if (blob.size > 0) void upload(blob, `recording-${Date.now()}.webm`);
        };
        rec.start(1000);
        recorder.current = rec;
        setElapsed(0);
        setRecording(true);
        timer.current = setInterval(() => setElapsed((e) => e + 1), 1000);
    };

    const stopRecording = () => {
        recorder.current?.stop();
        if (timer.current) clearInterval(timer.current);
        setRecording(false);
    };

    const generateMinutes = async () => {
        const t = transcripts[0];
        if (!t || generating) return;
        setGenerating(true);
        try {
            const meta = metaOf(t);
            const segments = (meta.segments as TranscriptSegment[] | undefined) ?? [];
            const text = segments
                .map((s) => `[${s.speaker} ${ts(s.start)}] ${s.text}`)
                .join("\n")
                .slice(0, 20000);
            const chatId = `minutes-${meetingId}`;
            await upsertChat(opts, { chat_id: chatId, title: `✦ minutes ${meetingTitle}` }).catch(
                () => undefined,
            );
            const outLang =
                locale === "ja"
                    ? "Japanese (日本語), business 敬語"
                    : "English";
            // SOTA structured-minutes template (Granola/Otter/Fireflies pattern):
            // structure over raw transcript, owner→action→date on every action,
            // [TBD] when unassigned, and a strict anti-hallucination QA rule.
            const prompt =
                `You are writing the canonical record of this meeting. Write meeting minutes in ${outLang} ` +
                `for "${meetingTitle}" from the diarized transcript below, using EXACTLY these sections ` +
                `as Markdown headings:\n\n` +
                `## Summary\n1–3 sentences on why the meeting happened and the outcome.\n\n` +
                `## Decisions\nOne bullet per decision, leading with the decision itself. Omit the section if none.\n\n` +
                `## Action Items\nA Markdown table with columns | Owner | Action | Due |. ` +
                `Every row MUST name an owner (use [TBD] if the meeting did not assign one) and a due date (use [TBD] if none).\n\n` +
                `## Open Questions\nNumbered list of unresolved questions. Omit if none.\n\n` +
                `## Notes\nKey quotes or context worth keeping. Keep it short.\n\n` +
                `RULES: Prioritise decisions and action items over discussion. Attribute actions to the ` +
                `speaker who owned them. NEVER invent attendees, owners, dates, or commitments that are ` +
                `not supported by the transcript — when unknown, write [TBD]. Keep the whole document under ` +
                `~600 words. Then commit it with your meeting minutes tool using meeting_id ${meetingId}.\n\n` +
                `----- TRANSCRIPT -----\n${text}`;
            await postTurn(opts, chatId, prompt, () => undefined);
            onChanged();
        } finally {
            setGenerating(false);
        }
    };

    return (
        <div className="space-y-3">
            <h3 className="font-display text-base font-semibold">{messages.recordings}</h3>
            <div className="flex flex-wrap items-center gap-2">
                {recording ? (
                    <button
                        type="button"
                        className="shinrai-btn bg-[var(--color-danger)] text-white"
                        onClick={stopRecording}
                    >
                        ■ {messages.stopRecording} <span className="tabular">{ts(elapsed)}</span>
                    </button>
                ) : (
                    <button
                        type="button"
                        className="shinrai-btn shinrai-btn-primary"
                        disabled={uploading}
                        onClick={() => void startRecording()}
                    >
                        ● {messages.record}
                    </button>
                )}
                <button
                    type="button"
                    className="shinrai-btn shinrai-btn-ghost"
                    disabled={uploading || recording}
                    onClick={() => fileInput.current?.click()}
                >
                    {uploading ? (
                        <span className="shinrai-spinner" aria-hidden />
                    ) : (
                        messages.uploadAudio
                    )}
                </button>
                <input
                    ref={fileInput}
                    type="file"
                    name="meeting-audio"
                    accept="audio/*,.m4a,.mp3,.wav,.webm,.ogg,.aac,.mp4,.flac"
                    hidden
                    onChange={(e) => {
                        const f = e.target.files?.[0];
                        e.target.value = "";
                        if (f) void upload(f, f.name);
                    }}
                />
                {transcripts.length > 0 && (
                    <button
                        type="button"
                        className="shinrai-btn shinrai-btn-primary"
                        disabled={generating}
                        onClick={() => void generateMinutes()}
                    >
                        {generating ? messages.generatingMinutes : messages.generateMinutes}
                    </button>
                )}
            </div>
            {recordings.map((r) => {
                const m = metaOf(r);
                const status = String(m.status ?? "");
                const tone =
                    status === "done"
                        ? "var(--color-success)"
                        : status === "failed"
                          ? "var(--color-danger)"
                          : "var(--color-gold)";
                const label =
                    status === "done"
                        ? messages.transcribed
                        : status === "failed"
                          ? messages.transcribeFailed
                          : messages.transcribing;
                return (
                    <p key={r.file_id} className="flex items-center gap-2 text-sm">
                        <span className="min-w-0 truncate">{r.name}</span>
                        <span
                            className={`rounded-full px-2 py-0.5 text-xs ${status === "transcribing" ? "thinking-shimmer" : ""}`}
                            style={{ color: tone, background: `color-mix(in srgb, ${tone} 12%, transparent)` }}
                        >
                            {label}
                        </span>
                    </p>
                );
            })}
            {transcripts.map((t) => {
                const m = metaOf(t);
                const segments = (m.segments as TranscriptSegment[] | undefined) ?? [];
                const speakers = (m.speakers as string[] | undefined) ?? [];
                const order = speakers.length ? speakers : [...new Set(segments.map((s) => s.speaker))];
                return (
                    <details
                        key={t.file_id}
                        open
                        className="rounded-lg border border-[var(--line)] p-3 text-sm"
                    >
                        <summary className="flex cursor-pointer flex-wrap items-center gap-2">
                            <span className="font-medium">{messages.transcript}</span>
                            <span className="text-xs text-[var(--color-muted)]">
                                {String(m.language ?? "?")}
                                {typeof m.duration_s === "number" && ` · ${ts(m.duration_s)}`}
                            </span>
                            {order.map((sp) => (
                                <span
                                    key={sp}
                                    className="inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-xs"
                                    style={{
                                        color: speakerColor(sp, order),
                                        background: `color-mix(in srgb, ${speakerColor(sp, order)} 12%, transparent)`,
                                    }}
                                >
                                    <span
                                        className="h-1.5 w-1.5 rounded-full"
                                        style={{ background: speakerColor(sp, order) }}
                                    />
                                    {sp}
                                </span>
                            ))}
                            {m.diarization === "unavailable" && (
                                <span className="text-xs text-[var(--color-muted)]">
                                    ({messages.diarizationUnavailable})
                                </span>
                            )}
                        </summary>
                        <div className="mt-3 max-h-80 space-y-2.5 overflow-y-auto pr-1">
                            {segments.map((s, i) => {
                                const prev = segments[i - 1];
                                const newSpeaker = !prev || prev.speaker !== s.speaker;
                                return (
                                    <div key={i} className="flex gap-2.5">
                                        <span
                                            className="tabular mt-0.5 w-9 shrink-0 text-right text-[0.7rem] text-[var(--color-muted)]"
                                            aria-hidden={!newSpeaker}
                                        >
                                            {newSpeaker ? ts(s.start) : ""}
                                        </span>
                                        <div className="min-w-0 flex-1">
                                            {newSpeaker && (
                                                <span
                                                    className="mb-0.5 block text-xs font-semibold"
                                                    style={{ color: speakerColor(s.speaker, order) }}
                                                >
                                                    {s.speaker}
                                                </span>
                                            )}
                                            <p className="leading-relaxed">{s.text}</p>
                                        </div>
                                    </div>
                                );
                            })}
                        </div>
                    </details>
                );
            })}
        </div>
    );
}
