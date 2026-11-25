"use client";

/**
 * MeetRecorderCard — the browser extension that records a Google Meet when Google is not transcribing it.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 */
import { Mic } from "lucide-react";
import { useApp } from "@/lib/app-context";
import type { RecorderExtensionState } from "@/lib/useRecorderExtension";

type Props = RecorderExtensionState & { connect(): Promise<void>; disconnect(): Promise<void> };

export function MeetRecorderCard(p: Props) {
    const { product, locale } = useApp();
    const ja = locale === "ja";
    if (product !== "corporate" || p.installed === null) return null;

    const title = ja ? "Meet レコーダー（ブラウザ拡張）" : "Meet recorder (browser extension)";
    let body: string;
    let action: { label: string; run: () => void } | null = null;
    let tone = "text-slate-500";

    if (!p.installed) {
        body = ja
            ? "Google が文字起こししない会議（個人の Gmail や、文字起こしがオフの会議）を、Meet のタブ内で「録音する」を一度押すだけで録音します（画面共有ダイアログなし）。Chrome / Edge で chrome://extensions →「デベロッパー モード」→「パッケージ化されていない拡張機能を読み込む」→ projects/shinrai/extension/meet-recorder を選んでください。"
            : "Records Google Meets that Google does not transcribe (a personal Gmail, or transcription off) with one “Record” click inside the Meet tab — no screen-share dialog. In Chrome / Edge: chrome://extensions → Developer mode → Load unpacked → projects/shinrai/extension/meet-recorder.";
    } else if (!p.paired) {
        body = ja
            ? "拡張機能が見つかりました。SHINRAI に接続してください（「Google Meet に参加」または「この Meet を録音」を押したときにも自動で接続されます）。"
            : "Extension found. Connect it to SHINRAI (it is also connected for you when you press “Join Google Meet” or “Record this Meet”).";
        action = { label: ja ? "Meet レコーダーを接続" : "Connect the Meet recorder", run: () => void p.connect() };
        tone = "text-amber-600";
    } else {
        body = ja
            ? `接続中（${p.email}）。通話に参加すると、Google が文字起こし（または Gemini がメモ）をしていない場合のみ「録音しますか？」が表示されます。「録音する」を押すと Meet のタブで録音され、終了後に自動で文字起こし・議事録に反映されます。Google Workspace で Google が文字起こしした会議は、その文字起こしが取り込まれます。`
            : `Connected (${p.email}). In the call you are asked once — only when Google is not transcribing (or Gemini taking notes). Press “Record” and it records from the Meet tab, then transcribes by itself and the minutes follow. Meetings Google transcribes on a Workspace account bring in Google's transcript instead.`;
        action = { label: ja ? "接続を解除" : "Disconnect", run: () => void p.disconnect() };
        tone = "text-emerald-600";
    }

    return (
        <section className="mb-6 rounded-xl border border-slate-200/70 bg-white px-4 py-3 shadow-sm" aria-label={title}>
            <div className="flex flex-wrap items-start gap-3">
                <Mic className={`mt-0.5 h-4 w-4 shrink-0 ${tone}`} aria-hidden />
                <div className="min-w-0 flex-1">
                    <h2 className="text-sm font-semibold text-slate-800">{title}</h2>
                    <p className="mt-0.5 text-xs text-slate-600">{body}</p>
                    {p.error && (
                        <p className="mt-1 text-xs text-rose-600">
                            {ja ? "接続できませんでした：" : "Could not connect: "}
                            {p.error === "origin_not_allowed"
                                ? ja
                                    ? "この SHINRAI のアドレスが拡張機能に登録されていません（拡張機能の設定で追加）。"
                                    : "this SHINRAI address is not added in the extension's settings."
                                : p.error}
                        </p>
                    )}
                </div>
                {action && (
                    <button
                        type="button"
                        onClick={action.run}
                        disabled={p.busy}
                        className="rounded-md border border-slate-200 px-2.5 py-1 text-xs font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-50"
                    >
                        {p.busy ? (ja ? "接続中…" : "Connecting…") : action.label}
                    </button>
                )}
            </div>
        </section>
    );
}
