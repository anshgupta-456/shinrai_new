"use client";

/**
 * ChatHistoryRail — chat list with search, date groups, rename, delete, new.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 * Desktop: persistent left rail inside the assistant page. Mobile (<md):
 * slide-over sheet, toggled by the page's history button.
 */
import { useApp } from "@/lib/app-context";
import { deleteChat, renameChat, type ChatRow } from "@/lib/coreClient";
import { chatQuestionLabel } from "@/lib/chatLabels";
import { useMemo, useState } from "react";

interface ChatHistoryRailProps {
    chats: ChatRow[];
    activeChatId: string | null;
    open: boolean;
    onClose: () => void;
    onSelect: (chatId: string) => void;
    onNewChat: () => void;
    onChanged: () => void;
}

function groupOf(updatedAt: string | undefined, now: Date): "today" | "thisWeek" | "earlier" {
    if (!updatedAt) return "earlier";
    const d = new Date(updatedAt);
    const startOfDay = new Date(now.getFullYear(), now.getMonth(), now.getDate());
    if (d >= startOfDay) return "today";
    const weekAgo = new Date(startOfDay);
    weekAgo.setDate(weekAgo.getDate() - 7);
    return d >= weekAgo ? "thisWeek" : "earlier";
}

export function ChatHistoryRail({
    chats,
    activeChatId,
    open,
    onClose,
    onSelect,
    onNewChat,
    onChanged,
}: ChatHistoryRailProps) {
    const { session, product, messages } = useApp();
    const [query, setQuery] = useState("");
    const [renaming, setRenaming] = useState<string | null>(null);
    const [renameValue, setRenameValue] = useState("");
    const [confirmDelete, setConfirmDelete] = useState<string | null>(null);

    const groups = useMemo(() => {
        const now = new Date();
        const q = query.trim().toLowerCase();
        const filtered = q
            ? chats.filter(
                  (c) =>
                      c.title.toLowerCase().includes(q) ||
                      (c.last_turn_preview ?? "").toLowerCase().includes(q),
              )
            : chats;
        const out: Record<"today" | "thisWeek" | "earlier", ChatRow[]> = {
            today: [],
            thisWeek: [],
            earlier: [],
        };
        for (const c of filtered) out[groupOf(c.updated_at, now)].push(c);
        return out;
    }, [chats, query]);

    if (!session) return null;
    const opts = { token: session.token, product };

    const doRename = async (chatId: string) => {
        const title = renameValue.trim();
        setRenaming(null);
        if (!title) return;
        try {
            await renameChat(opts, chatId, title);
            onChanged();
        } catch {
            /* surfaced by refresh showing old title */
        }
    };

    const doDelete = async (chatId: string) => {
        setConfirmDelete(null);
        try {
            await deleteChat(opts, chatId);
            onChanged();
            if (chatId === activeChatId) onNewChat();
        } catch {
            /* refresh keeps state honest */
        }
    };

    const sections: { key: "today" | "thisWeek" | "earlier"; label: string }[] = [
        { key: "today", label: messages.today },
        { key: "thisWeek", label: messages.thisWeek },
        { key: "earlier", label: messages.earlier },
    ];

    return (
        <>
            {open && (
                <button
                    type="button"
                    aria-label={messages.close}
                    className="fixed inset-0 z-30 bg-black/40 md:hidden"
                    onClick={onClose}
                />
            )}
            <aside
                className={`fixed inset-y-0 z-40 flex w-64 shrink-0 flex-col overflow-hidden glass-panel border-r border-[var(--glass-border)] transition-transform duration-200 max-md:left-0 md:static md:z-auto md:translate-x-0 ${
                    open ? "translate-x-0 shadow-[var(--shadow-3)]" : "-translate-x-full md:shadow-none"
                }`}
            >
                <div className="space-y-2 border-b border-[var(--line)] p-3">
                    <button
                        type="button"
                        className="shinrai-btn shinrai-btn-primary w-full"
                        onClick={() => {
                            onNewChat();
                            onClose();
                        }}
                    >
                        {messages.newChat}
                    </button>
                    <input
                        name="chat-search"
                        className="glass-input w-full rounded-lg px-3 py-2 text-sm"
                        placeholder={messages.searchChats}
                        aria-label={messages.searchChats}
                        value={query}
                        onChange={(e) => setQuery(e.target.value)}
                    />
                </div>
                <div className="flex-1 overflow-y-auto p-2">
                    {sections.map(({ key, label }) =>
                        groups[key].length === 0 ? null : (
                            <section key={key} className="mb-3">
                                <h3 className="px-2 pb-1 text-xs font-medium uppercase tracking-wide text-[var(--color-muted)]">
                                    {label}
                                </h3>
                                <ul className="space-y-0.5">
                                    {groups[key].map((c) => (
                                        <li key={c.chat_id} className="group relative">
                                            {renaming === c.chat_id ? (
                                                <input
                                                    autoFocus
                                                    className="w-full rounded-lg border border-[var(--accent)] bg-transparent px-2 py-1.5 text-sm"
                                                    value={renameValue}
                                                    onChange={(e) => setRenameValue(e.target.value)}
                                                    onBlur={() => void doRename(c.chat_id)}
                                                    onKeyDown={(e) => {
                                                        if (e.key === "Enter") void doRename(c.chat_id);
                                                        if (e.key === "Escape") setRenaming(null);
                                                    }}
                                                />
                                            ) : confirmDelete === c.chat_id ? (
                                                <div className="flex items-center gap-1 rounded-lg bg-[color-mix(in_srgb,var(--color-danger)_8%,transparent)] px-2 py-1.5 text-xs">
                                                    <span className="min-w-0 flex-1 truncate">
                                                        {messages.deleteChatConfirm}
                                                    </span>
                                                    <button
                                                        type="button"
                                                        className="font-semibold text-[var(--color-danger)]"
                                                        onClick={() => void doDelete(c.chat_id)}
                                                    >
                                                        {messages.deleteChat}
                                                    </button>
                                                    <button type="button" onClick={() => setConfirmDelete(null)}>
                                                        {messages.close}
                                                    </button>
                                                </div>
                                            ) : (
                                                <button
                                                    type="button"
                                                    onClick={() => {
                                                        onSelect(c.chat_id);
                                                        onClose();
                                                    }}
                                                    className={`w-full rounded-lg px-2 py-1.5 pr-14 text-left text-sm transition ${
                                                        c.chat_id === activeChatId
                                                            ? "bg-[color-mix(in_srgb,var(--accent)_12%,transparent)] text-[var(--accent)]"
                                                            : "hover:bg-[color-mix(in_srgb,var(--line)_50%,transparent)]"
                                                    }`}
                                                >
                                                    <span className="block truncate font-medium">
                                                        {chatQuestionLabel(c, messages.untitledChat)}
                                                    </span>
                                                    {c.last_turn_preview && (
                                                        <span className="block truncate text-xs text-[var(--color-muted)]">
                                                            {c.last_turn_preview}
                                                        </span>
                                                    )}
                                                </button>
                                            )}
                                            {renaming !== c.chat_id && confirmDelete !== c.chat_id && (
                                                <span className="absolute top-1.5 right-1 hidden gap-0.5 group-hover:flex">
                                                    <button
                                                        type="button"
                                                        aria-label={messages.renameChat}
                                                        className="rounded px-1 text-xs text-[var(--color-muted)] hover:text-[var(--fg)]"
                                                        onClick={() => {
                                                            setRenaming(c.chat_id);
                                                            setRenameValue(c.title);
                                                        }}
                                                    >
                                                        ✎
                                                    </button>
                                                    <button
                                                        type="button"
                                                        aria-label={messages.deleteChat}
                                                        className="rounded px-1 text-xs text-[var(--color-muted)] hover:text-[var(--color-danger)]"
                                                        onClick={() => setConfirmDelete(c.chat_id)}
                                                    >
                                                        🗑
                                                    </button>
                                                </span>
                                            )}
                                        </li>
                                    ))}
                                </ul>
                            </section>
                        ),
                    )}
                </div>
            </aside>
        </>
    );
}
