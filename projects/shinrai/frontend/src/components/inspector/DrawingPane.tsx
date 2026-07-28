"use client";

/* INSPECTOR:FILE — temporary developer surface. Remove with ops/remove-inspector.sh.
 *
 * The original drawing, with zoom and pan. Stays visible while you click through
 * stages, because "what did the pipeline understand" is unanswerable without the
 * thing it was reading.
 *
 * NO OVERLAYS. SketchIR declares a page-normalized `bbox` on entities, features
 * and dimensions, but the pipeline does not populate it — verified empty across
 * every element of every recorded run. Drawing empty rectangles would imply a
 * precision the data does not have, so the overlay layer is deliberately absent
 * until the deterministic extractors publish anchors. TRUST law also forbids
 * sourcing them from the VLM.
 */
import { useCallback, useEffect, useRef, useState } from "react";

import { fetchFactoryJobSource, type ApiOptions } from "@/lib/coreClient";
import styles from "./Inspector.module.css";

export function DrawingPane({ opts, jobId }: { opts: ApiOptions | null; jobId: string }) {
    const [src, setSrc] = useState<string | null>(null);
    const [err, setErr] = useState<string | null>(null);
    const [scale, setScale] = useState(1);
    const [offset, setOffset] = useState({ x: 0, y: 0 });
    const drag = useRef<{ x: number; y: number } | null>(null);
    const objectUrl = useRef<string | null>(null);

    const load = useCallback(async () => {
        if (!opts || !jobId) return;
        try {
            const blob = await fetchFactoryJobSource(opts, jobId);
            if (objectUrl.current) URL.revokeObjectURL(objectUrl.current);
            objectUrl.current = URL.createObjectURL(blob);
            setSrc(objectUrl.current);
            setErr(null);
        } catch {
            setSrc(null);
            setErr("source drawing unavailable for this job");
        }
    }, [opts, jobId]);

    useEffect(() => { void load(); }, [load]);
    useEffect(() => () => { if (objectUrl.current) URL.revokeObjectURL(objectUrl.current); }, []);

    // Reset the view whenever the drawing changes — carrying a previous pan into
    // a different sheet leaves the operator looking at empty space.
    useEffect(() => { setScale(1); setOffset({ x: 0, y: 0 }); }, [jobId]);

    return (
        <section className={styles.card}>
            <div className={styles.sectionTitle}>
                original drawing
                <span className={styles.drawingTools}>
                    <button type="button" className={styles.zoomBtn} onClick={() => setScale((s) => Math.min(8, s * 1.25))}>+</button>
                    <button type="button" className={styles.zoomBtn} onClick={() => setScale((s) => Math.max(0.2, s / 1.25))}>−</button>
                    <button type="button" className={styles.zoomBtn} onClick={() => { setScale(1); setOffset({ x: 0, y: 0 }); }}>reset</button>
                    <span className={styles.mono}>{Math.round(scale * 100)}%</span>
                </span>
            </div>
            <div
                className={styles.viewport}
                onMouseDown={(e) => { drag.current = { x: e.clientX - offset.x, y: e.clientY - offset.y }; }}
                onMouseMove={(e) => {
                    if (!drag.current) return;
                    setOffset({ x: e.clientX - drag.current.x, y: e.clientY - drag.current.y });
                }}
                onMouseUp={() => { drag.current = null; }}
                onMouseLeave={() => { drag.current = null; }}
                onWheel={(e) => {
                    if (!e.ctrlKey && !e.metaKey) return;
                    e.preventDefault();
                    setScale((s) => Math.min(8, Math.max(0.2, s * (e.deltaY < 0 ? 1.1 : 0.9))));
                }}
            >
                {err && <p className={styles.empty}>{err}</p>}
                {src && (
                    // eslint-disable-next-line @next/next/no-img-element
                    <img
                        src={src}
                        alt="source drawing"
                        className={styles.drawingImg}
                        style={{ transform: `translate(${offset.x}px, ${offset.y}px) scale(${scale})` }}
                        draggable={false}
                    />
                )}
            </div>
            <p className={styles.note} style={{ padding: "0 0.75rem 0.5rem" }}>
                Drag to pan · ctrl/⌘+scroll to zoom. No feature overlays: the pipeline
                does not yet publish bbox anchors, and drawing guesses would be worse than
                drawing nothing.
            </p>
        </section>
    );
}
