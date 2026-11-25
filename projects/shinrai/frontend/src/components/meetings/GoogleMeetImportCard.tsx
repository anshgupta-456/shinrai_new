"use client";

/**
 * GoogleMeetImportCard — whether Google Meet's own transcripts are being brought in, and a way to check now.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * The background sync imports them about every 10 minutes (BE lib/google/meetTranscripts.ts). Each state says what the
 * person can do about it; a meeting Google did not transcribe is still covered by recording the Meet tab above.
 */
import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { Video } from "lucide-react";
import { useApp } from "@/lib/app-context";
import { getGoogleMeetStatus, importGoogleMeetNow, type GoogleMeetImportStatus } from "@/lib/coreClient";

const TEXT: Record<GoogleMeetImportStatus["state"], { en: string; ja: string }> = {
    ok: {
        en: "On. After each Google Workspace meeting with “Transcripts” on — or “Take notes with Gemini” with “Also start a transcript” — Google's transcript (who said what) is brought in here automatically. Gemini's notes alone stay in Google Docs and are not brought in.",
        ja: "オン。「文字起こし」をオンにした Google Workspace の会議（または「Gemini でメモを取る」で「文字起こしも開始」を選んだ会議）は、終了後に Google の文字起こし（誰が何を話したか）が自動で取り込まれます。Gemini のメモだけの場合は Google ドキュメントに残り、取り込まれません。",
    },
    not_connected: {
        en: "Connect your Google account to bring in Google Meet transcripts.",
        ja: "Google アカウントを接続すると、Google Meet の文字起こしを取り込めます。",
    },
    needs_permission: {
        en: "Reconnect Google once to allow reading Meet transcripts (a new read-only permission).",
        ja: "Meet の文字起こしを読む許可（読み取り専用）のため、Google を一度再接続してください。",
    },
    api_disabled: {
        en: "Your Google Cloud project has not enabled the Google Meet REST API. Enable it, then press Check now.",
        ja: "Google Cloud プロジェクトで Google Meet REST API が有効になっていません。有効にしてから「今すぐ確認」を押してください。",
    },
    unavailable: {
        en: "Google returned no transcripts. Personal Gmail accounts do not get Meet transcripts — the SHINRAI Meet recorder extension records those meetings instead (“Record this Meet”, or “Record” inside the Meet tab).",
        ja: "Google から文字起こしが返りませんでした。個人の Gmail アカウントには Meet の文字起こしがありません。代わりに SHINRAI Meet レコーダー拡張機能で録音してください（「この Meet を録音」または Meet タブ内の「録音する」）。",
    },
    personal_account: {
        en: "Your connected Google account is a personal one: Google does not transcribe its meetings, so there is nothing to bring in. The SHINRAI Meet recorder extension records them instead (“Record this Meet”, or “Record” inside the Meet tab). Connect a Google Workspace account to use Google's own transcripts.",
        ja: "接続中の Google アカウントは個人アカウントのため、Google は会議を文字起こししません（取り込むものがありません）。代わりに SHINRAI Meet レコーダー拡張機能で録音してください（「この Meet を録音」または Meet タブ内の「録音する」）。Google の文字起こしを使うには Google Workspace アカウントを接続してください。",
    },
    off: { en: "Off.", ja: "オフ。" },
};

export function GoogleMeetImportCard() {
    const { session, product, locale } = useApp();
    const [status, setStatus] = useState<GoogleMeetImportStatus | null>(null);
    const [busy, setBusy] = useState(false);
    const ja = locale === "ja";

    const load = useCallback(async () => {
        if (!session) return;
        try {
            setStatus(await getGoogleMeetStatus({ token: session.token, product }));
        } catch {
            setStatus(null);
        }
    }, [session, product]);

    useEffect(() => {
        void load();
    }, [load]);

    if (!session || product !== "corporate" || !status || status.state === "off") return null;

    const checkNow = async () => {
        setBusy(true);
        try {
            setStatus(await importGoogleMeetNow({ token: session.token, product }));
        } catch {
            /* keep the last status */
        } finally {
            setBusy(false);
        }
    };
    const checked = status.checked_at
        ? new Date(status.checked_at).toLocaleTimeString(ja ? "ja-JP" : "en-US", { hour: "2-digit", minute: "2-digit" })
        : null;
    const text = TEXT[status.state];
    const tone =
        status.state === "ok" ? "text-emerald-600" : status.state === "unavailable" || status.state === "personal_account" ? "text-slate-500" : "text-amber-600";

    return (
        <section className="mb-6 rounded-xl border border-slate-200/70 bg-white px-4 py-3 shadow-sm" aria-label={ja ? "Google Meet の文字起こし" : "Google Meet transcripts"}>
            <div className="flex flex-wrap items-start gap-3">
                <Video className={`mt-0.5 h-4 w-4 shrink-0 ${tone}`} aria-hidden />
                <div className="min-w-0 flex-1">
                    <h2 className="text-sm font-semibold text-slate-800">{ja ? "Google Meet の文字起こし" : "Google Meet transcripts"}</h2>
                    <p className="mt-0.5 text-xs text-slate-600">{ja ? text.ja : text.en}</p>
                    {(status.state === "needs_permission" || status.state === "not_connected") && (
                        <Link href={`/${product}/settings`} className="mt-1 inline-block text-xs font-medium text-indigo-600 hover:underline">
                            {ja ? "設定で Google を接続 →" : "Connect Google in Settings →"}
                        </Link>
                    )}
                    {status.last_imported.length > 0 && (
                        <ul className="mt-2 space-y-0.5 text-xs text-slate-500">
                            {status.last_imported.slice(0, 3).map((m) => (
                                <li key={`${m.meeting_id}-${m.at}`}>
                                    {ja ? "取り込み済み: " : "Imported: "}
                                    <span className="text-slate-700">{m.title}</span>
                                </li>
                            ))}
                        </ul>
                    )}
                </div>
                <div className="flex items-center gap-2">
                    {checked && <span className="text-[11px] text-slate-400">{ja ? `確認 ${checked}` : `Checked ${checked}`}</span>}
                    <button
                        type="button"
                        onClick={() => void checkNow()}
                        disabled={busy}
                        className="rounded-md border border-slate-200 px-2.5 py-1 text-xs font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-50"
                    >
                        {busy ? (ja ? "確認中…" : "Checking…") : ja ? "今すぐ確認" : "Check now"}
                    </button>
                </div>
            </div>
        </section>
    );
}
