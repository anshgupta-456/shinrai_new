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
import type { ApprovalDraftView } from "@/components/approvals/ApprovalCard";
import { ChatComposer } from "@/components/chat/ChatComposer";
import { useApp } from "@/lib/app-context";
import { DOCK_OPEN_CHANGED_EVENT, DOCK_TOGGLE_EVENT, registerPageDock } from "@/lib/dockLauncher";
import { productPath } from "@/lib/product-routes";
import {
    getChatTurns,
    ingestFile,
    listChats,
    postDockTurn,
    renameChat,
    upsertChat,
    type ChatRow,
} from "@/lib/coreClient";
import { reduceTurnEvent } from "@/lib/turnReducer";
import { dockContextBanner } from "@/lib/dockContextBanner";
import { isDockPageChat } from "@/lib/hookChats";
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

/** A page surface that minted its draft without a model (the compose form:
 *  Core signs exactly what was typed) shows it where a dock ask would have —
 *  the page's dock opens on the draft's approval card. Nothing lands until the
 *  human seals that card. */
export function dockShowDraft(page: string, draft: ApprovalDraftView) {
    window.dispatchEvent(
        new CustomEvent("shinrai:dock-draft", { detail: { page, draft } }),
    );
}

interface AssistantDockProps {
    /** Stable page key — scopes this dock's conversation history. */
    page: string;
    /** Page-scoped context sent with the user's ask (selected thread, file,
     *  meeting…) as its own field: the BE fences it as untrusted data, since
     *  what is on screen was often written by someone else. Keep it short and
     *  factual. */
    context?: string | null;
    /** The document this page has PINNED (a selected answer sheet, source,
     *  file). Unlike `context` — which is prose the model may or may not act on
     *  — this is a structured hint the BE uses to scope retrieval to that one
     *  document. The BE validates it against the caller's namespace. */
    documentId?: string | null;
    /** A project page: Core answers from the project's own documents and files the chat in the project. */
    projectId?: string | null;
    suggestions: DockSuggestion[];
    /** The shell layout's dock. Every other dock is a page's own: it registers, and the shell's hides behind it. */
    shell?: boolean;
}

function emptyTurn(id: string, role: "user" | "assistant", content = ""): TraceTurn {
    return { id, role, content, drafts: [], citations: [], verifications: {}, planSteps: [] };
}

function newDockId(page: string): string {
    return `dock-${page}-${crypto.randomUUID().replace(/-/g, "").slice(0, 8)}`;
}

