"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import { PageCommandCenter } from "@/components/agent/PageCommandCenter";
import { GoogleConnectPanel } from "@/components/google/GoogleConnectPanel";
import { ImapConnectPanel } from "@/components/imap/ImapConnectPanel";
import { PageHeader } from "@/components/ui/PageHeader";
import { useApp } from "@/lib/app-context";
import type { ThemeMode } from "@/lib/app-context";
import type { Locale } from "@/lib/i18n";
import { languageName } from "@/lib/localeNames";
import { disconnectGoogle, getGoogleStatus, type GoogleStatus } from "@/lib/coreClient";

export default function SettingsPage() {
    const { messages, session, product, locale, setLocale, theme, setTheme } = useApp();
    const [google, setGoogle] = useState<GoogleStatus | null>(null);
    const [busy, setBusy] = useState(false);
    const [toast, setToast] = useState<string | null>(null);
    const education = product === "education";
    const factory = product === "factory";

    // render-loop CLASS guard (2026-06-11/12 gotcha): apiOpts must be
    // referentially stable or every effect depending on it refetches forever
    const apiOpts = useMemo(
        () => (session ? { token: session.token, product } : null),
        [session?.token, product],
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

    const googleConnected = google?.connected ?? false;
    const googleEmail = googleConnected ? google?.email : undefined;
    const workspaceValue = education
        ? messages.settingsCommandWorkspaceEducationValue
        : factory
          ? messages.settingsCommandWorkspaceFactoryValue
        : messages.settingsCommandWorkspaceCorporateValue;
    const workspaceDetail = education
        ? messages.settingsCommandWorkspaceEducationDetail
        : factory
          ? messages.settingsCommandWorkspaceFactoryDetail
        : messages.settingsCommandWorkspaceCorporateDetail;
    const connectorValue = googleConnected
        ? messages.settingsCommandConnectorsConnectedValue
        : education
          ? messages.settingsCommandConnectorsOptionalValue
          : messages.settingsCommandConnectorsReadyValue;
    const connectorDetail = googleConnected
        ? googleEmail
            ? messages.settingsCommandConnectorsConnectedDetail.replace("{email}", googleEmail)
            : messages.settingsCommandConnectorsConnectedNoEmailDetail
        : education
          ? messages.settingsCommandConnectorsEducationDetail
          : factory
            ? messages.settingsCommandConnectorsFactoryDetail
          : messages.settingsCommandConnectorsCorporateDetail;

    return (
        <div className="flex h-full min-h-0 flex-col">
            <PageHeader title={messages.settings} subtitle={factory ? undefined : messages.settingsSubtitle} />
            <div className="min-h-0 flex-1 overflow-y-auto">
                <div className="mx-auto flex w-full max-w-6xl flex-col gap-4 p-4 md:p-5">
                    {toast && (
                        <p className="shinrai-card px-4 py-2 text-sm" role="status">
                            {toast}
                        </p>
                    )}

                    {!factory && (
                        <PageCommandCenter
                            title={messages.settingsCommandCenter}
                            items={[
                                {
                                    label: messages.settingsCommandWorkspace,
                                    value: workspaceValue,
                                    detail: workspaceDetail,
                                    state: "ready",
                                },
                                {
                                    label: messages.settingsCommandConnectors,
                                    value: connectorValue,
                                    detail: connectorDetail,
                                    state: googleConnected ? "ready" : education ? "waiting" : "attention",
                                },
                                {
                                    label: messages.settingsCommandData,
                                    value: messages.settingsCommandDataValue,
                                    detail: messages.settingsCommandDataDetail,
                                    state: "ready",
                                },
                            ]}
                        />
                    )}

                    <section className="grid gap-4 lg:grid-cols-[minmax(0,1.35fr)_minmax(320px,0.65fr)]">
                        <div className="shinrai-card min-w-0 p-4 md:p-5">
                            <div className="mb-4 flex flex-col gap-2 md:flex-row md:items-start md:justify-between">
                                <div>
                                    <h2 className="text-sm font-semibold">
                                        {education
                                            ? messages.settingsEducationIntegrations
                                            : factory
                                              ? messages.settingsFactoryIntegrations
                                            : messages.settingsCorporateIntegrations}
                                    </h2>
                                    {!factory && (
                                        <p className="mt-1 max-w-2xl text-sm leading-relaxed text-[var(--color-muted)]">
                                            {education
                                                ? messages.educationIntegrationHint
                                                : messages.corporateIntegrationHint}
                                        </p>
                                    )}
                                </div>
                                <span className="w-fit rounded-full border border-[var(--line)] px-2.5 py-1 text-xs font-medium text-[var(--color-muted)]">
                                    {education
                                        ? messages.settingsWorkspaceBadgeEducation
                                        : factory
                                          ? messages.settingsWorkspaceBadgeFactory
                                        : messages.settingsWorkspaceBadgeCorporate}
                                </span>
                            </div>

                            {!education && (
                                <div className="grid gap-3 xl:grid-cols-2">
                                    <section className="rounded-lg border border-[var(--line)] bg-[var(--bg)] p-4">
                                        <ConnectorHeader
                                            title={messages.settingsConnectorGoogle}
                                            detail={factory ? undefined : messages.settingsGoogleCardDetail}
                                            status={
                                                googleConnected
                                                    ? messages.googleConnected
                                                    : messages.googleNotConnected
                                            }
                                            connected={googleConnected}
                                        />
                                        {googleConnected ? (
                                            <ConnectedGoogleAccount
                                                email={googleEmail}
                                                busy={busy}
                                                disconnect={disconnect}
                                                messages={messages}
                                            />
                                        ) : (
                                            <GoogleConnectPanel
                                                description={factory ? "" : messages.connectMailProviderCta}
                                                variant="card"
                                                minimal={factory}
                                            />
                                        )}
                                    </section>
                                    <section className="rounded-lg border border-[var(--line)] bg-[var(--bg)] p-4">
                                        <ConnectorHeader
                                            title={messages.settingsConnectorImap}
                                            detail={factory ? undefined : messages.settingsImapCardDetail}
                                        />
                                        <ImapConnectPanel variant="card" minimal={factory} />
                                    </section>
                                </div>
                            )}

                            {education && (
                                <details className="rounded-lg border border-[var(--line)] bg-[var(--bg)] p-4">
                                    <summary className="cursor-pointer select-none text-sm font-medium">
                                        {messages.settingsOptionalIntegrations}
                                    </summary>
                                    <div className="mt-4 grid gap-3 xl:grid-cols-2">
                                        <section className="rounded-lg border border-[var(--line)] p-4">
                                            <ConnectorHeader
                                                title={messages.settingsConnectorGoogle}
                                                detail={messages.settingsGoogleCardDetail}
                                                status={
                                                    googleConnected
                                                        ? messages.googleConnected
                                                        : messages.googleNotConnected
                                                }
                                                connected={googleConnected}
                                            />
                                            {googleConnected ? (
                                                <ConnectedGoogleAccount
                                                    email={googleEmail}
                                                    busy={busy}
                                                    disconnect={disconnect}
                                                    messages={messages}
                                                />
                                            ) : (
                                                <GoogleConnectPanel
                                                    description={messages.connectMailProviderCta}
                                                    variant="card"
                                                />
                                            )}
                                        </section>
                                        <section className="rounded-lg border border-[var(--line)] p-4">
                                            <ConnectorHeader
                                                title={messages.settingsConnectorImap}
                                                detail={messages.settingsImapCardDetail}
                                            />
                                            <ImapConnectPanel variant="card" />
                                        </section>
                                    </div>
                                </details>
                            )}
                        </div>

                        <div className="flex min-w-0 flex-col gap-4">
                            {!factory && (
                                <section className="shinrai-card p-4 md:p-5">
                                    <h2 className="text-sm font-semibold">{messages.settingsPrivacyTitle}</h2>
                                    <p className="mt-2 text-sm leading-relaxed text-[var(--color-muted)]">
                                        {messages.settingsPrivacyNote}
                                    </p>
                                    <dl className="mt-4 space-y-3 text-sm">
                                        <SettingProof
                                            label={messages.settingsPrivacyDataLocal}
                                            detail={messages.settingsPrivacyDataLocalDetail}
                                        />
                                        <SettingProof
                                            label={messages.settingsPrivacyMoatTitle}
                                            detail={messages.settingsPrivacyMoatDetail}
                                        />
                                        <SettingProof
                                            label={messages.settingsPrivacySeparationTitle}
                                            detail={messages.settingsPrivacySeparationDetail}
                                        />
                                    </dl>
                                </section>
                            )}

                            <section className="shinrai-card p-4 md:p-5">
                                <div className="mb-4">
                                    <h2 className="text-sm font-semibold">{messages.settingsPreferences}</h2>
                                    {!factory && (
                                        <p className="mt-1 text-sm text-[var(--color-muted)]">
                                            {messages.settingsPreferencesDetail}
                                        </p>
                                    )}
                                </div>
                                <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-1">
                                    <label className="block text-sm">
                                        <span className="mb-1.5 block font-medium">{messages.locale}</span>
                                        <select
                                            className="shinrai-field"
                                            value={locale}
                                            onChange={(e) => setLocale(e.target.value as Locale)}
                                        >
                                            <option value="en">{languageName(locale, "en")}</option>
                                            <option value="ja">{languageName(locale, "ja")}</option>
                                        </select>
                                        {!factory && (
                                            <span className="mt-1.5 block text-xs text-[var(--color-muted)]">
                                                {messages.settingsLanguageDetail}
                                            </span>
                                        )}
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
                                        {!factory && (
                                            <span className="mt-1.5 block text-xs text-[var(--color-muted)]">
                                                {messages.settingsThemeDetail}
                                            </span>
                                        )}
                                    </label>
                                </div>
                            </section>
                        </div>
                    </section>
                </div>
            </div>
        </div>
    );
}

function ConnectorHeader({
    title,
    detail,
    status,
    connected = false,
}: {
    title: string;
    detail?: string;
    status?: string;
    connected?: boolean;
}) {
    return (
        <div className="mb-3 flex items-start justify-between gap-3">
            <div className="min-w-0">
                <h3 className="text-sm font-semibold">{title}</h3>
                {detail && (
                    <p className="mt-1 text-xs leading-relaxed text-[var(--color-muted)]">{detail}</p>
                )}
            </div>
            {status && (
                <span
                    className={`shrink-0 rounded-full px-2 py-0.5 text-xs font-medium ${
                        connected
                            ? "bg-[var(--color-success)]/15 text-[var(--color-success)]"
                            : "bg-[var(--color-gold)]/15 text-[var(--color-gold)]"
                    }`}
                >
                    {status}
                </span>
            )}
        </div>
    );
}

function ConnectedGoogleAccount({
    email,
    busy,
    disconnect,
    messages,
}: {
    email?: string;
    busy: boolean;
    disconnect: () => Promise<void>;
    messages: ReturnType<typeof useApp>["messages"];
}) {
    return (
        <div>
            {email && (
                <p className="mb-3 break-all text-sm text-[var(--color-muted)]">
                    {messages.settingsConnectedAs}: <span className="font-medium text-[var(--fg)]">{email}</span>
                </p>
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
    );
}

function SettingProof({ label, detail }: { label: string; detail: string }) {
    return (
        <div className="rounded-lg border border-[var(--line)] bg-[var(--bg)] p-3">
            <dt className="text-xs font-medium uppercase tracking-wide text-[var(--color-muted)]">
                {label}
            </dt>
            <dd className="mt-1 text-sm leading-snug text-[var(--fg)]">{detail}</dd>
        </div>
    );
}
