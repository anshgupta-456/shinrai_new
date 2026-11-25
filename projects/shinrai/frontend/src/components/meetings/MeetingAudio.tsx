/**
 * MeetingAudio — record/upload → ASR → synced transcript → hybrid minutes.
 */
import { useApp } from "@/lib/app-context";
import {
    generateMeetingMinutes,
    getMeetingTranscript,
    patchMeetingSpeakers,
    uploadMeetingAudio,
    type FileRow,
} from "@/lib/coreClient";
import { fullTranscriptFor, minutesDraftErrorMessage, transcriptPartialNote } from "@/components/meetings/meetingsHelpers";
import { forwardRef, useCallback, useEffect, useImperativeHandle, useMemo, useRef, useState, type ReactNode } from "react";
import { MeetingsContentScroller, MeetingsRecordingLive, MEETINGS_BTN_GHOST, MEETINGS_BTN_GHOST_SM, MEETINGS_BTN_PRIMARY, MEETINGS_CARD_HOVER } from "@/components/meetings/meetings-ui";
import { MEETING_AUDIO_ACCEPT, normalizeAudioUploadFile } from "@/lib/meetingAudio";
import { CaptureError, openMeetCapture, type MeetCapture } from "@/lib/meetingCapture";
import { meetRecordPlan } from "@/lib/recorderExtension";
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

function speakerLabelsFromMeta(meta: Record<string, unknown>): Record<string, string> {
    const raw = meta.speaker_overrides;
    if (!raw || typeof raw !== "object" || Array.isArray(raw)) return {};
    const out: Record<string, string> = {};
    for (const [id, value] of Object.entries(raw as Record<string, unknown>)) {
        if (!value || typeof value !== "object" || Array.isArray(value)) continue;
        const name = (value as { display_name?: unknown }).display_name;
        if (typeof name === "string" && name.trim()) out[id] = name.trim();
    }
    return out;
}

