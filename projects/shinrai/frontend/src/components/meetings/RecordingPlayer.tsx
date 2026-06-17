"use client";

/**
 * RecordingPlayer — HTML5 playback for meeting recordings (all formats incl. QTA).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 */
import { useApp } from "@/lib/app-context";
import { getFileAudioUrl } from "@/lib/coreClient";
import { useEffect, useState } from "react";

export function RecordingPlayer({
    fileId,
    name,
    blobExt,
}: {
    fileId: string;
    name: string;
    blobExt?: string;
}) {
    const { session, product, messages } = useApp();
    const [src, setSrc] = useState<string | null>(null);
    const [failed, setFailed] = useState(false);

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
        return (
            <p className="text-xs text-[var(--color-muted)]">{messages.playbackUnavailable}</p>
        );
    }
    if (!src) {
        return <span className="shinrai-spinner text-xs" aria-hidden />;
    }
    return (
        <audio
            className="mt-1 w-full max-w-md"
            controls
            preload="metadata"
            src={src}
            aria-label={name}
        />
    );
}
