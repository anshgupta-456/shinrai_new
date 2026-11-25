"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { useApp } from "@/lib/app-context";
import { Input } from "@/components/ui";
import {
    RecordingPlayer,
    type RecordingPlayerHandle,
} from "@/components/meetings/RecordingPlayer";

export interface TranscriptSegment {
    start: number;
    end: number;
    text: string;
    speaker: string;
}

const SPEAKER_HUES = [210, 280, 150, 30, 340, 190, 90, 260];

function ts(sec: number): string {
    return `${Math.floor(sec / 60)}:${String(Math.floor(sec % 60)).padStart(2, "0")}`;
}

function speakerColor(speaker: string, order: string[]): string {
    const idx = Math.max(0, order.indexOf(speaker));
    return `hsl(${SPEAKER_HUES[idx % SPEAKER_HUES.length]} 70% 45%)`;
}

export interface SyncedTranscriptPanelProps {
    segments: TranscriptSegment[];
    speakers: string[];
    diarizationUnavailable?: boolean;
    language?: string;
    durationS?: number;
    recordingFileId?: string;
    recordingName?: string;
    blobExt?: string;
    initialLabels?: Record<string, string>;
    nameSuggestions?: string[];
    labelsResetKey?: string;
    onSpeakerOverrideCommit?: (overrides: Record<string, string>) => void;
}

/** Diarized transcript with seekable timestamps synced to audio playback. */
export function SyncedTranscriptPanel({
    segments,
    speakers,
    diarizationUnavailable,
    language,
    durationS,
    recordingFileId,
    recordingName,
    blobExt,
    initialLabels,
    nameSuggestions,
    labelsResetKey,
    onSpeakerOverrideCommit,
}: SyncedTranscriptPanelProps) {
    const { messages, locale } = useApp();
    const playerRef = useRef<RecordingPlayerHandle>(null);
    const [activeIndex, setActiveIndex] = useState(-1);
    const [query, setQuery] = useState("");
    const [speakerLabels, setSpeakerLabels] = useState<Record<string, string>>(initialLabels ?? {});
    const commitTimer = useRef<ReturnType<typeof setTimeout> | null>(null);
    const commitFn = useRef(onSpeakerOverrideCommit);
    commitFn.current = onSpeakerOverrideCommit;

    useEffect(() => {
        setSpeakerLabels(initialLabels ?? {});
        // Re-seed only when the transcript row changes, not on every parent render.
        // eslint-disable-next-line react-hooks/exhaustive-deps
    }, [labelsResetKey]);

    const scheduleCommit = (next: Record<string, string>) => {
        if (!commitFn.current) return;
        if (commitTimer.current) clearTimeout(commitTimer.current);
        commitTimer.current = setTimeout(() => {
            commitFn.current?.(next);
        }, 500);
    };

    useEffect(() => {
        return () => {
            if (commitTimer.current) clearTimeout(commitTimer.current);
        };
    }, []);

    const order = speakers.length ? speakers : [...new Set(segments.map((s) => s.speaker))];

    const displaySpeaker = (sp: string) => speakerLabels[sp] ?? sp;

    const filtered = useMemo(() => {
        const q = query.trim().toLowerCase();
        if (!q) return segments.map((s, i) => ({ s, i }));
        return segments
            .map((s, i) => ({ s, i }))
            .filter(({ s }) => {
                const hay = `${displaySpeaker(s.speaker)} ${s.text}`.toLowerCase();
                return hay.includes(q);
            });
    }, [segments, query, speakerLabels]);

    const onTimeUpdate = (t: number) => {
        const idx = segments.findIndex((s) => t >= s.start && t < s.end + 0.25);
        setActiveIndex(idx);
    };

    const seek = (seconds: number) => {
        playerRef.current?.seekTo(seconds);
        setActiveIndex(segments.findIndex((s) => s.start === seconds));
    };

    return (
        <div className="space-y-3 rounded-lg border border-[var(--line)] p-3 text-sm">
            {recordingFileId && blobExt && (
                <RecordingPlayer
                    ref={playerRef}
                    fileId={recordingFileId}
                    name={recordingName ?? "recording"}
                    blobExt={blobExt}
                    onTimeUpdate={onTimeUpdate}
                />
            )}

            <div className="flex flex-wrap items-center gap-2">
                <Input
                    label={locale === "ja" ? "トランスクリプト検索" : "Search transcript"}
                    isLabelHidden
                    value={query}
                    onChange={(v) => setQuery(v)}
                    placeholder={locale === "ja" ? "検索…" : "Search…"}
                    className="min-w-[12rem] flex-1"
                />
                <span className="text-xs text-[var(--color-muted)]">
                    {language ?? "?"}
                    {typeof durationS === "number" && ` · ${ts(durationS)}`}
                </span>
            </div>

            <div className="flex flex-wrap gap-1">
                {order.length > 0 && (
                    <p className="w-full text-[10px] text-[var(--color-muted)]">
                        {messages.mapSpeakersHint}
                    </p>
                )}
                {nameSuggestions && nameSuggestions.length > 0 && (
                    <datalist id="meeting-speaker-names">
                        {nameSuggestions.map((n) => (
                            <option key={n} value={n} />
                        ))}
                    </datalist>
                )}
                {order.map((sp) => (
                    <label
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
                        <span className="font-mono text-[10px] opacity-70">{sp}</span>
                        <input
                            className="min-w-[7rem] border-0 bg-transparent p-0 text-xs font-semibold outline-none"
                            value={speakerLabels[sp] ?? sp}
                            list={nameSuggestions && nameSuggestions.length > 0 ? "meeting-speaker-names" : undefined}
                            aria-label={locale === "ja" ? `${sp}の表示名` : `Display name for ${sp}`}
                            placeholder={messages.mapSpeakers}
                            onChange={(e) => {
                                const value = e.target.value;
                                const next = { ...speakerLabels, [sp]: value };
                                setSpeakerLabels(next);
                                scheduleCommit(next);
                            }}
                        />
                    </label>
                ))}
                {diarizationUnavailable && (
                    <span className="text-xs text-[var(--color-muted)]">
                        ({messages.diarizationUnavailable})
                    </span>
                )}
            </div>

            <div className="space-y-2.5 pr-1">
                {filtered.map(({ s, i }) => {
                    const prev = segments[i - 1];
                    const newSpeaker = !prev || prev.speaker !== s.speaker;
                    const active = i === activeIndex;
                    return (
                        <div
                            key={i}
                            className={`flex gap-2.5 rounded-md px-1 py-0.5 ${active ? "bg-[var(--accent)]/10 ring-1 ring-[var(--accent)]/30" : ""}`}
                        >
                            <button
                                type="button"
                                className="tabular mt-0.5 w-9 shrink-0 text-right text-[0.7rem] text-[var(--color-muted)] transition-colors duration-200 hover:bg-indigo-50 hover:text-[var(--accent)]"
                                onClick={() => seek(s.start)}
                                aria-label={locale === "ja" ? `${ts(s.start)}へ移動` : `Seek to ${ts(s.start)}`}
                            >
                                {newSpeaker ? ts(s.start) : ""}
                            </button>
                            <div className="min-w-0 flex-1">
                                {newSpeaker && (
                                    <span
                                        className="mb-0.5 block text-xs font-semibold"
                                        style={{ color: speakerColor(s.speaker, order) }}
                                    >
                                        {displaySpeaker(s.speaker)}
                                    </span>
                                )}
                                <p className="leading-relaxed">{s.text}</p>
                            </div>
                        </div>
                    );
                })}
            </div>
        </div>
    );
}

