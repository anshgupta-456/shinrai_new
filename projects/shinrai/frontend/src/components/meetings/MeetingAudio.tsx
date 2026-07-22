/**
 * MeetingAudio — record/upload → ASR → synced transcript → hybrid minutes.
 */
import { useApp } from "@/lib/app-context";
import {
    generateMeetingMinutes,
    postTurn,
    uploadMeetingAudio,
    upsertChat,
    type FileRow,
} from "@/lib/coreClient";
import { useEffect, useRef, useState } from "react";
import { MEETING_AUDIO_ACCEPT, normalizeAudioUploadFile } from "@/lib/meetingAudio";
import {
    MINUTES_TEMPLATES,
    templateHint,
    templateLabel,
    type MinutesTemplateId,
} from "@/components/meetings/meetingTemplates";
import {
    exportMinutesMarkdown,
    MinutesMarkdownPreview,
    printMinutes,
    SyncedTranscriptPanel,
    type TranscriptSegment,
} from "@/components/meetings/SyncedTranscriptPanel";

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

function pickRecorderMime(): { mime: string; ext: string } {
    const candidates: Array<{ mime: string; ext: string }> = [
        { mime: "audio/webm;codecs=opus", ext: "webm" },
        { mime: "audio/webm", ext: "webm" },
        { mime: "audio/mp4", ext: "m4a" },
        { mime: "audio/ogg;codecs=opus", ext: "ogg" },
    ];
    for (const c of candidates) {
        if (typeof MediaRecorder !== "undefined" && MediaRecorder.isTypeSupported(c.mime)) {
            return c;
        }
    }
    return { mime: "", ext: "webm" };
}

const MIN_RECORDING_BYTES = 1024;
const MAX_DESKTOP_AUDIO_BYTES = 240 * 1024 * 1024;