function speakerNameSuggestions(attendees: string[]): string[] {
    const seen = new Set<string>();
    const out: string[] = [];
    for (const raw of attendees) {
        const trimmed = raw.trim();
        if (!trimmed) continue;
        const n = trimmed.includes("@") ? (trimmed.split("@")[0] ?? "").trim() : trimmed;
        const key = n.toLowerCase();
        if (!n || seen.has(key)) continue;
        seen.add(key);
        out.push(n);
    }
    return out.slice(0, 24);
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

export type MeetingRecordingState = {
    active: boolean;
    paused: boolean;
    elapsedSec: number;
};

export type MeetingAudioHandle = {
    startRecording: () => Promise<void>;
    openUpload: () => void;
    stopRecording: () => void;
    pauseRecording: () => void;
    resumeRecording: () => void;
};

export type MeetingAudioPendingAction = "record" | "upload";

/** What "Record this Meet" through the extension answered (useRecorderExtension.recordMeet). */
export type RecordMeetAnswer = { ok: true; recordingNow: boolean; meetOpen: boolean } | { ok: false; reason: string };

export const MeetingAudio = forwardRef<
    MeetingAudioHandle,
    {
        meetingId: string;
        meetingTitle: string;
        /** The meeting's Google Meet link, when it has one. */
        meetUrl?: string;
        /** The Meet-recorder extension: installed (null = still checking) and paired. */
        extension?: { installed: boolean | null; paired: boolean };
        /** Record this meeting's Meet through the extension (no dialog). */
        onRecordMeetWithExtension?: () => Promise<RecordMeetAnswer>;
        files: FileRow[];
        attendees?: string[];
        onChanged: () => void | Promise<void>;
        onRecordingChange?: (active: boolean) => void;
        onRecordingStateChange?: (state: MeetingRecordingState) => void;
        pendingAction?: MeetingAudioPendingAction | null;
        onPendingActionHandled?: () => void;
        suppressLiveBanner?: boolean;
        extraScrollContent?: ReactNode;
        scrollLabel?: string;
    }
>(function MeetingAudio(
    {
        meetingId,
        meetingTitle,
        meetUrl,
        extension,
        onRecordMeetWithExtension,
        files,
        attendees,
        onChanged,
        onRecordingChange,
        onRecordingStateChange,
        pendingAction,
        onPendingActionHandled,
        suppressLiveBanner,
        extraScrollContent,
        scrollLabel,
    },
    ref,
) {
    const { session, product, locale, messages } = useApp();
    const [recording, setRecording] = useState(false);
    const [paused, setPaused] = useState(false);
    const [elapsed, setElapsed] = useState(0);
    const [uploading, setUploading] = useState(false);
    const [uploadError, setUploadError] = useState<string | null>(null);
    const [uploadSuccess, setUploadSuccess] = useState<string | null>(null);
    const [generating, setGenerating] = useState(false);
    const [minutesError, setMinutesError] = useState<string | null>(null);
    const [minutesPreview, setMinutesPreview] = useState<string | null>(null);
    const [templateId, setTemplateId] = useState<MinutesTemplateId>("standard");
    const [notes, setNotes] = useState("");
    const [optimisticRecordings, setOptimisticRecordings] = useState<FileRow[]>([]);
    const recorder = useRef<MediaRecorder | null>(null);
    const chunks = useRef<Blob[]>([]);
    const timer = useRef<ReturnType<typeof setInterval> | null>(null);
    const meetCapture = useRef<MeetCapture | null>(null);
    // The browser's tab-share capture failed (no extension): say why, with the one click that tries again.
    const [meetPrompt, setMeetPrompt] = useState(false);
    // What the extension said about "Record this Meet".
    const [extensionNote, setExtensionNote] = useState<{ tone: "ok" | "warn"; text: string } | null>(null);
    const [extensionBusy, setExtensionBusy] = useState(false);
    const recordPlan = meetRecordPlan({ installed: extension?.installed ?? null, url: meetUrl ?? "" });
    const fileInput = useRef<HTMLInputElement>(null);
    const onRecordingStateChangeRef = useRef(onRecordingStateChange);
    onRecordingStateChangeRef.current = onRecordingStateChange;

    useEffect(() => {
        onRecordingStateChangeRef.current?.({ active: recording, paused, elapsedSec: elapsed });
    }, [recording, paused, elapsed]);

    useEffect(() => {
        onRecordingChange?.(recording);
    }, [recording, onRecordingChange]);

    const onChangedRef = useRef(onChanged);
    onChangedRef.current = onChanged;

    const recordings = useMemo(() => {
        const fromApi = files.filter(
            (f) => f.kind === "recording" && metaOf(f).meeting_id === meetingId,
        );
        const ids = new Set(fromApi.map((r) => r.file_id));
        const pending = optimisticRecordings.filter(
            (r) => r.kind === "recording" && metaOf(r).meeting_id === meetingId && !ids.has(r.file_id),
        );
        return [...pending, ...fromApi];
    }, [files, optimisticRecordings, meetingId]);

    const transcripts = useMemo(
        () => files.filter((f) => f.kind === "transcript" && metaOf(f).meeting_id === meetingId && metaOf(f).superseded !== true),
        [files, meetingId],
    );

    const isTranscribing = recordings.some((r) => metaOf(r).status === "transcribing");

    // The files row keeps only a transcript's first segments (BE meetingTranscript.ts, for a fast list): a longer one is
    // read whole from the transcript route, so the panel no longer stops silently at the 80th line.
    const [fullSegments, setFullSegments] = useState<{ fileId: string; segments: TranscriptSegment[] } | null>(null);
    const firstTranscriptId = transcripts[0]?.file_id ?? null;
    const firstTranscriptMeta = transcripts[0] ? metaOf(transcripts[0]) : {};
    // The row's preview, parsed once per change of the row (not on every poll).
    const firstTranscriptRaw = transcripts[0]?.meta ?? "";
    const previewSegments = useMemo((): TranscriptSegment[] => {
        try {
            const segs = (JSON.parse(firstTranscriptRaw || "{}") as { segments?: unknown }).segments;
            return Array.isArray(segs) ? (segs as TranscriptSegment[]) : [];
        } catch {
            return [];
        }
    }, [firstTranscriptRaw]);
    const previewCount = previewSegments.length;
    const totalCount =
        typeof firstTranscriptMeta.segment_count === "number" ? firstTranscriptMeta.segment_count : previewCount;
    const fullFileId = fullSegments?.fileId ?? null;
    useEffect(() => {
        if (!session || !firstTranscriptId || totalCount <= previewCount || fullFileId === firstTranscriptId) return;
        let cancelled = false;
        void getMeetingTranscript({ token: session.token, product, locale }, meetingId)
            .then((t) => {
                // Only the transcript this row previews (meetingsHelpers.fullTranscriptFor).
                const full = fullTranscriptFor(previewSegments, t.segments);
                if (!cancelled && full) setFullSegments({ fileId: firstTranscriptId, segments: full });
            })
            .catch(() => undefined);
        return () => {
            cancelled = true;
        };
    }, [session, product, locale, meetingId, firstTranscriptId, totalCount, previewCount, previewSegments, fullFileId]);

    useEffect(() => {
        setOptimisticRecordings((prev) =>
            prev.filter((row) => !files.some((f) => f.file_id === row.file_id)),
        );
    }, [files]);

    useEffect(() => {
        setUploadError(null);
        setUploadSuccess(null);
        setMinutesError(null);
        setMinutesPreview(null);
        setExtensionNote(null);
        setMeetPrompt(false);
    }, [meetingId]);

    useEffect(() => {
        if (!isTranscribing) return;
        void Promise.resolve(onChangedRef.current());
        const t = setInterval(() => void Promise.resolve(onChangedRef.current()), 2500);
        return () => clearInterval(t);
    }, [isTranscribing]);

    useEffect(() => {
        if (!isTranscribing && uploadSuccess) {
            setUploadSuccess(null);
        }
    }, [isTranscribing, uploadSuccess]);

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
            meetCapture.current?.dispose();
        },
        [],
    );

    const syncFiles = useCallback(async () => {
        await Promise.resolve(onChangedRef.current());
    }, []);

    const upload = useCallback(
        async (blob: Blob, filename: string) => {
            if (!session) return;
            const opts = { token: session.token, product, locale };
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
            setMinutesError(null);
            setUploadError(null);
            setUploadSuccess(null);
            try {
                const row = await uploadMeetingAudio(opts, meetingId, blob, filename, locale);
                setOptimisticRecordings((prev) => [
                    row,
                    ...prev.filter((p) => p.file_id !== row.file_id),
                ]);
                setUploadSuccess(row.name || row.file_id);
                await syncFiles();
            } catch (err) {
                const msg = err instanceof Error ? err.message : messages.uploadAudioFailed;
                setUploadError(msg === "unsupported_format" ? messages.unsupportedAudioFormat : msg);
            } finally {
                setUploading(false);
            }
        },
        [session, product, locale, meetingId, messages.uploadAudioFailed, messages.unsupportedAudioFormat, syncFiles],
    );

    /** Record `stream` until stopped, then upload it. `release` frees whatever else the stream depended on. */
    const beginRecording = useCallback(
        (stream: MediaStream, release?: () => void) => {
            const { mime, ext } = pickRecorderMime();
            const rec = new MediaRecorder(stream, mime ? { mimeType: mime } : undefined);
            chunks.current = [];
            rec.ondataavailable = (e) => e.data.size > 0 && chunks.current.push(e.data);
            rec.onstop = () => {
                stream.getTracks().forEach((t) => t.stop());
                release?.();
                meetCapture.current = null;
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
            setPaused(false);
            setRecording(true);
            timer.current = setInterval(() => setElapsed((e) => e + 1), 1000);
        },
        [locale, upload],
    );

    const startRecording = useCallback(async () => {
        if (!session || recording) return;
        try {
            const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
            beginRecording(stream);
        } catch {
            setUploadError(
                locale === "ja"
                    ? "マイクへのアクセスが拒否されました。"
                    : "Microphone access was denied.",
            );
        }
    }, [session, locale, recording, beginRecording]);

    const stopRecordingRef = useRef<() => void>(() => undefined);

    /** A Google Meet in another tab: the tab's audio (the other people) mixed with the microphone (this person). */
    const startMeetRecording = useCallback(async () => {
        if (!session || recording) return;
        setUploadError(null);
        setMeetPrompt(false);
        try {
            const Ctx =
                window.AudioContext ??
                (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext;
            const cap = await openMeetCapture({
                mediaDevices: navigator.mediaDevices as never,
                AudioContext: Ctx as never,
            });
            meetCapture.current = cap;
            cap.onTabEnded(() => stopRecordingRef.current());
            beginRecording(cap.stream as unknown as MediaStream, cap.dispose);
            if (!cap.micIncluded) {
                setUploadError(
                    locale === "ja"
                        ? "マイクが使えないため、Meetタブの音声（相手の声）のみ録音します。"
                        : "Microphone unavailable — recording the Meet tab's audio (the other participants) only.",
                );
            }
        } catch (err) {
            const code = err instanceof CaptureError ? err.code : "failed";
            const ja: Record<string, string> = {
                unsupported: "このブラウザはタブ音声の録音に対応していません。Chrome または Edge をお使いください。",
                denied: "タブの共有が許可されませんでした。",
                no_tab_audio: "タブの音声が共有されていません。共有ダイアログで Meet のタブを選び、「タブの音声も共有」にチェックを入れてください。",
                failed: "Meetの録音を開始できませんでした。",
            };
            const en: Record<string, string> = {
                unsupported: "This browser cannot capture tab audio. Use Chrome or Edge.",
                denied: "Tab sharing was not allowed.",
                no_tab_audio: "No tab audio was shared. In the share dialog pick the Meet tab and tick “Also share tab audio”.",
                failed: "Could not start recording the Meet.",
            };
            setUploadError((locale === "ja" ? ja : en)[code] ?? en.failed!);
            setMeetPrompt(true);
        }
    }, [session, locale, recording, beginRecording]);

    /**
     * "Record this Meet" with the extension: it records inside the Meet tab (the other participants and this person), with
     * no screen-share dialog — now when the Meet is open and the person is in the call, or as soon as they join.
     */
    const recordMeetWithExtension = useCallback(async () => {
        if (!onRecordMeetWithExtension || extensionBusy) return;
        setExtensionBusy(true);
        setExtensionNote(null);
        try {
            const r = await onRecordMeetWithExtension();
            const ja = locale === "ja";
            if (r.ok && r.recordingNow) {
                setExtensionNote({
                    tone: "ok",
                    text: ja
                        ? "Meet タブで録音を開始しました（赤い「SHINRAI が録音中」バーが表示されます）。終了すると自動で文字起こしされます。"
                        : "Recording started in your Meet tab (look for the red “Recording by SHINRAI” bar). It is transcribed by itself when the meeting ends.",
                });
            } else if (r.ok) {
                setExtensionNote({
                    tone: "ok",
                    text: r.meetOpen
                        ? ja
                            ? "Meet タブで通話に参加すると録音が始まります（ページ上の「録音する」を一度押すよう求められる場合があります）。"
                            : "Recording starts in the Meet tab once you are in the call (it may ask you to press “Record” on that page once)."
                        : ja
                          ? "「Google Meet に参加」で Meet を開いて通話に参加すると、自動で録音が始まります。"
                          : "Open the Meet with “Join Google Meet” and join the call: recording starts by itself.",
                });
            } else {
                setExtensionNote({
                    tone: "warn",
                    text:
                        r.reason === "not_paired" || r.reason === "origin_not_allowed"
                            ? ja
                                ? "Meet レコーダーを SHINRAI に接続できませんでした（下の「Meet レコーダー」をご確認ください）。"
                                : "Could not connect the Meet recorder to SHINRAI (see “Meet recorder” below)."
                            : ja
                              ? `Meet の録音を開始できませんでした（${r.reason}）。`
                              : `Could not start recording the Meet (${r.reason}).`,
                });
            }
        } finally {
            setExtensionBusy(false);
        }
    }, [onRecordMeetWithExtension, extensionBusy, locale]);

    const stopRecording = useCallback(() => {
        if (!recorder.current && !recording) return;
        recorder.current?.stop();
        if (timer.current) clearInterval(timer.current);
        setRecording(false);
        setPaused(false);
    }, [recording]);

    stopRecordingRef.current = stopRecording;

    const pauseRecording = useCallback(() => {
        const rec = recorder.current;
        if (rec && rec.state === "recording" && typeof rec.pause === "function") {
            rec.pause();
            setPaused(true);
            if (timer.current) clearInterval(timer.current);
        }
    }, []);

    const resumeRecording = useCallback(() => {
        const rec = recorder.current;
        if (rec && rec.state === "paused" && typeof rec.resume === "function") {
            rec.resume();
            setPaused(false);
            timer.current = setInterval(() => setElapsed((e) => e + 1), 1000);
        }
    }, []);

    const openUpload = useCallback(() => {
        fileInput.current?.click();
    }, []);

    useImperativeHandle(
        ref,
        () => ({
            startRecording,
            openUpload,
            stopRecording,
            pauseRecording,
            resumeRecording,
        }),
        [startRecording, openUpload, stopRecording, pauseRecording, resumeRecording],
    );

    useEffect(() => {
        if (!pendingAction) return;
        if (pendingAction === "record") {
            void startRecording();
        } else if (pendingAction === "upload") {
            openUpload();
        }
        onPendingActionHandled?.();
    }, [pendingAction, startRecording, openUpload, onPendingActionHandled]);

    if (!session) return null;
    const opts = { token: session.token, product, locale };

    const primaryRecording = recordings[0];
    const primaryTranscript = transcripts[0];
    const primaryMeta = primaryTranscript ? metaOf(primaryTranscript) : {};
    const segments =
        fullSegments && fullSegments.fileId === primaryTranscript?.file_id
            ? fullSegments.segments
            : ((primaryMeta.segments as TranscriptSegment[] | undefined) ?? []);
    // Says so when the whole transcript could not be read: "Showing 80 of 312 segments".
    const partialNote = transcriptPartialNote(
        segments.length,
        typeof primaryMeta.segment_count === "number" ? primaryMeta.segment_count : segments.length,
        locale,
    );
    const speakers = (primaryMeta.speakers as string[] | undefined) ?? [];
    const speakerLabels = speakerLabelsFromMeta(primaryMeta);
    const nameSuggestions = speakerNameSuggestions(attendees ?? []);

    const commitSpeakerOverrides = (overrides: Record<string, string>) => {
        void patchMeetingSpeakers(opts, meetingId, overrides)
            .then(() => onChanged())
            .catch(() => undefined);
    };

    const generateMinutes = async () => {
        if (!primaryTranscript || generating) return;
        setGenerating(true);
        setMinutesPreview(null);
        setMinutesError(null);
        try {
            const { minutes_md, draft_id, draft_error } = await generateMeetingMinutes(
                opts,
                meetingId,
                meetingTitle,
                locale,
                { template: templateId, notes: notes.trim() || undefined },
            );
            setMinutesPreview(minutes_md);
            // The server minted the approval draft for exactly these minutes; it waits in Approvals. The minutes are
            // never handed to the Assistant as a chat message (they carry what the meeting's participants said).
            if (!draft_id) setMinutesError(minutesDraftErrorMessage(draft_error, locale));
            await syncFiles();
        } catch (err) {
            const msg = err instanceof Error ? err.message : messages.generatingMinutes;
            setMinutesError(msg);
        } finally {
            setGenerating(false);
        }
    };

    const selectedTemplate = MINUTES_TEMPLATES.find((t) => t.id === templateId) ?? MINUTES_TEMPLATES[0];

    const hasScrollContent =
        uploading ||
        recordings.length > 0 ||
        transcripts.length > 0 ||
        Boolean(minutesPreview) ||
        Boolean(extraScrollContent);

    return (
        <div className="space-y-3">
            <h3 className="font-display text-sm font-semibold text-slate-900">{messages.recordings}</h3>

            {!suppressLiveBanner && (
                <MeetingsRecordingLive
                    recording={recording}
                    paused={paused}
                    elapsed={ts(elapsed)}
                    onStop={stopRecording}
                    onPause={pauseRecording}
                    onResume={resumeRecording}
                    stopLabel={messages.stopRecording}
                    pauseLabel={locale === "ja" ? "一時停止" : "Pause"}
                    resumeLabel={locale === "ja" ? "再開" : "Resume"}
                    liveLabel={locale === "ja" ? "録音中" : "Recording"}
                    meetingTitle={meetingTitle}
                />
            )}

            <div className={`rounded-lg border border-slate-200 bg-slate-50/50 p-2.5 ${MEETINGS_CARD_HOVER}`}>
                <label className="mb-1 block text-[10px] font-semibold uppercase tracking-wide text-[var(--color-muted)]">
                    {locale === "ja" ? "会議メモ" : "Meeting notes"}
                </label>
                <textarea
                    className="shinrai-field min-h-[4rem] w-full resize-y text-sm"
                    value={notes}
                    onChange={(e) => setNotes(e.target.value)}
                    placeholder={
                        locale === "ja"
                            ? "会議中にメモを取る…（議事録生成に含まれます）"
                            : "Take notes during the meeting… (included in minutes generation)"
                    }
                />
            </div>

            {meetPrompt && !recording && recordPlan === "screen_share" && (
                <div
                    className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-amber-300 bg-amber-50 p-2.5 text-sm text-amber-900"
                    role="status"
                >
                    <span>
                        {locale === "ja"
                            ? "Meet はまだ録音されていません。もう一度試すか、「SHINRAI Meet recorder」拡張機能を追加すると共有ダイアログなしで録音できます。"
                            : "The Meet is NOT being recorded. Try again, or add the “SHINRAI Meet recorder” extension to record without the share dialog."}
                    </span>
                    <button type="button" className={MEETINGS_BTN_PRIMARY} onClick={() => void startMeetRecording()}>
                        ● {locale === "ja" ? "もう一度" : "Try again"}
                    </button>
                </div>
            )}

            {extensionNote && (
                <p
                    className={`rounded-lg border p-2.5 text-sm ${extensionNote.tone === "ok" ? "border-emerald-200 bg-emerald-50 text-emerald-900" : "border-amber-300 bg-amber-50 text-amber-900"}`}
                    role="status"
                >
                    {extensionNote.text}
                </p>
            )}

            <div className="flex flex-wrap items-center gap-2">
                {!recording && (
                    <button
                        type="button"
                        className={MEETINGS_BTN_PRIMARY}
                        disabled={uploading}
                        onClick={() => void startRecording()}
                    >
                        ● {messages.record}
                    </button>
                )}
                {!recording && recordPlan === "extension" && (
                    <button
                        type="button"
                        className={MEETINGS_BTN_GHOST}
                        disabled={uploading || extensionBusy}
                        title={
                            locale === "ja"
                                ? "Meet レコーダー拡張機能が Meet タブで録音します（相手の声とあなたの声）。共有ダイアログは表示されません。"
                                : "The Meet recorder extension records in the Meet tab (the other participants and you). No share dialog."
                        }
                        onClick={() => void recordMeetWithExtension()}
                    >
                        ● {locale === "ja" ? "この Meet を録音" : "Record this Meet"}
                    </button>
                )}
                {!recording && recordPlan === "screen_share" && extension?.installed === false && (
                    // Only without the extension, and only on this explicit click: the browser's tab-share dialog.
                    <button
                        type="button"
                        className={MEETINGS_BTN_GHOST}
                        disabled={uploading}
                        title={
                            locale === "ja"
                                ? "ブラウザの共有ダイアログで Meet のタブを選び「タブの音声も共有」にチェックします。拡張機能「SHINRAI Meet recorder」を追加するとダイアログなしで録音できます。"
                                : "Opens the browser's share dialog: pick the Meet tab and tick “Also share tab audio”. Add the “SHINRAI Meet recorder” extension to record without it."
                        }
                        onClick={() => void startMeetRecording()}
                    >
                        ● {locale === "ja" ? "Meetを録音（画面共有）" : "Record Meet (screen share)"}
                    </button>
                )}
                <button
                    type="button"
                    className={MEETINGS_BTN_GHOST}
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

            {uploadSuccess && !uploadError && (
                <p className="text-xs text-emerald-700" role="status">
                    {locale === "ja"
                        ? `アップロード完了 — ${uploadSuccess}（文字起こし中…）`
                        : `Uploaded — ${uploadSuccess} (transcribing…)`}
                </p>
            )}

            {minutesError && (
                <p className="text-sm text-[var(--color-danger)]" role="alert">
                    {minutesError}
                </p>
            )}

            {hasScrollContent ? (
                <MeetingsContentScroller
                    label={
                        scrollLabel ??
                        (locale === "ja" ? "録音・文字起こし・議事録" : "Recordings, transcript, and minutes")
                    }
                >
                    {uploading && (
                        <p className="flex items-center gap-2 text-xs text-slate-500">
                            <span className="shinrai-spinner" aria-hidden />
                            {locale === "ja" ? "サーバーへアップロード中…" : "Uploading to server…"}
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
                            <div
                                key={r.file_id}
                                className={`rounded-lg border border-slate-200/80 bg-white p-2.5 text-sm ${MEETINGS_CARD_HOVER}`}
                            >
                                <p className="flex items-center gap-2">
                                    <span className="min-w-0 truncate font-medium">{r.name}</span>
                                    <span
                                        className={`shrink-0 rounded-full px-2 py-0.5 text-[10px] ${status === "transcribing" ? "thinking-shimmer" : ""}`}
                                        style={{
                                            color: tone,
                                            background: `color-mix(in srgb, ${tone} 12%, transparent)`,
                                        }}
                                    >
                                        {label}
                                    </span>
                                </p>
                                <p className="mt-0.5 text-[10px] text-slate-400">ID: {r.file_id}</p>
                                {status === "failed" && failReason && (
                                    <p className="mt-0.5 text-xs text-[var(--color-danger)]">{failReason}</p>
                                )}
                            </div>
                        );
                    })}

                    {transcripts.length > 0 && (
                        <div
                            className={`flex flex-wrap items-end gap-2 rounded-lg border border-slate-200/80 bg-white p-2.5 ${MEETINGS_CARD_HOVER}`}
                        >
                            <label className="text-sm">
                                <span className="mb-1 block text-[10px] font-semibold uppercase tracking-wide text-[var(--color-muted)]">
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
                                <span className="mt-0.5 block text-[10px] text-[var(--color-muted)]">
                                    {templateHint(selectedTemplate, locale)}
                                </span>
                            </label>
                            <button
                                type="button"
                                className={`${MEETINGS_BTN_PRIMARY} text-xs`}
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
                            className={`rounded-lg border border-[var(--line)] bg-[var(--surface-elevated)] p-2.5 text-sm ${MEETINGS_CARD_HOVER}`}
                        >
                            <summary className="cursor-pointer text-sm font-medium">{messages.minutesPreview}</summary>
                            <MinutesMarkdownPreview markdown={minutesPreview} />
                            <div className="mt-2 flex flex-wrap gap-2">
                                <button
                                    type="button"
                                    className={MEETINGS_BTN_GHOST_SM}
                                    onClick={() => exportMinutesMarkdown(meetingTitle, minutesPreview)}
                                >
                                    {locale === "ja" ? "Markdownを保存" : "Export Markdown"}
                                </button>
                                <button
                                    type="button"
                                    className={MEETINGS_BTN_GHOST_SM}
                                    onClick={() => printMinutes(meetingTitle, minutesPreview)}
                                >
                                    {locale === "ja" ? "PDFとして印刷" : "Print / PDF"}
                                </button>
                            </div>
                        </details>
                    )}

                    {primaryTranscript && segments.length > 0 && (
                        <details
                            open
                            className={`rounded-lg border border-[var(--line)] p-2.5 ${MEETINGS_CARD_HOVER}`}
                        >
                            <summary className="cursor-pointer text-sm font-medium">{messages.transcript}</summary>
                            {partialNote && (
                                <p className="mt-1 text-[10px] text-[var(--color-muted)]" role="status">
                                    {partialNote}
                                </p>
                            )}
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
                                    primaryRecording &&
                                    typeof metaOf(primaryRecording).blob_ext === "string"
                                        ? String(metaOf(primaryRecording).blob_ext)
                                        : undefined
                                }
                                initialLabels={speakerLabels}
                                nameSuggestions={nameSuggestions}
                                labelsResetKey={primaryTranscript.file_id}
                                onSpeakerOverrideCommit={commitSpeakerOverrides}
                            />
                        </details>
                    )}

                    {extraScrollContent}
                </MeetingsContentScroller>
            ) : (
                <p className="text-xs text-slate-500">
                    {locale === "ja"
                        ? "録音または音声をアップロードすると、ここにファイルが表示されます。"
                        : "Record or upload audio — files will appear here without expanding the page."}
                </p>
            )}
        </div>
    );
});
