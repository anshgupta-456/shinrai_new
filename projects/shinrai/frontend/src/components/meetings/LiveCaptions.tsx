"use client";

/**
 * LiveCaptions.tsx — the caption overlay + control for the meeting surface.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Renders ONE line per `segment_id`, so a growing utterance updates in place
 * rather than stacking. A partial is shown provisionally (dimmed); a final is
 * settled. When captioning degrades the banner says so WITHOUT implying the
 * meeting has ended — the meeting is unaffected.
 */
import { useCallback, useEffect, useRef, useState } from "react";
import { useApp } from "@/lib/app-context";
import {
    startCaptionSession,
    type CaptionSession,
    type CaptionStatus,
    type LiveCaption,
} from "@/lib/liveCaptions";

function ts(sec: number): string {
    return `${Math.floor(sec / 60)}:${String(Math.floor(sec % 60)).padStart(2, "0")}`;
}

export interface LiveCaptionsProps {
    meetingId: string;
    apiBase: string;
    token: string;
    product: string;
    locale?: "ja" | "en";
    /** Called once a segment settles, so the parent can refresh the transcript. */
    onFinal?: (caption: LiveCaption) => void;
}

const COPY = {
    en: {
        start: "Start captions",
        stop: "Stop captions",
        connecting: "Connecting…",
        degraded: "Captioning temporarily unavailable — the meeting continues.",
        error: "Captions stopped. The meeting and recording are unaffected.",
        micDenied: "Microphone permission is required for live captions.",
        empty: "Captions will appear here as people speak.",
        size: "Caption size",
        speaker: "Speaker",
    },
    ja: {
        start: "字幕を開始",
        stop: "字幕を停止",
        connecting: "接続中…",
        degraded: "字幕を一時的に利用できません。会議は続行しています。",
        error: "字幕を停止しました。会議と録音には影響ありません。",
        micDenied: "ライブ字幕にはマイクの許可が必要です。",
        empty: "発言があるとここに字幕が表示されます。",
        size: "文字サイズ",
        speaker: "話者",
    },
} as const;

export function LiveCaptions({
    meetingId,
    apiBase,
    token,
    product,
    locale = "en",
    onFinal,
}: LiveCaptionsProps) {
    const [captions, setCaptions] = useState<LiveCaption[]>([]);
    const [status, setStatus] = useState<CaptionStatus>("idle");
    const [note, setNote] = useState<string | null>(null);
    const [fontSize, setFontSize] = useState(18);
    const sessionRef = useRef<CaptionSession | null>(null);
    const scrollRef = useRef<HTMLDivElement | null>(null);
    const seenFinals = useRef<Set<string>>(new Set());
    const t = COPY[locale] ?? COPY.en;

    // Auto-scroll only the caption list, never the page.
    useEffect(() => {
        const el = scrollRef.current;
        if (el) el.scrollTop = el.scrollHeight;
    }, [captions]);

    useEffect(() => {
        if (!onFinal) return;
        for (const c of captions) {
            if (c.status === "final" && !seenFinals.current.has(c.segment_id)) {
                seenFinals.current.add(c.segment_id);
                onFinal(c);
            }
        }
    }, [captions, onFinal]);

    // A live session must not outlive the component.
    useEffect(
        () => () => {
            void sessionRef.current?.stop();
        },
        [],
    );

    const start = useCallback(async () => {
        setNote(null);
        try {
            sessionRef.current = await startCaptionSession({
                apiBase,
                token,
                product,
                meetingId,
                locale,
                onCaption: setCaptions,
                onStatus: (s, detail) => {
                    setStatus(s);
                    if (s === "degraded") setNote(t.degraded);
                    else if (s === "error") setNote(detail ? t.error : t.error);
                    else setNote(null);
                },
            });
        } catch (err) {
            // The only failure worth naming precisely: without a microphone there
            // is nothing to caption.
            setStatus("error");
            setNote(
                err instanceof DOMException && err.name === "NotAllowedError"
                    ? t.micDenied
                    : t.error,
            );
        }
    }, [apiBase, token, product, meetingId, locale, t]);

    const stop = useCallback(async () => {
        await sessionRef.current?.stop();
        sessionRef.current = null;
        setStatus("idle");
    }, []);

    const running = status !== "idle" && status !== "error";

    return (
        <section
            aria-label="Live captions"
            className="flex flex-col gap-3 rounded-lg border border-[var(--border)] bg-[var(--surface)] p-4"
        >
            <header className="flex flex-wrap items-center gap-3">
                <button
                    type="button"
                    onClick={running ? stop : start}
                    aria-pressed={running}
                    className="rounded-md border border-[var(--border)] px-3 py-1.5 text-sm font-medium hover:bg-[var(--surface-2)] focus-visible:outline focus-visible:outline-2 focus-visible:outline-[var(--accent)]"
                >
                    {running ? t.stop : t.start}
                </button>

                {status === "connecting" && (
                    <span className="text-sm text-[var(--muted)]">{t.connecting}</span>
                )}
                {status === "live" && (
                    <span className="flex items-center gap-1.5 text-sm text-[var(--muted)]">
                        <span
                            aria-hidden
                            className="inline-block h-2 w-2 rounded-full bg-emerald-500"
                        />
                        live
                    </span>
                )}

                <label className="ml-auto flex items-center gap-2 text-xs text-[var(--muted)]">
                    {t.size}
                    <input
                        type="range"
                        min={14}
                        max={28}
                        step={2}
                        value={fontSize}
                        onChange={(e) => setFontSize(Number(e.target.value))}
                        className="w-24"
                        aria-label={t.size}
                    />
                </label>
            </header>

            {note && (
                // Degradation is stated plainly and does NOT read as a meeting failure.
                <p
                    role="status"
                    className="rounded-md border border-amber-500/40 bg-amber-500/10 px-3 py-2 text-sm"
                >
                    {note}
                </p>
            )}

            <div
                ref={scrollRef}
                className="max-h-64 overflow-y-auto rounded-md bg-[var(--surface-2)] p-3"
                style={{ fontSize }}
                aria-live="polite"
                aria-atomic="false"
            >
                {captions.length === 0 ? (
                    <p className="text-sm text-[var(--muted)]">{t.empty}</p>
                ) : (
                    <ul className="flex flex-col gap-2">
                        {captions.map((c) => (
                            <li
                                key={c.segment_id}
                                // A partial is provisional — shown, but visibly unsettled.
                                className={c.status === "partial" ? "opacity-70" : undefined}
                            >
                                <span className="mr-2 font-mono text-xs text-[var(--muted)]">
                                    {ts(c.start_time)}
                                </span>
                                <span className="mr-2 text-sm font-medium">
                                    {c.speaker
                                        ? locale === "ja"
                                            ? `${c.speaker} が話しています`
                                            : `${c.speaker} is saying`
                                        : `${t.speaker}:`}
                                </span>
                                <span>{c.text}</span>
                            </li>
                        ))}
                    </ul>
                )}
            </div>
        </section>
    );
}

export default LiveCaptions;
