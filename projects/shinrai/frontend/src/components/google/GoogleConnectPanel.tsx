"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import { useApp } from "@/lib/app-context";
import {
    getGoogleOAuthSetupHint,
    getGoogleOAuthStartUrl,
    type GoogleOAuthSetupHint,
} from "@/lib/coreClient";

interface GoogleConnectPanelProps {
    /** Short CTA above the connect button (email vs calendar copy). */
    description: string;
    /** Optional page title — ignored when variant is page (use PageHeader on the page). */
    title?: string;
    /** Called after successful connect detection (parent may refresh data). */
    onConnected?: () => void;
    /** Compact layout for Settings card vs full-page empty state. */
    variant?: "card" | "page";
    /** Hide explanatory setup copy for workflow pages that only need the action. */
    minimal?: boolean;
}

const FALLBACK_HINT: GoogleOAuthSetupHint = {
    redirect_uri: "https://shinrai-api.shristyverse.com/agent/oauth/google/callback",
    redirect_uri_alternate: "https://shinrai.shristyverse.com/agent/oauth/google/callback",
    redirect_uris_recommended: [
        "https://shinrai-api.shristyverse.com/agent/oauth/google/callback",
        "https://shinrai.shristyverse.com/agent/oauth/google/callback",
    ],
    javascript_origin: "https://shinrai.shristyverse.com",
    client_id_prefix: "564679867217",
    configured: true,
};

function CopyRow({ label, value, copyLabel }: { label: string; value: string; copyLabel: string }) {
    const [copied, setCopied] = useState(false);
    async function copy() {
        try {
            await navigator.clipboard.writeText(value);
            setCopied(true);
            setTimeout(() => setCopied(false), 2000);
        } catch {
            /* ignore */
        }
    }
    return (
        <div className="rounded-lg border border-[var(--line)] bg-[var(--bg)] p-2 text-left">
            <p className="mb-1 text-xs text-[var(--color-muted)]">{label}</p>
            <div className="flex items-start gap-2">
                <code className="flex-1 break-all text-xs">{value}</code>
                <button
                    type="button"
                    className="shinrai-btn shinrai-btn-ghost shrink-0 px-2 py-1 text-xs"
                    onClick={() => void copy()}
                >
                    {copied ? "✓" : copyLabel}
                </button>
            </div>
        </div>
    );
}

export function GoogleConnectPanel({
    description,
    title,
    variant = "page",
    minimal = false,
}: GoogleConnectPanelProps) {
    const { messages, session } = useApp();
    const [hint, setHint] = useState<GoogleOAuthSetupHint | null>(null);
    const [busy, setBusy] = useState(false);
    const [error, setError] = useState<string | null>(null);

    // render-loop CLASS guard (2026-06-11/12 gotcha): apiOpts must be
    // referentially stable or every effect depending on it refetches forever
    const apiOpts = useMemo(
        () => (session ? { token: session.token, product: session.product } : null),
        [session?.token, session?.product],
    );

    const loadHint = useCallback(async () => {
        if (!apiOpts) return;
        try {
            setHint(await getGoogleOAuthSetupHint(apiOpts));
        } catch {
            setHint(FALLBACK_HINT);
        }
    }, [session]); // eslint-disable-line react-hooks/exhaustive-deps

    useEffect(() => {
        void loadHint();
    }, [loadHint]);

    async function connect() {
        if (!apiOpts) return;
        setBusy(true);
        setError(null);
        try {
            const url = await getGoogleOAuthStartUrl(apiOpts);
            window.location.href = url;
        } catch {
            setError(messages.googleOAuthError);
        } finally {
            setBusy(false);
        }
    }

    const wrapClass = variant === "page" ? "px-4 py-6 md:px-5" : "space-y-3";

    return (
        <div className={wrapClass}>
            {title && variant !== "page" && (
                <h2 className="font-display mb-2 text-lg font-semibold">{title}</h2>
            )}
            {!minimal && description && (
                <p className="text-sm text-[var(--color-muted)]">{description}</p>
            )}
            <button
                type="button"
                className={`shinrai-btn shinrai-btn-primary ${minimal ? "" : "mt-4"}`}
                disabled={busy || !apiOpts}
                onClick={() => void connect()}
            >
                {messages.googleConnect}
            </button>
            {error && (
                <p className="mt-2 text-sm text-[var(--color-danger)]" role="alert">
                    {error}
                </p>
            )}
            {/* The GCP/OAuth setup detail is ADMIN config, not day-to-day end-user
                content — collapse it behind a disclosure so the empty state stays
                clean (UI audit 2026-06-15 HIGH). One click for whoever sets up OAuth. */}
            {!minimal && (
            <details className="mt-6 text-left">
                <summary className="cursor-pointer select-none text-xs text-[var(--color-muted)]">
                    {messages.googleOAuthSetupHelp}
                </summary>
                <div className="mt-3 space-y-3">
                    <p className="text-xs text-[var(--color-muted)]">{messages.googleOAuthClientType}</p>
                    <p className="text-xs font-medium">{messages.googleOAuthRedirectHint}</p>
                    {hint?.redirect_uri && (
                        <CopyRow
                            label={messages.googleOAuthActiveUri}
                            value={hint.redirect_uri}
                            copyLabel={messages.copy}
                        />
                    )}
                    {hint?.redirect_uris_recommended
                        ?.filter((u) => u !== hint.redirect_uri)
                        .map((u) => (
                            <CopyRow
                                key={u}
                                label={messages.googleOAuthAltUri}
                                value={u}
                                copyLabel={messages.copy}
                            />
                        ))}
                    {hint?.javascript_origin && (
                        <CopyRow
                            label={messages.googleOAuthOriginHint}
                            value={hint.javascript_origin}
                            copyLabel={messages.copy}
                        />
                    )}
                    {hint?.client_id_prefix && (
                        <p className="text-xs text-[var(--color-muted)]">
                            {messages.googleOAuthClientIdPrefix}: {hint.client_id_prefix}…
                        </p>
                    )}
                </div>
            </details>
            )}
        </div>
    );
}
