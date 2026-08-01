"use client";

/**
 * Mail connect — user-facing Gmail OAuth only (no admin/setup chrome).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 */
import Link from "next/link";
import { useCallback, useEffect, useMemo, useState } from "react";
import { Mail } from "lucide-react";
import { SiGoogle } from "react-icons/si";
import { useApp } from "@/lib/app-context";
import { getGoogleOAuthStartUrl, type ApiOptions } from "@/lib/coreClient";
import { mailProviderLabel, type MailProviderId } from "@/lib/mailProviders";

interface MailProviderConnectCardProps {
    apiOpts?: ApiOptions | null;
    /** FE path after OAuth consent (e.g. /corporate/email). */
    returnTo?: string;
    onConnected?: () => void;
    variant?: "card" | "inline";
}

/** Shared OAuth launcher for the email hero pill and optional settings card. */
export function useGoogleMailConnect(
    apiOpts: ApiOptions | null | undefined,
    returnTo?: string,
    onConnected?: () => void,
) {
    const { messages } = useApp();
    const [busy, setBusy] = useState(false);
    const [error, setError] = useState<string | null>(null);

    useEffect(() => {
        if (typeof window === "undefined") return;
        const params = new URLSearchParams(window.location.search);
        if (params.get("oauth") !== "ok") return;
        onConnected?.();
    }, [onConnected]);

    const connect = useCallback(async () => {
        if (!apiOpts) return;
        setBusy(true);
        setError(null);
        try {
            const back =
                returnTo ??
                (typeof window !== "undefined" ? window.location.pathname : undefined);
            const url = await getGoogleOAuthStartUrl(apiOpts, back);
            window.location.href = url;
        } catch {
            setError(messages.googleOAuthError);
        } finally {
            setBusy(false);
        }
    }, [apiOpts, messages.googleOAuthError, returnTo]);

    return { connect, busy, error, clearError: () => setError(null) };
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

/** Compact connect row — settings / inline surfaces only. */
export function MailProviderConnectCard({
    apiOpts: apiOptsOverride,
    returnTo,
    onConnected,
    variant = "card",
}: MailProviderConnectCardProps) {
    const { messages, session, product } = useApp();
    const apiOpts = useMemo(
        () =>
            apiOptsOverride ??
            (session ? { token: session.token, product: session.product } : null),
        [apiOptsOverride, session?.token, session?.product],
    );
    const { connect, busy, error } = useGoogleMailConnect(apiOpts, returnTo, onConnected);
    const settingsHref = `/${product}/settings`;
    const wrapClass =
        variant === "card"
            ? "rounded-2xl border border-slate-200/70 bg-white p-4 shadow-sm"
            : "rounded-xl border border-slate-200/70 bg-white/90 p-4";

    return (
        <div className={wrapClass}>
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
                    className={`email-page-btn-primary shrink-0 cursor-pointer rounded-xl px-4 py-2 text-sm font-semibold shadow-md transition-all duration-200 ease-out hover:-translate-y-0.5 hover:brightness-110 hover:shadow-lg active:translate-y-0 active:scale-[0.98] disabled:opacity-60 disabled:hover:translate-y-0 disabled:hover:shadow-md`}
                    disabled={busy || !apiOpts}
                    onClick={() => void connect()}
                >
                    {messages.connectGoogleWorkspace}
                </button>
            </div>
            <div className="mt-3 flex flex-wrap items-center justify-between gap-2 text-xs text-slate-500">
                <span>{messages.mailProviderImapSettings}</span>
                <Link href={settingsHref} className="font-medium text-indigo-700 hover:text-indigo-800">
                    {messages.mailProviderImapSettingsLink}
                </Link>
            </div>
            {error && (
                <p className="mt-2 text-xs text-slate-500" role="status">
                    {error}
                </p>
            )}
        </div>
    );
}
