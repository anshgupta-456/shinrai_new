"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import { GoogleConnectPanel } from "@/components/google/GoogleConnectPanel";
import { ImapConnectPanel } from "@/components/imap/ImapConnectPanel";
import { PageHeader } from "@/components/ui/PageHeader";
import { useApp } from "@/lib/app-context";
import type { ThemeMode } from "@/lib/app-context";
import type { Locale } from "@/lib/i18n";
import { disconnectGoogle, getGoogleStatus, type GoogleStatus } from "@/lib/coreClient";

export default function SettingsPage() {
    const { messages, session, product, locale, setLocale, theme, setTheme } = useApp();
    const [google, setGoogle] = useState<GoogleStatus | null>(null);
    const [busy, setBusy] = useState(false);
    const [toast, setToast] = useState<string | null>(null);
    const education = product === "education";

    // render-loop CLASS guard (2026-06-11/12 gotcha): apiOpts must be
    // referentially stable or every effect depending on it refetches forever
    const apiOpts = useMemo(
        () => (session ? { token: session.token, product: session.product } : null),
        [session?.token, session?.product],
    );

    const loadGoogle = useCallback(async () => {
        if (!apiOpts) return;
        try {
            setGoogle(await getGoogleStatus(apiOpts));
        } catch {
            setGoogle({ connected: false });
        }
    }, [session]); // eslint-disable-line react-hooks/exhaustive-deps

    useEffect(() => {
        void loadGoogle();
    }, [loadGoogle]);

    useEffect(() => {
        if (typeof window === "undefined") return;
        const params = new URLSearchParams(window.location.search);
        const oauth = params.get("oauth");
        const reason = params.get("reason");
        if (oauth === "ok") setToast(messages.googleOAuthOk);
        if (oauth === "error") {
            setToast(
                reason === "redirect_uri_mismatch"
                    ? `${messages.googleOAuthError} (redirect_uri_mismatch — see GCP hints below)`
                    : messages.googleOAuthError,
            );
        }
    }, [messages.googleOAuthError, messages.googleOAuthOk]);

    async function disconnect() {
        if (!apiOpts) return;
        setBusy(true);
        try {
            await disconnectGoogle(apiOpts);
            await loadGoogle();
        } finally {
            setBusy(false);
        }
    }

    return (
        <div className="flex h-full min-h-0 flex-col">
        <PageHeader title={messages.settings} subtitle={messages.settingsSubtitle} />
        <div className="min-h-0 flex-1 overflow-y-auto"><div className="mx-auto max-w-2xl p-6">
            {toast && (
                <p className="shinrai-card mb-4 px-4 py-2 text-sm" role="status">
                    {toast}
                </p>
            )}
            <div className="shinrai-card mb-6 space-y-4 p-6">
                <h2 className="text-sm font-semibold">
                    {education ? messages.settingsEducationIntegrations : messages.settingsCorporateIntegrations}
                </h2>
                <p className="text-sm leading-relaxed text-[var(--color-muted)]">
                    {education ? messages.educationIntegrationHint : messages.corporateIntegrationHint}
                </p>
                {!education && (
                    <>
                        {google?.connected ? (
                            <div className="rounded-lg border border-[var(--line)] p-4">
                                <div className="mb-3 flex items-center justify-between gap-2">
                                    <span className="font-medium">{messages.googleConnectTitle}</span>
                                    <span className="rounded-full bg-[var(--color-success)]/15 px-2 py-0.5 text-xs text-[var(--color-success)]">
                                        {messages.googleConnected}
                                    </span>
                                </div>
                                {google.email && (
                                    <p className="mb-3 text-sm text-[var(--color-muted)]">{google.email}</p>
                                )}
                                <button
                                    type="button"
                                    className="shinrai-btn shinrai-btn-ghost"
                                    disabled={busy}
                                    onClick={() => void disconnect()}
                                >
                                    {messages.googleDisconnect}
                                </button>
                            </div>
                        ) : (
                            <GoogleConnectPanel
                                description={messages.connectGoogleCta}
                                variant="card"
                            />
                        )}
                        <div className="rounded-lg border border-[var(--line)] p-4">
                            <ImapConnectPanel variant="card" />
                        </div>
                    </>
                )}
                {education && (
                    <details className="rounded-lg border border-[var(--line)] p-4">
                        <summary className="cursor-pointer select-none text-sm font-medium">
                            {messages.settingsOptionalIntegrations}
                        </summary>
                        <div className="mt-4 space-y-4">
                            {google?.connected ? (
                                <div>
                                    <div className="mb-3 flex items-center justify-between gap-2">
                                        <span className="font-medium">{messages.googleConnectTitle}</span>
                                        <span className="rounded-full bg-[var(--color-success)]/15 px-2 py-0.5 text-xs text-[var(--color-success)]">
                                            {messages.googleConnected}
                                        </span>
                                    </div>
                                    {google.email && (
                                        <p className="mb-3 text-sm text-[var(--color-muted)]">{google.email}</p>
                                    )}
                                    <button
                                        type="button"
                                        className="shinrai-btn shinrai-btn-ghost"
                                        disabled={busy}
                                        onClick={() => void disconnect()}
                                    >
                                        {messages.googleDisconnect}
                                    </button>
                                </div>
                            ) : (
                                <GoogleConnectPanel
                                    description={messages.connectGoogleCta}
                                    variant="card"
                                />
                            )}
                            <div className="rounded-lg border border-[var(--line)] p-4">
                                <ImapConnectPanel variant="card" />
                            </div>
                        </div>
                    </details>
                )}
            </div>
            <div className="shinrai-card mb-6 p-6">
                <h2 className="mb-2 text-sm font-semibold">{messages.tagline}</h2>
                <p className="text-sm leading-relaxed text-[var(--color-muted)]">
                    {messages.settingsPrivacyNote}
                </p>
            </div>
            <div className="shinrai-card space-y-4 p-6">
                <h2 className="text-sm font-semibold">{messages.settingsPreferences}</h2>
                <label className="block text-sm">
                    <span className="mb-1.5 block font-medium">{messages.locale}</span>
                    <select
                        className="shinrai-field"
                        value={locale}
                        onChange={(e) => setLocale(e.target.value as Locale)}
                    >
                        <option value="en">English</option>
                        <option value="ja">日本語</option>
                    </select>
                </label>
                <label className="block text-sm">
                    <span className="mb-1.5 block font-medium">{messages.theme}</span>
                    <select
                        className="shinrai-field"
                        value={theme}
                        onChange={(e) => setTheme(e.target.value as ThemeMode)}
                    >
                        <option value="light">{messages.themeLight}</option>
                        <option value="dark">{messages.themeDark}</option>
                        <option value="system">{messages.themeSystem}</option>
                    </select>
                </label>
            </div>
        </div>
        </div>
        </div>
    );
}
