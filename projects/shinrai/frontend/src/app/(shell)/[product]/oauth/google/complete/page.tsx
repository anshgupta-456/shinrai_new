"use client";

import { useEffect, useRef } from "react";
import { useApp } from "@/lib/app-context";
import { completeGoogleOAuth } from "@/lib/coreClient";

/** Only a path on this site: never `//other.example` or a full URL. */
function safePath(p: string | undefined, fallback: string): string {
    return typeof p === "string" && p.startsWith("/") && !p.startsWith("//") && !p.includes("\\") ? p : fallback;
}

function withQuery(path: string, query: string): string {
    return `${path}${path.includes("?") ? "&" : "?"}${query}`;
}

/**
 * Where Google's sign-in comes back to. The server held the login under the code in this address; it is stored only when the
 * person signed in here is the one who pressed Connect, so a Google link sent by someone else cannot attach this person's
 * mailbox to that someone's workspace. Then on to the page Connect was pressed on, with the usual `?oauth=ok|error`.
 */
export default function GoogleOAuthCompletePage() {
    const { session, locale } = useApp();
    const started = useRef(false);

    useEffect(() => {
        if (!session || started.current) return;
        started.current = true; // once: the code is single-use, and React runs effects twice in development
        const code = new URLSearchParams(window.location.search).get("code") ?? "";
        // The token's own product (the product layout only renders this page once it matches the URL's).
        const fallback = `/${session.product}/settings`;
        void completeGoogleOAuth({ token: session.token, product: session.product }, code)
            .catch(() => ({ ok: false, reason: "exchange_failed", returnTo: undefined }))
            .then((r) => {
                const to = safePath(r.returnTo, fallback);
                window.location.replace(
                    withQuery(to, r.ok ? "oauth=ok" : `oauth=error&reason=${encodeURIComponent(r.reason ?? "exchange_failed")}`),
                );
            });
    }, [session]);

    return (
        <div className="flex h-full min-h-0 flex-1 items-center justify-center text-sm text-[var(--color-muted)]">
            {locale === "ja" ? "Google との接続を完了しています…" : "Finishing the Google connection…"}
        </div>
    );
}
