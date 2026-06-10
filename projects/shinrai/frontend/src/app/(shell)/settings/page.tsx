"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { useApp } from "@/lib/app-context";
import {
    disconnectGoogle,
    getGoogleOAuthStartUrl,
    getGoogleStatus,
    type GoogleStatus,
} from "@/lib/coreClient";

export default function SettingsPage() {
    const { messages, session, locale, setLocale, theme, setTheme } = useApp();
    const [google, setGoogle] = useState<GoogleStatus | null>(null);
    const [busy, setBusy] = useState(false);
    const [toast, setToast] = useState<string | null>(null);

    const apiOpts = session
        ? { token: session.token, product: session.product }
        : null;

    const loadGoogle = useCallback(async () => {
        if (!apiOpts) return;
        try {
            setGoogle(await getGoogleStatus(apiOpts));
        } catch {
            setGoogle({ connected: false });
        }
    }, [apiOpts]);

    useEffect(() => {
        void loadGoogle();
    }, [loadGoogle]);

    useEffect(() => {
        if (typeof window === "undefined") return;
        const oauth = new URLSearchParams(window.location.search).get("oauth");
        if (oauth === "ok") setToast(messages.googleOAuthOk);
        if (oauth === "error") setToast(messages.googleOAuthError);
    }, [messages.googleOAuthOk, messages.googleOAuthError]);

    async function connect() {
        if (!apiOpts) return;
        setBusy(true);
        try {
            const url = await getGoogleOAuthStartUrl(apiOpts);
            window.location.href = url;
        } finally {
            setBusy(false);
        }
    }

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
        <div className="mx-auto max-w-lg p-6">
            <h1 className="font-display mb-6 text-2xl font-semibold">{messages.settings}</h1>
            {toast && (
                <p className="shinrai-card mb-4 px-4 py-2 text-sm" role="status">
                    {toast}
                </p>
            )}
            <div className="shinrai-card mb-6 space-y-4 p-6">
                <h2 className="text-sm font-semibold">{messages.connectedAccounts}</h2>
                <div className="rounded-lg border border-[var(--line)] p-4">
                    <div className="mb-3 flex items-center justify-between gap-2">
                        <span className="font-medium">{messages.googleConnectTitle}</span>
                        <span
                            className={`rounded-full px-2 py-0.5 text-xs ${
                                google?.connected
                                    ? "bg-[var(--color-success)]/15 text-[var(--color-success)]"
                                    : "bg-[var(--color-muted)]/15 text-[var(--color-muted)]"
                            }`}
                        >
                            {google?.connected ? messages.googleConnected : messages.googleNotConnected}
                        </span>
                    </div>
                    {google?.connected && google.email && (
                        <p className="mb-3 text-sm text-[var(--color-muted)]">{google.email}</p>
                    )}
                    <div className="flex gap-2">
                        {!google?.connected ? (
                            <button
                                type="button"
                                className="shinrai-btn shinrai-btn-primary"
                                disabled={busy || !apiOpts}
                                onClick={() => void connect()}
                            >
                                {messages.googleConnect}
                            </button>
                        ) : (
                            <button
                                type="button"
                                className="shinrai-btn shinrai-btn-ghost"
                                disabled={busy}
                                onClick={() => void disconnect()}
                            >
                                {messages.googleDisconnect}
                            </button>
                        )}
                    </div>
                </div>
            </div>
            <div className="shinrai-card space-y-4 p-6">
                <label className="block text-sm">
                    <span className="mb-1 block">{messages.locale}</span>
                    <select
                        className="w-full rounded-lg border border-[var(--line)] bg-transparent px-3 py-2"
                        value={locale}
                        onChange={(e) => setLocale(e.target.value as typeof locale)}
                    >
                        <option value="en">English</option>
                        <option value="ja">日本語</option>
                    </select>
                </label>
                <label className="block text-sm">
                    <span className="mb-1 block">{messages.theme}</span>
                    <select
                        className="w-full rounded-lg border border-[var(--line)] bg-transparent px-3 py-2"
                        value={theme}
                        onChange={(e) => setTheme(e.target.value as typeof theme)}
                    >
                        <option value="light">{messages.themeLight}</option>
                        <option value="dark">{messages.themeDark}</option>
                        <option value="system">{messages.themeSystem}</option>
                    </select>
                </label>
            </div>
            <p className="mt-4 text-center text-xs text-[var(--color-muted)]">
                <Link href="/assistant">{messages.assistant}</Link>
            </p>
        </div>
    );
}