export function AssistantDock({ page, context, documentId, projectId, suggestions, shell = false }: AssistantDockProps) {
    const { session, product, messages, locale } = useApp();
    const router = useRouter();
    const [open, setOpen] = useState(false);
    const [wide, setWide] = useState(false);
    const [menuOpen, setMenuOpen] = useState(false);
    const [history, setHistory] = useState<ChatRow[]>([]);
    const [turns, setTurns] = useState<TraceTurn[]>([]);
    /** Which citation the reader has opened, if any — same shape the Assistant page uses. */
    const [activeSource, setActiveSource] = useState<{ turnId: string; ref: number } | null>(null);
    const [input, setInput] = useState("");
    const [busy, setBusy] = useState(false);
    const abortRef = useRef<AbortController | null>(null);
    const chatReady = useRef(false);
    const hydrated = useRef(false);
    const lastAsk = useRef<string>("");
    const [chatId, setChatId] = useState(() => newDockId(page));
    /** External-ask bridge (dockAsk) — ref escapes the early session return. */
    const externalAsk = useRef<(prompt: string) => void>(() => undefined);
    /** External-draft bridge (dockShowDraft) — same reason. */
    const externalDraft = useRef<(draft: ApprovalDraftView) => void>(() => undefined);

    // A page's own dock: while it is mounted the shell's dock stays hidden (lib/dockLauncher.ts — one dock per page).
    useEffect(() => (shell ? undefined : registerPageDock()), [shell]);

    useEffect(() => {
        const onAsk = (e: Event) => {
            const detail = (e as CustomEvent<{ page?: string; prompt?: string }>).detail;
            if (!detail?.prompt || detail.page !== page) return;
            externalAsk.current(detail.prompt);
        };
        const onDraft = (e: Event) => {
            const detail = (e as CustomEvent<{ page?: string; draft?: ApprovalDraftView }>).detail;
            if (!detail?.draft?.draft_id || detail.page !== page) return;
            externalDraft.current(detail.draft);
        };
        window.addEventListener("shinrai:dock-ask", onAsk);
        window.addEventListener("shinrai:dock-draft", onDraft);
        return () => {
            window.removeEventListener("shinrai:dock-ask", onAsk);
            window.removeEventListener("shinrai:dock-draft", onDraft);
        };
    }, [page]);

    useEffect(() => {
        window.dispatchEvent(
            new CustomEvent(DOCK_OPEN_CHANGED_EVENT, { detail: { open } }),
        );
    }, [open]);

    useEffect(() => {
        const onToggle = () => {
            if (open) setOpen(false);
            else void openDock();
        };
        window.addEventListener(DOCK_TOGGLE_EVENT, onToggle);
        return () => window.removeEventListener(DOCK_TOGGLE_EVENT, onToggle);
    }, [open]); // eslint-disable-line react-hooks/exhaustive-deps -- openDock is stable enough for toggle

    if (!session) return null;
    const opts = { token: session.token, product, locale };

    /** legacy single chat (`dock-email`) stays visible + resumable.
     *  hook:<route> records are deliberately excluded — E-019 surfaces them
     *  as a read-only inbox, not a resumable dock thread. */
    const isPageChat = (c: ChatRow) => isDockPageChat(c.chat_id, page);

    const hydrateTurns = async (id: string) => {
        try {
            const rows = await getChatTurns(opts, id);
            setTurns(
                rows.map((r) => ({
                    ...emptyTurn(`p_${r.seq}`, r.role === "user" ? "user" : "assistant", r.content ?? ""),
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

    /** Detach the in-flight stream from THIS dock before leaving the chat. The run
     *  itself keeps executing server-side (durable-run), so this is a clean local
     *  detach — it stops stale frames landing in the wrong chat's turn and clears
     *  the busy-lock (the audit's stale-stream-on-switch leak). */
    const detachStream = () => {
        abortRef.current?.abort();
        abortRef.current = null;
        setBusy(false);
    };

    const switchChat = async (id: string) => {
        setMenuOpen(false);
        if (id === chatId) return;
        detachStream();
        setChatId(id);
        chatReady.current = true;
        // An open citation belongs to a turn in the OTHER conversation; carrying
        // it across would point the overlay at a turn that is no longer rendered.
        setActiveSource(null);
        await hydrateTurns(id);
    };

    const newChat = () => {
        setMenuOpen(false);
        detachStream();
        setChatId(newDockId(page));
        setTurns([]);
        setActiveSource(null);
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
        try {
            abortRef.current = new AbortController();
            // The page context travels as its OWN field, never appended to the ask:
            // the BE fences it as untrusted data (an invite description or a mail
            // subject on screen is someone else's text, not the user's instruction).
            // The dock has no globe, so its turns never reach the web.
            await postDockTurn(
                { ...opts, signal: abortRef.current.signal },
                chatId,
                prompt,
                context ? context.slice(0, 6000) : null,
                (ev) => {
                    setTurns((prev) =>
                        prev.map((t) => (t.id === assistantId ? reduceTurnEvent(t, ev) : t)),
                    );
                },
                documentId,
                projectId,
            );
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

    externalDraft.current = (draft: ApprovalDraftView) => {
        // No turn ran: the draft was minted from the page's own form. Show its
        // approval card in the current conversation, awaiting the seal.
        setOpen(true);
        hydrated.current = true;
        setTurns((prev) => [
            ...prev,
            { ...emptyTurn(`d_${draft.draft_id}`, "assistant", messages.pendingApproval), drafts: [draft] },
        ]);
    };

    if (!open) return null;

    return (
        <aside
            className={`fixed right-0 top-[var(--shell-topbar-h)] bottom-0 z-50 flex w-full flex-col glass-panel border-l border-[var(--glass-border)] shadow-[var(--shadow-3)] transition-[max-width] duration-200 ${wide ? "max-w-2xl" : "max-w-md"}`}
            aria-label={messages.dockTitle}
        >
            <header className="relative flex shrink-0 items-center justify-between border-b border-[var(--line)] px-4 py-3">
                <h2 className="font-display text-base font-semibold">{messages.dockTitle}</h2>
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
                        activeSource={activeSource}
                        // TRUST, in the dock. This was `() => undefined`, so every
                        // [n] in a dock answer was a dead click and the bbox overlay
                        // never opened — on Grading and Exams, where the dock IS the
                        // workspace, the citation ladder simply did not exist. The
                        // Assistant page has always done this; the dock just never did.
                        onCitationClick={(turnId, ref) =>
                            setActiveSource((prev) =>
                                prev?.turnId === turnId && prev?.ref === ref ? null : { turnId, ref },
                            )
                        }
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
            <div className="border-t border-[var(--line)] p-3">
                <ChatComposer
                    value={input}
                    onChange={setInput}
                    onSubmit={() => {
                        const q = input.trim();
                        setInput("");
                        void ask(q);
                    }}
                    placeholder={messages.dockPlaceholder}
                    disabled={!opts}
                    busy={busy}
                    onStop={() => abortRef.current?.abort()}
                    api={opts}
                    name="dock-ask"
                    onAttach={
                        opts
                            ? async (file) => {
                                  const r = await ingestFile(opts, file);
                                  setInput(
                                      (prev) =>
                                          `${prev}${prev ? " " : ""}[${messages.attached}: ${file.name} — ${r.chunks_indexed} ${messages.chunks}] `,
                                  );
                              }
                            : undefined
                    }
                />
            </div>
        </aside>
    );
}
