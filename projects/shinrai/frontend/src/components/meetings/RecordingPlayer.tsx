"use client";

import { forwardRef, useEffect, useImperativeHandle, useRef, useState } from "react";
import { useApp } from "@/lib/app-context";
import { getFileAudioUrl } from "@/lib/coreClient";

export interface RecordingPlayerHandle {
    seekTo: (seconds: number) => void;
    getCurrentTime: () => number;
}

export const RecordingPlayer = forwardRef<
    RecordingPlayerHandle,
    {
        fileId: string;
        name: string;
        blobExt?: string;
        onTimeUpdate?: (currentTime: number) => void;
        /** Seconds to start from (a citation into the recording). Playback is never started by itself. */
        startAt?: number;
    }
>(function RecordingPlayer({ fileId, name, blobExt, onTimeUpdate, startAt }, ref) {
    const { session, product, messages } = useApp();
    const [src, setSrc] = useState<string | null>(null);
    const [failed, setFailed] = useState(false);
    const audioRef = useRef<HTMLAudioElement>(null);

    useImperativeHandle(ref, () => ({
        seekTo(seconds: number) {
            const el = audioRef.current;
            if (!el) return;
            el.currentTime = Math.max(0, seconds);
            void el.play().catch(() => undefined);
        },
        getCurrentTime() {
            return audioRef.current?.currentTime ?? 0;
        },
    }));

    useEffect(() => {
        if (!session || !blobExt) return;
        let revoked: string | null = null;
        let cancelled = false;
        void getFileAudioUrl({ token: session.token, product }, fileId).then((url) => {
            if (cancelled) {
                if (url) URL.revokeObjectURL(url);
                return;
            }
            if (!url) {
                setFailed(true);
                return;
            }
            revoked = url;
            setSrc(url);
        });
        return () => {
            cancelled = true;
            if (revoked) URL.revokeObjectURL(revoked);
        };
    }, [session, product, fileId, blobExt]);

    if (!blobExt) return null;
    if (failed) {
        return <p className="text-xs text-[var(--color-muted)]">{messages.playbackUnavailable}</p>;
    }
    if (!src) {
        return <span className="shinrai-spinner text-xs" aria-hidden />;
    }
    return (
        <audio
            ref={audioRef}
            className="mt-1 w-full max-w-md"
            controls
            preload="metadata"
            src={src}
            aria-label={name}
            onLoadedMetadata={() => {
                const el = audioRef.current;
                if (el && startAt && startAt > 0) el.currentTime = startAt;
            }}
            onTimeUpdate={() => onTimeUpdate?.(audioRef.current?.currentTime ?? 0)}
        />
    );
});
