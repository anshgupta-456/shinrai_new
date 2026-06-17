/**
 * MeetingAudio — record/upload → ASR → transcript → hybrid minutes (P9·1 slice 4+).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 * Hybrid stack: CPU ASR (kotoba/faster-whisper + sherpa diarization) for verbatim
 * transcript; Gemma 4 26B genius (BE) for structured minutes; moat commit via
 * meeting_minutes_writeback on the dedicated chat `minutes-<meeting>`.
 */
import { useApp } from "@/lib/app-context";
import { RecordingPlayer } from "@/components/meetings/RecordingPlayer";
import {
    generateMeetingMinutes,
    postTurn,
    uploadMeetingAudio,
    upsertChat,
    type FileRow,
} from "@/lib/coreClient";
import { useEffect, useRef, useState } from "react";
import { MEETING_AUDIO_ACCEPT, normalizeAudioUploadFile } from "@/lib/meetingAudio";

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
    const [uploadError, setUploadError] = useState<string | null>(null);
    const [generating, setGenerating] = useState(false);
    const [minutesPreview, setMinutesPreview] = useState<string | null>(null);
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
        setMinutesPreview(null);
        setUploadError(null);
        try {
            await uploadMeetingAudio(opts, meetingId, blob, filename, locale);
            onChanged();
        } catch (err) {
            const msg = err instanceof Error ? err.message : messages.uploadAudioFailed;
            setUploadError(msg === "unsupported_format" ? messages.unsupportedAudioFormat : msg);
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
        setMinutesPreview(null);
        try {
            const { minutes_md } = await generateMeetingMinutes(
                opts,
                meetingId,
                meetingTitle,
                locale,
            );
            setMinutesPreview(minutes_md);

            const chatId = `minutes-${meetingId}`;
            await upsertChat(opts, { chat_id: chatId, title: `✦ minutes ${meetingTitle}` }).catch(
                () => undefined,
            );
            const commitPrompt =
                `Commit these meeting minutes exactly as written using your meeting minutes tool ` +
                `with meeting_id ${meetingId}. Do not rewrite or summarise again — use this exact markdown:\n\n` +
                minutes_md;
            await postTurn(opts, chatId, commitPrompt, () => undefined);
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
                    accept={MEETING_AUDIO_ACCEPT}
                    hidden
                    onChange={(e) => {
                        const f = e.target.files?.[0];
                        e.target.value = "";
                        if (!f) return;
                        try {
                            const { blob, filename } = normalizeAudioUploadFile(f);
                            void upload(blob, filename);
                        } catch {
                            setUploadError(messages.unsupportedAudioFormat);
                        }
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
            {uploadError && (
                <p className="text-sm text-[var(--color-danger)]" role="alert">
                    {uploadError}
                </p>
            )}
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
                    <div key={r.file_id} className="space-y-1">
                        <p className="flex items-center gap-2 text-sm">
                            <span className="min-w-0 truncate">{r.name}</span>
                            <span
                                className={`rounded-full px-2 py-0.5 text-xs ${status === "transcribing" ? "thinking-shimmer" : ""}`}
                                style={{ color: tone, background: `color-mix(in srgb, ${tone} 12%, transparent)` }}
                            >
                                {label}
                            </span>
                        </p>
                        {typeof m.blob_ext === "string" && (
                            <RecordingPlayer
                                fileId={r.file_id}
                                name={r.name}
                                blobExt={String(m.blob_ext)}
                            />
                        )}
                    </div>
                );
            })}
            {minutesPreview && (
                <details
                    open
                    className="rounded-lg border border-[var(--line)] bg-[var(--surface-elevated)] p-3 text-sm"
                >
                    <summary className="cursor-pointer font-medium">{messages.minutesPreview}</summary>
                    <pre className="mt-3 max-h-64 overflow-y-auto whitespace-pre-wrap font-sans leading-relaxed">
                        {minutesPreview}
                    </pre>
                </details>
            )}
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
