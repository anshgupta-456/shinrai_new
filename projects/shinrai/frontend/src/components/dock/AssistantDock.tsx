"use client";

/**
 * AssistantDock — the Gemini-in-Gmail pattern, SHINRAI-grade (founder directive
 * 2026-06-11): a docked contextual AI panel on every cockpit. Page-scoped
 * context + suggestion chips + ask-composer; answers reuse the full turn
 * machinery (SSE trace, approval cards with the hanko stamp, citations) — so a
 * dock suggestion is a GOVERNED ACTION, not just text.
 * P9: each page agent keeps its OWN conversation history (list/switch/resume/
 * new via the ⋮ menu), hydrated from the BE turns store on reopen.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 */
import { AgentThread, type TraceTurn } from "@/components/trace/AgentThread";
import { HankoSeal } from "@/components/brand/HankoSeal";
import { useApp } from "@/lib/app-context";
import { productPath } from "@/lib/product-routes";
import {
    getChatTurns,
    ingestFile,
    listChats,
    postTurn,
    renameChat,
    upsertChat,
    type ChatRow,
} from "@/lib/coreClient";
import { reduceTurnEvent } from "@/lib/turnReducer";
import { dockContextBanner } from "@/lib/dockContextBanner";
import { useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";

export interface DockSuggestion {
    label: string;
    prompt: string;
}

/** Page surfaces (compose modal, reply button, new-event form) hand a
 *  structured ask to their page's dock agent — the answer arrives as a
 *  governed turn (mint → ApprovalCard), never a direct write. */
export function dockAsk(page: string, prompt: string) {
    window.dispatchEvent(
        new CustomEvent("shinrai:dock-ask", { detail: { page, prompt } }),
    );
}

interface AssistantDockProps {
    /** Stable page key — scopes this dock's conversation history. */
    page: string;
    /** Page-scoped context injected under the user's ask (selected thread,
     *  file, meeting…). Keep it short and factual. */
    context?: string | null;
    suggestions: DockSuggestion[];
}

function emptyTurn(id: string, role: "user" | "assistant", content = ""): TraceTurn {
    return { id, role, content, drafts: [], citations: [], verifications: {}, planSteps: [] };
}

function newDockId(page: string): string {
    return `dock-${page}-${crypto.randomUUID().replace(/-/g, "").slice(0, 8)}`;
}

export function AssistantDock({ page, context, suggestions }: AssistantDockProps) {
    const { session, product, messages } = useApp();
    const router = useRouter();
    const [open, setOpen] = useState(false);
    const [wide, setWide] = useState(false);
    const [menuOpen, setMenuOpen] = useState(false);
    const [history, setHistory] = useState<ChatRow[]>([]);
    const [attaching, setAttaching] = useState(false);
    const [turns, setTurns] = useState<TraceTurn[]>([]);
    const [input, setInput] = useState("");
    const [busy, setBusy] = useState(false);
    const abortRef = useRef<AbortController | null>(null);
    const chatReady = useRef(false);
    const hydrated = useRef(false);
    const lastAsk = useRef<string>("");
    const [chatId, setChatId] = useState(() => newDockId(page));
    /** External-ask bridge (dockAsk) — ref escapes the early session return. */
    const externalAsk = useRef<(prompt: string) => void>(() => undefined);

    useEffect(() => {
        const onAsk = (e: Event) => {
            const detail = (e as CustomEvent<{ page?: string; prompt?: string }>).detail;
            if (!detail?.prompt || detail.page !== page) return;
            externalAsk.current(detail.prompt);
        };
        window.addEventListener("shinrai:dock-ask", onAsk);
        return () => window.removeEventListener("shinrai:dock-ask", onAsk);
    }, [page]);

    if (!session) return null;
    const opts = { token: session.token, product };

    /** legacy single chat (`dock-email`) stays visible + resumable */
    const isPageChat = (c: ChatRow) =>
        c.chat_id === `dock-${page}` || c.chat_id.startsWith(`dock-${page}-`);

    const hydrateTurns = async (id: string) => {
        try {
            const rows = await getChatTurns(opts, id);
            setTurns(
                rows.map((r) => ({
                    ...emptyTurn(`p_${r.seq}`, r.role === "user" ? "user" : "assistant", r.content),
                    persona: r.persona || undefined,
                })),
            );
        } catch {
            setTurns([]);
        }
    };

    const openDock = async () => {
        setOpen(true);
        if (hydrated.current) return;
        hydrated.current = true;
        // resume the most recent conversation for this page, if any
        try {
            const mine = (await listChats(opts)).filter(isPageChat);
            setHistory(mine);
            if (mine.length > 0) {
                setChatId(mine[0].chat_id);
                chatReady.current = true;
                await hydrateTurns(mine[0].chat_id);
            }
        } catch {
            /* fresh chat stays */
        }
    };

    const switchChat = async (id: string) => {
        setMenuOpen(false);
        if (id === chatId) return;
        setChatId(id);
        chatReady.current = true;
        await hydrateTurns(id);
    };

    const newChat = () => {
        setMenuOpen(false);
        setChatId(newDockId(page));
        setTurns([]);
        chatReady.current = false;
    };

    const refreshHistory = async () => {
        try {
            setHistory((await listChats(opts)).filter(isPageChat));
        } catch {
            /* keep stale list */
        }
    };

    const ask = async (prompt: string) => {
        if (busy || !prompt.trim()) return;
        lastAsk.current = prompt;
        setBusy(true);
        const firstAsk = !chatReady.current;
        if (firstAsk) {
            await upsertChat(opts, { chat_id: chatId, title: `✦ ${page}` }).catch(() => undefined);
            chatReady.current = true;
        }
        const assistantId = `a_${Date.now()}`;
        setTurns((prev) => [
            ...prev,
            emptyTurn(`u_${Date.now()}`, "user", prompt),
            { ...emptyTurn(assistantId, "assistant"), streaming: true },
        ]);
        const message = context
            ? `${prompt}\n\n----- ${messages.dockContextLabel} -----\n${context.slice(0, 6000)}`
            : prompt;
        try {
            abortRef.current = new AbortController();
            await postTurn({ ...opts, signal: abortRef.current.signal }, chatId, message, (ev) => {
                setTurns((prev) =>
                    prev.map((t) => (t.id === assistantId ? reduceTurnEvent(t, ev) : t)),
                );
            });
            if (firstAsk) {
                // distinguishable history entries (the assistant-page pattern)
                await renameChat(opts, chatId, `✦ ${prompt.slice(0, 40)}`).catch(() => undefined);
                void refreshHistory();
            }
        } catch (err) {
            if (err instanceof DOMException && err.name === "AbortError") {
                setTurns((prev) =>
                    prev.map((t) => (t.id === assistantId ? { ...t, streaming: false } : t)),
                );
                setBusy(false);
                return;
            }
            setTurns((prev) =>
                prev.map((t) =>
                    t.id === assistantId
                        ? {
                              ...t,
                              error:
                                  err instanceof Error ? err.message : messages.runtimeUnavailable,
                              streaming: false,
                          }
                        : t,
                ),
            );
        } finally {
            setBusy(false);
        }
    };

    const onDraftResolved = (turnId: string, draftId: string) => {
        setTurns((prev) =>
            prev.map((t) =>
                t.id === turnId
                    ? { ...t, drafts: t.drafts.filter((d) => d.draft_id !== draftId) }
                    : t,
            ),
        );
    };

    externalAsk.current = (prompt: string) => {
        // Open without resuming history: a purposeful ask starts (or continues)
        // the current conversation; ask() upserts the chat when needed.
        setOpen(true);
        hydrated.current = true;
        void refreshHistory();
        void ask(prompt);
    };

    if (!open) {
        return (
            <button
                type="button"
                aria-label={messages.dockOpen}
                onClick={() => void openDock()}
                className="shinrai-card shinrai-card-interactive fixed right-4 bottom-4 z-50 flex items-center gap-2 px-3 py-2 text-sm font-medium"
            >
                <HankoSeal size={16} />
                {messages.dockOpen}
            </button>
        );
    }

    return (
        <aside
            className={`fixed right-0 top-[var(--shell-topbar-h)] bottom-0 z-50 flex w-full flex-col glass-panel border-l border-[var(--glass-border)] shadow-[var(--shadow-3)] transition-[max-width] duration-200 ${wide ? "max-w-2xl" : "max-w-md"}`}
            aria-label={messages.dockTitle}
        >
            <header className="relative flex shrink-0 items-center justify-between border-b border-[var(--line)] px-4 py-3">
                <div className="flex items-center gap-2">
                    <HankoSeal size={16} />
                    <h2 className="font-display text-base font-semibold">{messages.dockTitle}</h2>
                </div>
                <div className="flex items-center gap-1">
                    <button
                        type="button"
                        aria-label={messages.dockContinueInAssistant}
                        title={messages.dockContinueInAssistant}
                        className="shinrai-btn shinrai-btn-ghost px-2 text-xs"
                        onClick={() =>
                            router.push(
                                `${productPath(product, "assistant")}?chat=${encodeURIComponent(chatId)}`,
                            )
                        }
                    >
                        ↗
                    </button>
                    <button
                        type="button"
                        aria-label={wide ? messages.dockSide : messages.dockWide}
                        title={wide ? messages.dockSide : messages.dockWide}
                        className="shinrai-btn shinrai-btn-ghost px-2 text-xs"
                        onClick={() => setWide((w) => !w)}
                    >
                        {wide ? "⇥" : "⇤"}
                    </button>
                    <button
                        type="button"
                        aria-label={messages.menu}
                        className="shinrai-btn shinrai-btn-ghost px-2 text-xs"
                        onClick={() => {
                            setMenuOpen((m) => !m);
                            void refreshHistory();
                        }}
                    >
                        ⋮
                    </button>
                    <button
                        type="button"
                        aria-label={messages.close}
                        className="shinrai-btn shinrai-btn-ghost px-2 text-xs"
                        onClick={() => setOpen(false)}
                    >
                        ×
                    </button>
                </div>
                {menuOpen && (
                    <div className="shinrai-card absolute top-full right-2 z-50 mt-1 max-h-80 w-64 overflow-y-auto p-1 text-sm shadow-[var(--shadow-2)]">
                        <button
                            type="button"
                            className="w-full rounded px-3 py-2 text-left font-medium hover:bg-[color-mix(in_srgb,var(--line)_50%,transparent)]"
                            onClick={newChat}
                        >
                            ＋ {messages.newChat}
                        </button>
                        {history.length > 0 && (
                            <p className="px-3 pt-2 pb-1 text-xs font-medium tracking-wide text-[var(--color-muted)] uppercase">
                                {messages.dockHistory}
                            </p>
                        )}
                        {history.map((c) => (
                            <button
                                key={c.chat_id}
                                type="button"
                                className={`w-full truncate rounded px-3 py-2 text-left hover:bg-[color-mix(in_srgb,var(--line)_50%,transparent)] ${c.chat_id === chatId ? "bg-[color-mix(in_srgb,var(--accent)_10%,transparent)]" : ""}`}
                                onClick={() => void switchChat(c.chat_id)}
                            >
                                {c.title || messages.untitledChat}
                            </button>
                        ))}
                    </div>
                )}
            </header>
            {context && (
                <p
                    className="border-b border-[var(--line)] bg-[color-mix(in_srgb,var(--color-gold)_8%,transparent)] px-4 py-2 text-xs leading-snug text-[var(--fg)]"
                    title={context.split("\n")[0]}
                >
                    {dockContextBanner(context, page, messages)}
                </p>
            )}
            <div className="min-h-0 flex-1 overflow-y-auto p-4" onClick={() => setMenuOpen(false)}>
                {turns.length === 0 ? (
                    <div className="space-y-2">
                        <p className="text-sm text-[var(--color-muted)]">{messages.dockEmpty}</p>
                        <div className="flex flex-wrap gap-2">
                            {suggestions.map((s) => (
                                <button
                                    key={s.label}
                                    type="button"
                                    className="shinrai-btn shinrai-btn-ghost text-xs"
                                    disabled={busy}
                                    onClick={() => void ask(s.prompt)}
                                >
                                    {s.label}
                                </button>
                            ))}
                        </div>
                    </div>
                ) : (
                    <AgentThread
                        turns={turns}
                        activeCitationRef={null}
                        onCitationClick={() => undefined}
                        onDraftResolved={onDraftResolved}
                        onRetry={() => void ask(lastAsk.current)}
                    />
                )}
            </div>
            {turns.length > 0 && (
                <div className="flex flex-wrap gap-1.5 border-t border-[var(--line)] px-4 py-2">
                    {suggestions.slice(0, 3).map((s) => (
                        <button
                            key={s.label}
                            type="button"
                            className="shinrai-btn shinrai-btn-ghost px-2 py-1 text-xs"
                            disabled={busy}
                            onClick={() => void ask(s.prompt)}
                        >
                            {s.label}
                        </button>
                    ))}
                </div>
            )}
            <form
                className="flex gap-2 border-t border-[var(--line)] p-3"
                onSubmit={(e) => {
                    e.preventDefault();
                    const q = input.trim();
                    setInput("");
                    void ask(q);
                }}
            >
                <label
                    className="shinrai-btn shinrai-btn-ghost cursor-pointer px-2"
                    aria-label={messages.attachFile}
                    title={messages.attachFile}
                >
                    {attaching ? <span className="shinrai-spinner" aria-hidden /> : "＋"}
                    <input
                        type="file"
                        name="dock-attachment"
                        hidden
                        disabled={attaching || busy}
                        onChange={(e) => {
                            const f = e.target.files?.[0];
                            e.target.value = "";
                            if (!f) return;
                            setAttaching(true);
                            void ingestFile(opts, f)
                                .then((r) =>
                                    setInput(
                                        (prev) =>
                                            `${prev}${prev ? " " : ""}[${messages.attached}: ${f.name} — ${r.chunks_indexed} ${messages.chunks}] `,
                                    ),
                                )
                                .catch(() => undefined)
                                .finally(() => setAttaching(false));
                        }}
                    />
                </label>
                <input
                    name="dock-ask"
                    className="glass-input min-w-0 flex-1 rounded-lg px-3 py-2 text-sm"
                    placeholder={messages.dockPlaceholder}
                    aria-label={messages.dockPlaceholder}
                    value={input}
                    onChange={(e) => setInput(e.target.value)}
                    disabled={busy}
                />
                {busy ? (
                    <button
                        type="button"
                        className="shinrai-btn px-3"
                        style={{ background: "var(--color-danger)", color: "white" }}
                        onClick={() => abortRef.current?.abort()}
                        aria-label={messages.stop}
                    >
                        ■
                    </button>
                ) : (
                    <button
                        type="submit"
                        className="shinrai-btn shinrai-btn-primary px-3"
                        disabled={!input.trim()}
                    >
                        {messages.send}
                    </button>
                )}
            </form>
        </aside>
    );
}
