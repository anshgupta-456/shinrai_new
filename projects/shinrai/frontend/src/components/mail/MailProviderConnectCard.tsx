"use client";

/**
 * MailProviderConnectCard — provider-agnostic mailbox connection surface.
 * Provider branding stays here only; inbox layout/workflow is identical for all backends.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 */
import Link from "next/link";
import { useCallback, useEffect, useMemo, useState } from "react";
import { Mail, ShieldCheck } from "lucide-react";
import { SiGoogle } from "react-icons/si";
import { useApp } from "@/lib/app-context";
import {
    getGoogleOAuthSetupHint,
    getGoogleOAuthStartUrl,
    type ApiOptions,
    type GoogleOAuthSetupHint,
} from "@/lib/coreClient";
import { googleOAuthCallbackUrl, resolveAppOrigin } from "@/lib/env";
import { mailProviderLabel, type MailProviderId } from "@/lib/mailProviders";

interface MailProviderConnectCardProps {
    apiOpts?: ApiOptions | null;
    /** FE path after OAuth consent (e.g. /corporate/email). */
    returnTo?: string;
    onConnected?: () => void;
    variant?: "card" | "inline";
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

export function MailProviderStatusBadge({
    connected,
    providerId,
    accountLabel,
}: {
    connected: boolean;
    providerId: MailProviderId | null;
    accountLabel: string | null;
}) {
    const { messages } = useApp();
    const providerName = mailProviderLabel(providerId, messages);

    return (
        <div className="hidden shrink-0 flex-col items-end gap-1 md:flex">
            <div className="flex items-center gap-2 rounded-full border border-slate-200 bg-white/80 px-3 py-1.5 text-xs text-slate-600 shadow-sm">
                <Mail className="h-3.5 w-3.5 text-indigo-600" />
                <span className="font-medium text-slate-800">{messages.corporateInbox}</span>
                <span className="text-slate-400">·</span>
                <span>
                    {connected
                        ? messages.mailProviderStatusConnected
                        : messages.mailProviderStatusPreview}
                </span>
            </div>
            {connected ? (
                <div className="text-right text-[11px] text-slate-500">
                    <span className="font-medium text-slate-600">{providerName}</span>
                    {accountLabel ? ` · ${accountLabel}` : null}
                </div>
            ) : (
                <div className="text-[11px] text-slate-500">{messages.mailProviderStatusPreview}</div>
            )}
        </div>
    );
}

export function MailProviderConnectCard({
    apiOpts: apiOptsOverride,
    returnTo,
    onConnected,
    variant = "card",
}: MailProviderConnectCardProps) {
    const { messages, session, product } = useApp();
    const [hint, setHint] = useState<GoogleOAuthSetupHint | null>(null);
    const [busy, setBusy] = useState(false);
    const [error, setError] = useState<string | null>(null);

    const apiOpts = useMemo(
        () =>
            apiOptsOverride ??
            (session ? { token: session.token, product: session.product } : null),
        [apiOptsOverride, session?.token, session?.product],
    );

    const settingsHref = `/${product}/settings`;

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
    }, [onConnected]);

    async function connectGoogleWorkspace() {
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
            } else {
                setError(messages.googleOAuthError);
            }
        } finally {
            setBusy(false);
        }
    }

    const notConfigured = hint !== null && !hint.configured;
    const statusMessage = error ?? (notConfigured ? messages.googleOAuthNotConfigured : null);
    const wrapClass =
        variant === "card"
            ? "rounded-2xl border border-slate-200/70 bg-white p-4 shadow-sm"
            : "rounded-xl border border-slate-200/70 bg-white/90 p-4";

    return (
        <div className={wrapClass}>
            <div className="flex items-start gap-3">
                <div className="grid h-10 w-10 shrink-0 place-items-center rounded-xl bg-indigo-50 text-indigo-700">
                    <ShieldCheck className="h-5 w-5" />
                </div>
                <div className="min-w-0 flex-1">
                    <h2 className="text-sm font-semibold text-slate-900">
                        {messages.mailProviderConnectTitle}
                    </h2>
                    <p className="mt-1 text-sm text-slate-600">{messages.connectMailProviderCta}</p>
                </div>
            </div>

            <div className="mt-4 rounded-xl border border-slate-200 bg-slate-50/80 p-4">
                <div className="flex flex-wrap items-center justify-between gap-3">
                    <div className="flex items-center gap-2">
                        <SiGoogle className="h-4 w-4 text-[#4285F4]" aria-hidden />
                        <div>
                            <div className="text-sm font-medium text-slate-800">
                                {messages.mailProviderGoogleWorkspace}
                            </div>
                            <div className="text-xs text-slate-500">
                                {messages.mailProviderGoogleWorkspaceDetail}
                            </div>
                        </div>
                    </div>
                    <button
                        type="button"
                        className="shinrai-btn shinrai-btn-primary shrink-0"
                        disabled={busy || !apiOpts || notConfigured}
                        onClick={() => void connectGoogleWorkspace()}
                    >
                        {messages.connectGoogleWorkspace}
                    </button>
                </div>
            </div>

            <div className="mt-3 flex flex-wrap items-center justify-between gap-2 text-sm">
                <span className="text-slate-600">{messages.mailProviderImapSettings}</span>
                <Link
                    href={settingsHref}
                    className="font-medium text-indigo-700 hover:text-indigo-800"
                >
                    {messages.mailProviderImapSettingsLink}
                </Link>
            </div>

            <p className="mt-4 text-xs font-medium uppercase tracking-wide text-slate-500">
                {messages.mailProviderMoreComingSoon}
            </p>
            <p className="mt-1 text-xs text-slate-500">{messages.mailProviderComingSoonList}</p>

            {statusMessage && (
                <p className="mt-3 text-sm text-[var(--color-danger)]" role="alert">
                    {statusMessage}
                </p>
            )}

            <details className="mt-4 text-left" open={notConfigured ? true : undefined}>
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
                </div>
            </details>
        </div>
    );
}
