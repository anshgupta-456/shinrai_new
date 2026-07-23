"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import { useApp } from "@/lib/app-context";
import {
    getGoogleOAuthSetupHint,
    getGoogleOAuthStartUrl,
    type ApiOptions,
    type GoogleOAuthSetupHint,
} from "@/lib/coreClient";
import { googleOAuthCallbackUrl, resolveAppOrigin } from "@/lib/env";

interface GoogleConnectPanelProps {
    /** Short CTA above the connect button (email vs calendar copy). */
    description: string;
    /** Optional page title — ignored when variant is page (use PageHeader on the page). */
    title?: string;
    /** Called after successful connect detection (parent may refresh data). */
    onConnected?: () => void;
    /** FE path to return to after Google consent (e.g. /corporate/calendar). */
    returnTo?: string;
    /** Override session-derived API opts (e.g. force corporate on calendar). */
    apiOpts?: ApiOptions | null;
    /** Compact layout for Settings card vs full-page empty state. */
    variant?: "card" | "page";
    /** Hide explanatory setup copy for workflow pages that only need the action. */
    minimal?: boolean;
}

function buildFallbackHint(): GoogleOAuthSetupHint {
    return {
        redirect_uri: googleOAuthCallbackUrl(),
        redirect_uri_alternate: `${resolveAppOrigin()}/agent/oauth/google/callback`,
        redirect_uris_recommended: [
            googleOAuthCallbackUrl(),
            `${resolveAppOrigin()}/agent/oauth/google/callback`,
        ],
        javascript_origin: resolveAppOrigin(),
        client_id_prefix: null,
        configured: false,
    };
}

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
    onConnected,
    returnTo,
    apiOpts: apiOptsOverride,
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
        () =>
            apiOptsOverride ??
            (session ? { token: session.token, product: session.product } : null),
        [apiOptsOverride, session?.token, session?.product],
    );

    const loadHint = useCallback(async () => {
        if (!apiOpts) return;
        try {
            setHint(await getGoogleOAuthSetupHint(apiOpts));
        } catch {
            setHint({ ...buildFallbackHint(), configured: false });
        }
    }, [apiOpts]);

    useEffect(() => {
        void loadHint();
    }, [loadHint]);

    useEffect(() => {
        if (typeof window === "undefined") return;
        const params = new URLSearchParams(window.location.search);
        if (params.get("oauth") !== "ok") return;
        onConnected?.();
        const url = new URL(window.location.href);
        url.searchParams.delete("oauth");
        url.searchParams.delete("reason");
        window.history.replaceState({}, "", `${url.pathname}${url.search}${url.hash}`);
    }, [onConnected]);

    async function connect() {
        if (!apiOpts) return;
        setBusy(true);
        setError(null);
        try {
            const back =
                returnTo ??
                (typeof window !== "undefined" ? window.location.pathname : undefined);
            const url = await getGoogleOAuthStartUrl(apiOpts, back);
            window.location.href = url;
        } catch (err) {
            const e = err as Error & { status?: number; code?: string };
            if (e.status === 503 || e.code === "google_oauth_not_configured") {
                setError(messages.googleOAuthNotConfigured);
            } else if (e.status === 401) {
                setError(messages.googleOAuthError);
            } else {
                setError(messages.googleOAuthError);
            }
        } finally {
            setBusy(false);
        }
    }

    const wrapClass = variant === "page" ? "px-4 py-6 md:px-5" : "space-y-3";

    const notConfigured = hint !== null && !hint.configured;
    const statusMessage = error ?? (notConfigured ? messages.googleOAuthNotConfigured : null);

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
                disabled={busy || !apiOpts || notConfigured}
                onClick={() => void connect()}
            >
                {messages.googleConnect}
            </button>
            {statusMessage && (
                <p className="mt-2 text-sm text-[var(--color-danger)]" role="alert">
                    {statusMessage}
                </p>
            )}
            {/* The GCP/OAuth setup detail is ADMIN config, not day-to-day end-user
                content — collapse it behind a disclosure so the empty state stays
                clean (UI audit 2026-06-15 HIGH). One click for whoever sets up OAuth. */}
            {(!minimal || notConfigured) && (
            <details className="mt-6 text-left" open={notConfigured && minimal ? true : undefined}>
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
