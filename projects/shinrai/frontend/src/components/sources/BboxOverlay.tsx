"use client";

import { useApp } from "@/lib/app-context";

interface BboxOverlayProps {
    bbox: [number, number, number, number];
    page: number;
}

/** Visual bbox overlay — canonical top-left PDF points scaled into a preview box. */
export function BboxOverlay({ bbox, page }: BboxOverlayProps) {
    const { messages } = useApp();
    const [x0, y0, x1, y1] = bbox;
    const width = Math.max(x1 - x0, 1);
    const height = Math.max(y1 - y0, 1);
    const pageW = 595;
    const pageH = 842;
    const scale = 180 / pageW;
    const left = x0 * scale;
    const top = y0 * scale;
    const w = width * scale;
    const h = height * scale;

    return (
        <div>
            <p className="mb-1 text-xs text-[var(--color-muted)]">
                {messages.bboxOverlay} · p.{page}
            </p>
            <div
                className="relative overflow-hidden rounded border border-[var(--line)] bg-[color-mix(in_srgb,var(--line)_30%,transparent)]"
                style={{ width: pageW * scale, height: pageH * scale }}
            >
                <div
                    className="absolute border-2 border-[var(--accent)] bg-[color-mix(in_srgb,var(--accent)_18%,transparent)]"
                    style={{ left, top, width: w, height: h }}
                />
            </div>
        </div>
    );
}
