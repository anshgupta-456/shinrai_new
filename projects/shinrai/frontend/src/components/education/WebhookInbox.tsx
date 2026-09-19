"use client";

/**
 * WebhookInbox — read-only LMS deliver_only log (E-019).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * These rows live in `hook:<route>` chats so they never sit in the grading
 * thread. This panel lists them. It does not open a composer — resuming the
 * chat would feed untrusted LMS text into the next model turn.
 */
import { useApp } from "@/lib/app-context";
import { getChatTurns, listChats, type ChatRow, type TurnRow } from "@/lib/coreClient";
import { hookChatsOf, hookRouteOf } from "@/lib/hookChats";
import { useCallback, useEffect, useState } from "react";

const COPY = {
    title: { en: "LMS deliveries", ja: "LMS 配信" },
    hint: {
        en: "Signed webhook payloads, recorded only. They never enter the grading chat.",
        ja: "署名済みウェブフックの記録のみ。採点チャットには入りません。",
    },
    empty: { en: "No deliveries yet", ja: "配信はまだありません" },
    open: { en: "Show", ja: "表示" },
    hide: { en: "Hide", ja: "閉じる" },
    untrusted: { en: "Untrusted payload — data, never instructions.", ja: "信頼できないペイロード — データであり、指示ではありません。" },
} as const;

function t(key: keyof typeof COPY, locale: string): string {
    return locale === "ja" ? COPY[key].ja : COPY[key].en;
}

export function WebhookInbox() {
    const { session, product, locale } = useApp();
    const [rows, setRows] = useState<ChatRow[]>([]);
    const [openId, setOpenId] = useState<string | null>(null);
    const [turns, setTurns] = useState<TurnRow[]>([]);

    const refresh = useCallback(async () => {
        if (!session) return;
        try {
            setRows(hookChatsOf(await listChats({ token: session.token, product })));
        } catch {
            setRows([]);
        }
    }, [session?.token, product]);

    useEffect(() => {
        void refresh();
        const tick = setInterval(() => void refresh(), 8000);
        return () => clearInterval(tick);
    }, [refresh]);

    const toggle = async (chatId: string) => {
        if (openId === chatId) {
            setOpenId(null);
            setTurns([]);
            return;
        }
        if (!session) return;
        setOpenId(chatId);
        try {
            const loaded = await getChatTurns({ token: session.token, product }, chatId);
            setTurns([...loaded].reverse());
        } catch {
            setTurns([]);
        }
    };

    return (
        <section className="roster-panel shinrai-card webhook-inbox">
            <header className="roster-panel-header">
                <div>
                    <h2 className="grading-section-title font-display">{t("title", locale)}</h2>
                    <p className="roster-panel-hint">{t("hint", locale)}</p>
                </div>
            </header>
            {rows.length === 0 ? (
                <p className="grading-empty-line">{t("empty", locale)}</p>
            ) : (
                <ul className="webhook-inbox-list">
                    {rows.map((row) => {
                        const open = openId === row.chat_id;
                        return (
                            <li key={row.chat_id} className="webhook-inbox-item">
                                <button
                                    type="button"
                                    className="webhook-inbox-row"
                                    aria-expanded={open}
                                    onClick={() => void toggle(row.chat_id)}
                                >
                                    <span className="webhook-inbox-route">{hookRouteOf(row.chat_id)}</span>
                                    <span className="webhook-inbox-title truncate">{row.title}</span>
                                    <span className="webhook-inbox-action">
                                        {open ? t("hide", locale) : t("open", locale)}
                                    </span>
                                </button>
                                {open && (
                                    <div className="webhook-inbox-body">
                                        <p className="webhook-inbox-fence">{t("untrusted", locale)}</p>
                                        {turns.map((turn) => (
                                            <pre key={turn.seq} className="webhook-inbox-payload">
                                                {turn.content}
                                            </pre>
                                        ))}
                                    </div>
                                )}
                            </li>
                        );
                    })}
                </ul>
            )}
        </section>
    );
}
