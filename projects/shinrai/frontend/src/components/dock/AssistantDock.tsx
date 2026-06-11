"use client";

/**
 * AssistantDock — the Gemini-in-Gmail pattern, SHINRAI-grade (founder directive
 * 2026-06-11): a docked contextual AI panel on every cockpit. Page-scoped
 * context + suggestion chips + ask-composer; answers reuse the full turn
 * machinery (SSE trace, approval cards with the hanko stamp, citations) — so a
 * dock suggestion is a GOVERNED ACTION, not just text.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 */
import { AgentThread, type TraceTurn } from "@/components/trace/AgentThread";
import { HankoSeal } from "@/components/brand/HankoSeal";
import { useApp } from "@/lib/app-context";
import { postTurn, upsertChat } from "@/lib/coreClient";
import { reduceTurnEvent } from "@/lib/turnReducer";
import { useRef, useState } from "react";

export interface DockSuggestion {
    label: string;
    prompt: string;
}

interface AssistantDockProps {
    /** Stable page key — keeps one dock conversation per page. */
    page: string;
    /** Page-scoped context injected under the user's ask (selected thread,
     *  file, meeting…). Keep it short and factual. */
    context?: string | null;
    suggestions: DockSuggestion[];
}

function emptyTurn(id: string, role: "user" | "assistant", content = ""): TraceTurn {
    return { id, role, content, drafts: [], citations: [], verifications: {}, planSteps: [] };
}

export function AssistantDock({ page, context, suggestions }: AssistantDockProps) {
    const { session, product, messages } = useApp();
    const [open, setOpen] = useState(false);
    const [turns, setTurns] = useState<TraceTurn[]>([]);
    const [input, setInput] = useState("");
    const [busy, setBusy] = useState(false);
    const chatReady = useRef(false);
    const chatId = `dock-${page}`;

    if (!session) return null;
    const opts = { token: session.token, product };

    const ask = async (prompt: string) => {
        if (busy || !prompt.trim()) return;
        setBusy(true);
        if (!chatReady.current) {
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
            await postTurn(opts, chatId, message, (ev) => {
                setTurns((prev) =>
                    prev.map((t) => (t.id === assistantId ? reduceTurnEvent(t, ev) : t)),
                );
            });
        } catch (err) {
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

    if (!open) {
        return (
            <button
                type="button"
                aria-label={messages.dockOpen}
                onClick={() => setOpen(true)}
                className="shinrai-card shinrai-card-interactive fixed right-4 bottom-4 z-40 flex items-center gap-2 px-3 py-2 text-sm font-medium"
            >
                <HankoSeal size={16} />
                {messages.dockOpen}
            </button>
        );
    }

    return (
        <aside
            className="fixed inset-y-0 right-0 z-40 flex w-full max-w-md flex-col border-l border-[var(--line)] bg-[var(--surface)] shadow-[var(--shadow-3)]"
            aria-label={messages.dockTitle}
        >
            <header className="flex items-center justify-between border-b border-[var(--line)] px-4 py-3">
                <div className="flex items-center gap-2">
                    <HankoSeal size={16} />
                    <h2 className="font-display text-base font-semibold">{messages.dockTitle}</h2>
                </div>
                <button
                    type="button"
                    aria-label={messages.close}
                    className="shinrai-btn shinrai-btn-ghost px-2 text-xs"
                    onClick={() => setOpen(false)}
                >
                    ×
                </button>
            </header>
            {context && (
                <p className="border-b border-[var(--line)] bg-[color-mix(in_srgb,var(--color-gold)_8%,transparent)] px-4 py-2 text-xs text-[var(--color-muted)]">
                    {messages.dockContextNote}
                </p>
            )}
            <div className="min-h-0 flex-1 overflow-y-auto p-4">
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
                <input
                    name="dock-ask"
                    className="min-w-0 flex-1 rounded-lg border border-[var(--line)] bg-transparent px-3 py-2 text-sm"
                    placeholder={messages.dockPlaceholder}
                    aria-label={messages.dockPlaceholder}
                    value={input}
                    onChange={(e) => setInput(e.target.value)}
                    disabled={busy}
                />
                <button
                    type="submit"
                    className="shinrai-btn shinrai-btn-primary px-3"
                    disabled={busy || !input.trim()}
                >
                    {messages.send}
                </button>
            </form>
        </aside>
    );
}