function notesKey(meetingId: string) {
    return `shinrai.meeting-notes.${meetingId}`;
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
    const [templateId, setTemplateId] = useState<MinutesTemplateId>("standard");
    const [notes, setNotes] = useState("");
    const recorder = useRef<MediaRecorder | null>(null);
    const chunks = useRef<Blob[]>([]);
    const timer = useRef<ReturnType<typeof setInterval> | null>(null);
    const fileInput = useRef<HTMLInputElement>(null);

    useEffect(() => {
        try {
            const saved = sessionStorage.getItem(notesKey(meetingId));
            if (saved) setNotes(saved);
        } catch {
            /* ignore */
        }
    }, [meetingId]);

    useEffect(() => {
        try {
            sessionStorage.setItem(notesKey(meetingId), notes);
        } catch {
            /* ignore */
        }
    }, [meetingId, notes]);

    useEffect(
        () => () => {
            if (timer.current) clearInterval(timer.current);
            recorder.current?.stream.getTracks().forEach((t) => t.stop());
        },
        [],
    );

    if (!session) return null;
    const opts = { token: session.token, product, locale };

    const recordings = files.filter(
        (f) => f.kind === "recording" && metaOf(f).meeting_id === meetingId,
    );
    const transcripts = files.filter(
        (f) => f.kind === "transcript" && metaOf(f).meeting_id === meetingId,
    );
    const primaryRecording = recordings[0];
    const primaryTranscript = transcripts[0];
    const primaryMeta = primaryTranscript ? metaOf(primaryTranscript) : {};
    const segments = (primaryMeta.segments as TranscriptSegment[] | undefined) ?? [];
    const speakers = (primaryMeta.speakers as string[] | undefined) ?? [];

    const upload = async (blob: Blob, filename: string) => {
        if (blob.size > MAX_DESKTOP_AUDIO_BYTES) {
            setUploadError(
                locale === "ja"
                    ? "音声ファイルが大きすぎます。240MB以下のm4a/mp3に圧縮してからアップロードしてください。"
                    : "Audio file is too large. Compress or export it as m4a/mp3 under 240 MB before uploading.",
            );
            return;
        }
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
        const { mime, ext } = pickRecorderMime();
        const rec = new MediaRecorder(stream, mime ? { mimeType: mime } : undefined);
        chunks.current = [];
        rec.ondataavailable = (e) => e.data.size > 0 && chunks.current.push(e.data);
        rec.onstop = () => {
            stream.getTracks().forEach((t) => t.stop());
            const blobType = mime || "audio/webm";
            const blob = new Blob(chunks.current, { type: blobType });
            if (blob.size < MIN_RECORDING_BYTES) {
                setUploadError(
                    locale === "ja"
                        ? "録音が短すぎます。もう少し長く録音してください。"
                        : "Recording too short — speak for at least a few seconds.",
                );
                return;
            }
            void upload(blob, `recording-${Date.now()}.${ext}`);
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
        if (!primaryTranscript || generating) return;
        setGenerating(true);
        setMinutesPreview(null);
        try {
            const { minutes_md } = await generateMeetingMinutes(
                opts,
                meetingId,
                meetingTitle,
                locale,
                { template: templateId, notes: notes.trim() || undefined },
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

    const selectedTemplate = MINUTES_TEMPLATES.find((t) => t.id === templateId) ?? MINUTES_TEMPLATES[0];

    return (
        <div className="space-y-4">
            <h3 className="font-display text-base font-semibold">{messages.recordings}</h3>

            <div className="rounded-lg border border-[var(--line)] bg-[var(--surface)] p-3">
                <label className="mb-1 block text-xs font-semibold uppercase tracking-wide text-[var(--color-muted)]">
                    {locale === "ja" ? "会議メモ" : "Meeting notes"}
                </label>
                <textarea
                    className="shinrai-field min-h-[5rem] w-full resize-y text-sm"
                    value={notes}
                    onChange={(e) => setNotes(e.target.value)}
                    placeholder={
                        locale === "ja"
                            ? "会議中にメモを取る…（議事録生成に含まれます）"
                            : "Take notes during the meeting… (included in minutes generation)"
                    }
                />
            </div>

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
            </div>

            {uploadError && (
                <p className="text-sm text-[var(--color-danger)]" role="alert">
                    {uploadError}
                </p>
            )}

            {recordings.map((r) => {
                const m = metaOf(r);
                const status = String(m.status ?? "");
                const failReason =
                    typeof m.reason === "string" && m.reason.trim() ? m.reason.trim() : null;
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
                    <div key={r.file_id} className="text-sm">
                        <p className="flex items-center gap-2">
                            <span className="min-w-0 truncate">{r.name}</span>
                            <span
                                className={`rounded-full px-2 py-0.5 text-xs ${status === "transcribing" ? "thinking-shimmer" : ""}`}
                                style={{
                                    color: tone,
                                    background: `color-mix(in srgb, ${tone} 12%, transparent)`,
                                }}
                            >
                                {label}
                            </span>
                        </p>
                        {status === "failed" && failReason && (
                            <p className="mt-0.5 text-xs text-[var(--color-danger)]">{failReason}</p>
                        )}
                    </div>
                );
            })}

            {transcripts.length > 0 && (
                <div className="flex flex-wrap items-end gap-3">
                    <label className="text-sm">
                        <span className="mb-1 block text-xs font-semibold uppercase tracking-wide text-[var(--color-muted)]">
                            {locale === "ja" ? "議事録テンプレート" : "Minutes template"}
                        </span>
                        <select
                            className="shinrai-field text-sm"
                            value={templateId}
                            onChange={(e) => setTemplateId(e.target.value as MinutesTemplateId)}
                        >
                            {MINUTES_TEMPLATES.map((t) => (
                                <option key={t.id} value={t.id}>
                                    {templateLabel(t, locale)}
                                </option>
                            ))}
                        </select>
                        <span className="mt-0.5 block text-xs text-[var(--color-muted)]">
                            {templateHint(selectedTemplate, locale)}
                        </span>
                    </label>
                    <button
                        type="button"
                        className="shinrai-btn shinrai-btn-primary"
                        disabled={generating}
                        onClick={() => void generateMinutes()}
                    >
                        {generating ? messages.generatingMinutes : messages.generateMinutes}
                    </button>
                </div>
            )}

            {minutesPreview && (
                <details
                    open
                    className="rounded-lg border border-[var(--line)] bg-[var(--surface-elevated)] p-3 text-sm"
                >
                    <summary className="cursor-pointer font-medium">{messages.minutesPreview}</summary>
                    <MinutesMarkdownPreview markdown={minutesPreview} />
                    <div className="mt-3 flex flex-wrap gap-2">
                        <button
                            type="button"
                            className="shinrai-btn shinrai-btn-ghost text-xs"
                            onClick={() => exportMinutesMarkdown(meetingTitle, minutesPreview)}
                        >
                            {locale === "ja" ? "Markdownを保存" : "Export Markdown"}
                        </button>
                        <button
                            type="button"
                            className="shinrai-btn shinrai-btn-ghost text-xs"
                            onClick={() => printMinutes(meetingTitle, minutesPreview)}
                        >
                            {locale === "ja" ? "PDFとして印刷" : "Print / PDF"}
                        </button>
                    </div>
                </details>
            )}

            {primaryTranscript && segments.length > 0 && (
                <details open className="rounded-lg border border-[var(--line)] p-3">
                    <summary className="cursor-pointer font-medium">{messages.transcript}</summary>
                    <SyncedTranscriptPanel
                        segments={segments}
                        speakers={speakers}
                        diarizationUnavailable={primaryMeta.diarization === "unavailable"}
                        language={String(primaryMeta.language ?? "?")}
                        durationS={
                            typeof primaryMeta.duration_s === "number"
                                ? primaryMeta.duration_s
                                : undefined
                        }
                        recordingFileId={primaryRecording?.file_id}
                        recordingName={primaryRecording?.name}
                        blobExt={
                            primaryRecording && typeof metaOf(primaryRecording).blob_ext === "string"
                                ? String(metaOf(primaryRecording).blob_ext)
                                : undefined
                        }
                    />
                </details>
            )}
        </div>
    );
}
