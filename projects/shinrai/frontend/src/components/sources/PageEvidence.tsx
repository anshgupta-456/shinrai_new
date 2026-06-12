"use client";

/**
 * PageEvidence — the citation rectangle drawn over the ORIGINAL page (P9).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Fetches the rendered page PNG for the cited document and scales the bbox
 * (top-left PDF points — the coords.py law) onto the real pixels. Falls back
 * to the abstract BboxOverlay when no stored original exists (seeded KB docs).
 */
import { useApp } from "@/lib/app-context";
import { getFilePage, type PageImage } from "@/lib/coreClient";
import { useEffect, useRef, useState } from "react";
import { BboxOverlay } from "./BboxOverlay";

interface PageEvidenceProps {
    documentId: string;
    page: number;
    bbox: [number, number, number, number] | null;
}

export function PageEvidence({ documentId, page, bbox }: PageEvidenceProps) {
    const { session, product, messages } = useApp();
    const [img, setImg] = useState<PageImage | null>(null);
    const [failed, setFailed] = useState(false);
    const urlRef = useRef<string | null>(null);

    useEffect(() => {
        let cancelled = false;
        setImg(null);
        setFailed(false);
        if (!session) return;
        void getFilePage({ token: session.token, product }, documentId, page).then((r) => {
            if (cancelled || !r) {
                if (r) URL.revokeObjectURL(r.url);
                if (!cancelled) setFailed(true);
                return;
            }
            if (urlRef.current) URL.revokeObjectURL(urlRef.current);
            urlRef.current = r.url;
            setImg(r);
        });
        return () => {
            cancelled = true;
            if (urlRef.current) {
                URL.revokeObjectURL(urlRef.current);
                urlRef.current = null;
            }
        };
        // eslint-disable-next-line react-hooks/exhaustive-deps
    }, [documentId, page, session?.token, product]);

    if (failed) {
        // no stored original — abstract position preview (pre-P9 behavior)
        return bbox ? <BboxOverlay bbox={bbox} page={page} /> : null;
    }
    if (!img) {
        return (
            <div className="space-y-2 py-2" aria-hidden="true">
                <div className="shinrai-skeleton h-3 w-24" />
                <div className="shinrai-skeleton aspect-[3/4] w-full rounded-lg" />
            </div>
        );
    }

    const pct = (v: number, total: number) => `${(v / total) * 100}%`;

    return (
        <figure>
            <figcaption className="mb-1 text-xs text-[var(--color-muted)]">
                {messages.bboxOverlay} · p.{page}
            </figcaption>
            <div className="relative overflow-hidden rounded border border-[var(--line)]">
                {/* eslint-disable-next-line @next/next/no-img-element */}
                <img src={img.url} alt={`page ${page}`} className="block w-full" />
                {bbox && (
                    <div
                        className="absolute border-2 border-[var(--accent)] bg-[color-mix(in_srgb,var(--accent)_18%,transparent)]"
                        style={{
                            left: pct(bbox[0], img.widthPts),
                            top: pct(bbox[1], img.heightPts),
                            width: pct(Math.max(bbox[2] - bbox[0], 1), img.widthPts),
                            height: pct(Math.max(bbox[3] - bbox[1], 1), img.heightPts),
                        }}
                    />
                )}
            </div>
        </figure>
    );
}
