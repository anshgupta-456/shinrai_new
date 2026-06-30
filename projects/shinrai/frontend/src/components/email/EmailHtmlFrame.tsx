"use client";

import { useCallback, useEffect, useRef } from "react";
import { buildEmailSrcDoc, measureIframeContent, readerIframeMinHeight } from "./emailUtils";

export interface EmailHtmlFrameProps {
    srcDoc: string;
    title: string;
    /** Solo-thread last message: grow with the reader scroll lane. */
    fillViewport?: boolean;
}

/** Sandboxed HTML iframe for email bodies — CSP + auto-resize. */
export function EmailHtmlFrame({ srcDoc, title, fillViewport = false }: EmailHtmlFrameProps) {
    const ref = useRef<HTMLIFrameElement>(null);
    const hostRef = useRef<HTMLDivElement | null>(null);

    const resize = useCallback(() => {
        const iframe = ref.current;
        const host = hostRef.current ?? iframe?.parentElement;
        if (!iframe) return;

        const contentH = measureIframeContent(iframe);
        const minH = readerIframeMinHeight();

        if (fillViewport && host) {
            const hostHeight = host.clientHeight;
            const height =
                hostHeight > 0 ? Math.max(hostHeight, minH, contentH) : Math.max(minH, contentH);
            iframe.style.height = `${height}px`;
        } else {
            const cap = Math.min(
                typeof window !== "undefined" ? window.innerHeight * 0.58 : 560,
                640,
            );
            const height = Math.min(Math.max(contentH, minH), cap);
            iframe.style.height = `${height}px`;
        }
        iframe.style.width = "100%";
        iframe.style.maxWidth = "100%";
    }, [fillViewport]);

    useEffect(() => {
        const host = hostRef.current ?? ref.current?.parentElement;
        resize();
        const timers = [50, 200, 600].map((ms) => window.setTimeout(resize, ms));

        let ro: ResizeObserver | undefined;
        if (host && typeof ResizeObserver !== "undefined") {
            ro = new ResizeObserver(() => resize());
            ro.observe(host);
        }

        return () => {
            timers.forEach((t) => window.clearTimeout(t));
            ro?.disconnect();
        };
    }, [srcDoc, resize]);

    return (
        <div ref={hostRef} className="email-gmail-html-host-inner">
            <iframe
                ref={ref}
                title={title}
                sandbox="allow-same-origin allow-popups allow-popups-to-escape-sandbox"
                srcDoc={srcDoc}
                className="email-html-frame"
                scrolling="auto"
                onLoad={resize}
            />
        </div>
    );
}
