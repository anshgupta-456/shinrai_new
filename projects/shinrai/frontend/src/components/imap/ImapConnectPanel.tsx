"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import { useApp } from "@/lib/app-context";
import {
    connectImap,
    disconnectImap,
    getImapStatus,
    type ImapStatus,
} from "@/lib/coreClient";

/**
 * ImapConnectPanel — connect an on-prem IMAP/SMTP mailbox (the alternative to
 * Google OAuth). Address + password is enough for a known provider; "Advanced"
 * exposes manual host/port/security for a self-hosted mail server. The password
 * is sent once over the same authenticated channel, stored encrypted server-side,
 * and never returned. Bilingual EN/JA via the session locale.
 */
interface Props {
    onConnected?: () => void;
    variant?: "card" | "page";
    minimal?: boolean;
}

const T = {
    en: {
        title: "Connect your mail server (IMAP)",
        desc: "Use your own IMAP/SMTP mailbox for on-prem or enterprise mail. Sending still requires your approval.",
        address: "Email address",
        password: "Password / app password",
        advanced: "Advanced (manual server settings)",
        imapHost: "IMAP host",
        imapPort: "IMAP port",
        smtpHost: "SMTP host",
        smtpPort: "SMTP port",
        security: "Security",
        tls: "SSL/TLS",
        starttls: "STARTTLS",
        connect: "Connect mailbox",
        connecting: "Connecting…",
        disconnect: "Disconnect",
        connected: "Connected",
        synced: (n: number) => `Synced ${n} message${n === 1 ? "" : "s"}.`,
        hint: "For hosted providers, leave server fields blank — we use known settings. Some providers require an app password.",
    },
    ja: {
        title: "メールサーバーに接続 (IMAP)",
        desc: "オンプレまたはエンタープライズ向けに IMAP/SMTP メールボックスを使用します。送信は承認が必要です。",
        address: "メールアドレス",
        password: "パスワード / アプリパスワード",
        advanced: "詳細設定（サーバーを手動指定）",
        imapHost: "IMAP ホスト",
        imapPort: "IMAP ポート",
        smtpHost: "SMTP ホスト",
        smtpPort: "SMTP ポート",
        security: "セキュリティ",
        tls: "SSL/TLS",
        starttls: "STARTTLS",
        connect: "メールボックスを接続",
        connecting: "接続中…",
        disconnect: "切断",
        connected: "接続済み",
        synced: (n: number) => `${n} 件のメールを同期しました。`,
        hint: "ホスト型プロバイダーはサーバー欄を空欄のままにしてください（既知の設定を使用）。一部はアプリパスワードが必要です。",
    },
};