export function MinutesMarkdownPreview({ markdown }: { markdown: string }) {
    return (
        <div className="md-answer mt-3 text-sm leading-relaxed">
            <ReactMarkdown remarkPlugins={[remarkGfm]}>{markdown}</ReactMarkdown>
        </div>
    );
}

export function exportMinutesMarkdown(title: string, markdown: string) {
    const blob = new Blob([`# ${title}\n\n${markdown}`], { type: "text/markdown;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `${title.replace(/[^\w\u3040-\u30ff\u4e00-\u9faf-]+/g, "_") || "minutes"}.md`;
    a.click();
    URL.revokeObjectURL(url);
}

export function printMinutes(title: string, markdown: string) {
    // With "noopener" window.open returns null, so nothing was ever printed: open the blank page plainly and cut its link
    // back to this one before writing into it (text only — textContent, never HTML).
    const w = window.open("", "_blank", "width=800,height=900");
    if (!w) return;
    w.opener = null;
    const doc = w.document;
    doc.title = title;
    const style = doc.createElement("style");
    style.textContent =
        "body{font-family:system-ui,sans-serif;padding:2rem;line-height:1.6;max-width:48rem;margin:0 auto;}pre{white-space:pre-wrap;}";
    const h1 = doc.createElement("h1");
    h1.textContent = title;
    const pre = doc.createElement("pre");
    pre.textContent = markdown;
    doc.head.appendChild(style);
    doc.body.append(h1, pre);
    w.focus();
    w.print();
}
