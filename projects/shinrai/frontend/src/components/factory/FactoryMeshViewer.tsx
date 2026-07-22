"use client";

import { useEffect, useRef, useState } from "react";

const MODEL_VIEWER_SRC =
    "https://ajax.googleapis.com/ajax/libs/model-viewer/3.5.0/model-viewer.min.js";

let modelViewerLoad: Promise<void> | null = null;

function ensureModelViewer(): Promise<void> {
    if (typeof window === "undefined") return Promise.resolve();
    if (customElements.get("model-viewer")) return Promise.resolve();
    if (!modelViewerLoad) {
        modelViewerLoad = new Promise((resolve, reject) => {
            const existing = document.querySelector(`script[src="${MODEL_VIEWER_SRC}"]`);
            if (existing) {
                existing.addEventListener("load", () => resolve());
                return;
            }
            const script = document.createElement("script");
            script.type = "module";
            script.src = MODEL_VIEWER_SRC;
            script.onload = () => resolve();
            script.onerror = () => reject(new Error("model-viewer load failed"));
            document.head.appendChild(script);
        });
    }
    return modelViewerLoad;
}

type Props = {
    blobUrl: string | null;
    alt: string;
    hint?: string;
    empty: string;
};

export function FactoryMeshViewer({ blobUrl, alt, hint, empty }: Props) {
    const hostRef = useRef<HTMLDivElement>(null);
    const [ready, setReady] = useState(false);

    useEffect(() => {
        void ensureModelViewer()
            .then(() => setReady(true))
            .catch(() => setReady(false));
    }, []);

    useEffect(() => {
        const host = hostRef.current;
        if (!host || !ready || !blobUrl) return;
        host.replaceChildren();
        const el = document.createElement("model-viewer");
        el.setAttribute("src", blobUrl);
        el.setAttribute("alt", alt);
        el.setAttribute("camera-controls", "");
        el.setAttribute("auto-rotate", "");
        el.setAttribute("shadow-intensity", "1");
        el.setAttribute("exposure", "0.9");
        el.style.width = "100%";
        el.style.height = "100%";
        el.style.minHeight = "320px";
        el.style.background = "transparent";
        host.appendChild(el);
    }, [alt, blobUrl, ready]);

    if (!blobUrl) {
        return <div className="factory-viewport-empty">{empty}</div>;
    }

    if (!ready) {
        return <div className="factory-viewport-empty">{empty}</div>;
    }

    return (
        <div className="factory-viewport-mesh">
            {hint ? <p className="factory-mesh-hint">{hint}</p> : null}
            <div ref={hostRef} className="factory-viewport-mesh-host" />
        </div>
    );
}