export function ImapConnectPanel({ onConnected, variant = "page", minimal = false }: Props) {
    const { session, locale } = useApp();
    const t = T[locale === "ja" ? "ja" : "en"];

    const [status, setStatus] = useState<ImapStatus | null>(null);
    const [address, setAddress] = useState("");
    const [password, setPassword] = useState("");
    const [showAdvanced, setShowAdvanced] = useState(false);
    const [imapHost, setImapHost] = useState("");
    const [imapPort, setImapPort] = useState("");
    const [imapSecurity, setImapSecurity] = useState<"tls" | "starttls">("tls");
    const [smtpHost, setSmtpHost] = useState("");
    const [smtpPort, setSmtpPort] = useState("");
    const [smtpSecurity, setSmtpSecurity] = useState<"tls" | "starttls">("starttls");
    const [busy, setBusy] = useState(false);
    const [error, setError] = useState<string | null>(null);
    const [notice, setNotice] = useState<string | null>(null);

    // render-loop CLASS guard (2026-06-11/12 gotcha): stable apiOpts identity.
    const apiOpts = useMemo(
        () => (session ? { token: session.token, product: session.product } : null),
        [session?.token, session?.product],
    );

    const loadStatus = useCallback(async () => {
        if (!apiOpts) return;
        try {
            setStatus(await getImapStatus(apiOpts));
        } catch {
            setStatus(null);
        }
    }, [apiOpts]);

    useEffect(() => {
        void loadStatus();
    }, [loadStatus]);

    async function connect() {
        if (!apiOpts) return;
        setBusy(true);
        setError(null);
        setNotice(null);
        try {
            const r = await connectImap(apiOpts, {
                address: address.trim(),
                password,
                ...(showAdvanced
                    ? {
                          imapHost: imapHost.trim() || undefined,
                          imapPort: imapPort ? Number(imapPort) : undefined,
                          imapSecurity,
                          smtpHost: smtpHost.trim() || undefined,
                          smtpPort: smtpPort ? Number(smtpPort) : undefined,
                          smtpSecurity,
                      }
                    : {}),
            });
            setPassword("");
            setNotice(t.synced(r.synced));
            await loadStatus();
            onConnected?.();
        } catch (e) {
            setError((e as Error).message);
        } finally {
            setBusy(false);
        }
    }

    async function disconnect() {
        if (!apiOpts) return;
        setBusy(true);
        setError(null);
        try {
            await disconnectImap(apiOpts);
            await loadStatus();
        } catch (e) {
            setError((e as Error).message);
        } finally {
            setBusy(false);
        }
    }

    const wrapClass = variant === "page" ? "px-4 py-6 md:px-5" : "space-y-3";

    if (status?.connected) {
        return (
            <div className={wrapClass}>
                {!minimal && <h2 className="font-display mb-2 text-lg font-semibold">{t.title}</h2>}
                <p className="text-sm">
                    {t.connected}: <span className="font-medium">{status.address}</span>
                </p>
                <p className="mt-1 text-xs text-[var(--color-muted)]">
                    {status.imap_host}:{status.imap_port} · SMTP {status.smtp_host}:{status.smtp_port}
                </p>
                <button
                    type="button"
                    className="shinrai-btn shinrai-btn-ghost mt-4"
                    disabled={busy}
                    onClick={() => void disconnect()}
                >
                    {t.disconnect}
                </button>
                {error && (
                    <p className="mt-2 text-sm text-[var(--color-danger)]" role="alert">
                        {error}
                    </p>
                )}
            </div>
        );
    }

    return (
        <div className={wrapClass}>
            {!minimal && <h2 className="font-display mb-2 text-lg font-semibold">{t.title}</h2>}
            {!minimal && <p className="text-sm text-[var(--color-muted)]">{t.desc}</p>}

            <div className="mt-4 space-y-3">
                <label className="block text-left">
                    <span className="mb-1 block text-xs text-[var(--color-muted)]">{t.address}</span>
                    <input
                        type="email"
                        autoComplete="email"
                        className="shinrai-input w-full"
                        value={address}
                        onChange={(e) => setAddress(e.target.value)}
                        placeholder="you@example.co.jp"
                    />
                </label>
                <label className="block text-left">
                    <span className="mb-1 block text-xs text-[var(--color-muted)]">{t.password}</span>
                    <input
                        type="password"
                        autoComplete="off"
                        className="shinrai-input w-full"
                        value={password}
                        onChange={(e) => setPassword(e.target.value)}
                    />
                </label>

                <button
                    type="button"
                    className="text-xs text-[var(--color-accent)] underline"
                    onClick={() => setShowAdvanced((v) => !v)}
                >
                    {t.advanced}
                </button>

                {showAdvanced && (
                    <div className="grid grid-cols-2 gap-3 rounded-lg border border-[var(--line)] p-3">
                        <label className="block text-left">
                            <span className="mb-1 block text-xs text-[var(--color-muted)]">{t.imapHost}</span>
                            <input className="shinrai-input w-full" value={imapHost} onChange={(e) => setImapHost(e.target.value)} placeholder="imap.example.co.jp" />
                        </label>
                        <label className="block text-left">
                            <span className="mb-1 block text-xs text-[var(--color-muted)]">{t.imapPort}</span>
                            <input className="shinrai-input w-full" value={imapPort} onChange={(e) => setImapPort(e.target.value)} placeholder="993" inputMode="numeric" />
                        </label>
                        <label className="block text-left">
                            <span className="mb-1 block text-xs text-[var(--color-muted)]">IMAP {t.security}</span>
                            <select className="shinrai-input w-full" value={imapSecurity} onChange={(e) => setImapSecurity(e.target.value as "tls" | "starttls")}>
                                <option value="tls">{t.tls}</option>
                                <option value="starttls">{t.starttls}</option>
                            </select>
                        </label>
                        <div />
                        <label className="block text-left">
                            <span className="mb-1 block text-xs text-[var(--color-muted)]">{t.smtpHost}</span>
                            <input className="shinrai-input w-full" value={smtpHost} onChange={(e) => setSmtpHost(e.target.value)} placeholder="smtp.example.co.jp" />
                        </label>
                        <label className="block text-left">
                            <span className="mb-1 block text-xs text-[var(--color-muted)]">{t.smtpPort}</span>
                            <input className="shinrai-input w-full" value={smtpPort} onChange={(e) => setSmtpPort(e.target.value)} placeholder="587" inputMode="numeric" />
                        </label>
                        <label className="block text-left">
                            <span className="mb-1 block text-xs text-[var(--color-muted)]">SMTP {t.security}</span>
                            <select className="shinrai-input w-full" value={smtpSecurity} onChange={(e) => setSmtpSecurity(e.target.value as "tls" | "starttls")}>
                                <option value="tls">{t.tls}</option>
                                <option value="starttls">{t.starttls}</option>
                            </select>
                        </label>
                    </div>
                )}

                <button
                    type="button"
                    className="shinrai-btn shinrai-btn-primary"
                    disabled={busy || !apiOpts || !address.trim() || !password}
                    onClick={() => void connect()}
                >
                    {busy ? t.connecting : t.connect}
                </button>

                {!minimal && <p className="text-xs text-[var(--color-muted)]">{t.hint}</p>}
                {notice && <p className="text-sm text-[var(--color-accent)]">{notice}</p>}
                {error && (
                    <p className="text-sm text-[var(--color-danger)]" role="alert">
                        {error}
                    </p>
                )}
            </div>
        </div>
    );
}
