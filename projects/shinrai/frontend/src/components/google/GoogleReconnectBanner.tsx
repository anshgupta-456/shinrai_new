"use client";

/**
 * GoogleReconnectBanner — says so when the stored Google login has stopped working, with a button that reconnects it.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Google revokes logins, and an app in "Testing" status gets 7-day ones. The account row stays, so Email, Calendar and
 * Meetings kept saying "connected" (the account's address in the header) while nothing new had synced for days. Core's
 * GET /agent/oauth/google/status already asks Google and answers `login_expired`; this banner shows it where the mail and
 * the calendar are. It renders nothing while the login works, and nothing when the status cannot be read.
 */
import { useEffect, useState } from "react";
import { AlertTriangle } from "lucide-react";
import { useGoogleMailConnect } from "@/components/mail/MailProviderConnectCard";
import { getGoogleStatus, type ApiOptions } from "@/lib/coreClient";
import { googleLoginExpired } from "@/lib/googleConnection";

export function GoogleReconnectBanner({
    apiOpts,
    locale,
    className = "",
}: {
    apiOpts: ApiOptions | null | undefined;
    locale: string;
    className?: string;
}) {
    const ja = locale === "ja";
    const [expired, setExpired] = useState(false);
    const { connect, busy, error } = useGoogleMailConnect(apiOpts);

    useEffect(() => {
        if (!apiOpts) return;
        let cancelled = false;
        getGoogleStatus(apiOpts)
            .then((s) => { if (!cancelled) setExpired(googleLoginExpired(s)); })
            .catch(() => { if (!cancelled) setExpired(false); });
        return () => { cancelled = true; };
    }, [apiOpts]);

    if (!expired) return null;
    return (
        <div
            role="alert"
            className={`flex flex-wrap items-center gap-3 rounded-2xl border border-amber-200 bg-amber-50/90 px-4 py-3 text-sm text-amber-900 shadow-sm ${className}`}
        >
            <AlertTriangle className="h-4 w-4 shrink-0 text-amber-600" aria-hidden />
            <div className="min-w-0 flex-1">
                <p className="font-medium">
                    {ja ? "Google のログインの有効期限が切れています。" : "Your Google login has expired."}
                </p>
                <p className="text-amber-800/90">
                    {ja
                        ? "新しいメール・予定・Meet の文字起こしは同期されていません。表示されているのは前回までに同期した内容です。"
                        : "New mail, calendar events and Meet transcripts are not syncing. What you see is what was synced before."}
                </p>
                {error && <p className="mt-1 text-rose-700">{error}</p>}
            </div>
            <button
                type="button"
                onClick={() => void connect()}
                disabled={busy}
                className="shrink-0 rounded-lg bg-amber-600 px-3 py-1.5 text-xs font-semibold text-white shadow-sm hover:bg-amber-700 disabled:opacity-60"
            >
                {ja ? "Google を再接続" : "Reconnect Google"}
            </button>
        </div>
    );
}
