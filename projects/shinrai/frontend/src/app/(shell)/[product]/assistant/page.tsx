"use client";

import { AgentThread, type TraceTurn } from "@/components/trace/AgentThread";
import { ChatComposer } from "@/components/chat/ChatComposer";
import { ChatHistoryRail } from "@/components/chat/ChatHistoryRail";
import { toast } from "@/components/shell/Toast";
import { useApp } from "@/lib/app-context";
import {
    starterSuggestions,
    type AssistantSuggestion,
} from "@/lib/assistantSuggestions";
import {
    getChatTurns,
    getActiveRun,
    getSuggestions,
    ingestFile,
    listChats,
    postTurn,
    resumeRun,
    stopRun,
    upsertChat,
    type ChatRow,
} from "@/lib/coreClient";
import { reduceTurnEvent, uiControlOf } from "@/lib/turnReducer";
import { NavIconAssistant } from "@/components/ui/NavIcons";
import { useRouter, useSearchParams } from "next/navigation";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";

function newId() {
    return `chat_${crypto.randomUUID().replace(/-/g, "").slice(0, 16)}`;
}

function emptyTurn(id: string, role: "user" | "assistant", content = ""): TraceTurn {
    return {
        id,
        role,
        content,
        drafts: [],
        citations: [],
        verifications: {},
        planSteps: [],
    };
}

// A resumed run whose runtime died never emits run_finished — resumeRun would tail
// it forever, leaving the turn streaming:true and the composer locked (UI audit
// 2026-06-15). If no event arrives for this long, treat the run as orphaned, stop
// streaming + unlock. A live, progressing resume resets the timer on every event, so
// it is never cut short (a turn caps at ~10min server-side anyway).
const RESUME_IDLE_MS = 30_000;

export default function AssistantPage() {
    const { session, product, messages } = useApp();
    const router = useRouter();
    const searchParams = useSearchParams();
    const [chats, setChats] = useState<ChatRow[]>([]);
    const [chatId, setChatId] = useState<string | null>(null);
    const [turns, setTurns] = useState<TraceTurn[]>([]);
    const [input, setInput] = useState("");
    const [busy, setBusy] = useState(false);
    // Web access is opt-in PER conversation (on-prem-first): the 🌐 globe toggle.
    // Resets to OFF on every chat switch — nothing leaves the box unless flipped.
    const [webEnabled, setWebEnabled] = useState(false);
    const abortRef = useRef<AbortController | null>(null);
    // DURABLE-RUN: the live run_id (from run_started) so Stop can cancel the run
    // SERVER-side — since runs now survive disconnect, a local abort alone would
    // leave the run executing (and it would reappear on the next reconnect).
    const runIdRef = useRef<string | null>(null);
    const [railOpen, setRailOpen] = useState(false);
    const [activeSource, setActiveSource] = useState<{ turnId: string; ref: number } | null>(null);
    const [suggestions, setSuggestions] = useState<AssistantSuggestion[]>([]);

    const opts = session ? { token: session.token, product } : null;
    const heroSuggestions = useMemo(
        () => starterSuggestions(product, messages),
        [product, messages],
    );

    const refreshChats = useCallback(async () => {
        if (!opts) return [] as ChatRow[];
        const rows = await listChats(opts);
        setChats(rows);
        return rows;
    }, [session, product]); // eslint-disable-line react-hooks/exhaustive-deps

    /** Load a chat: select it + restore its persisted transcript. */
    const openChat = useCallback(
        async (id: string) => {
            if (!opts) return;
            setChatId(id);
            setActiveSource(null);
            setWebEnabled(false); // web is opt-in per conversation — start OFF
            try {
                const rows = await getChatTurns(opts, id);
                setTurns(
                    rows.map((r) => ({
                        ...emptyTurn(`p_${r.seq}`, r.role, r.content),
                        persona: r.persona || undefined,
                    })),
                );
            } catch {
                setTurns([]);
            }
            setSuggestions([]);
            if (opts) {
                void getSuggestions(opts, id)
                    .then((rows) => setSuggestions(rows.length > 0 ? rows : starterSuggestions(product, messages)))
                    .catch(() => setSuggestions(starterSuggestions(product, messages)));
            }
            // DURABLE-RUN: if a run is still executing for this chat (we navigated
            // away mid-turn or reloaded), reconnect and rebuild the in-flight turn
            // from the journal. after_seq=0 into a FRESH turn → the additive reducer
            // is idempotent (no doubling). Best-effort: failure just shows no resume.
            try {
                const active = await getActiveRun(opts, id);
                if (active) {
                    runIdRef.current = active.run_id;
                    const rid = `resume_${active.run_id}`;
                    setTurns((prev) => [
                        ...prev,
                        { ...emptyTurn(rid, "assistant"), persona: active.persona, streaming: true },
                    ]);
                    abortRef.current = new AbortController();
                    const ac = abortRef.current;
                    // zombie-run guard: unlock if the resume goes idle (no events) —
                    // re-armed on every event so a live resume is never cut short.
                    let idle: ReturnType<typeof setTimeout>;
                    const armIdle = () => {
                        clearTimeout(idle);
                        idle = setTimeout(() => {
                            ac.abort();
                            runIdRef.current = null;
                            setTurns((prev) => prev.map((t) => (t.id === rid ? { ...t, streaming: false } : t)));
                        }, RESUME_IDLE_MS);
                    };
                    armIdle();
                    void resumeRun(
                        { token: opts.token, product, signal: ac.signal },
                        id,
                        active.run_id,
                        0,
                        (ev) => {
                            armIdle(); // progress → reset the idle guard
                            if (uiControlOf(ev)) return;
                            setTurns((prev) => prev.map((t) => (t.id === rid ? reduceTurnEvent(t, ev) : t)));
                        },
                    )
                        .catch(() => {
                            setTurns((prev) => prev.map((t) => (t.id === rid ? { ...t, streaming: false } : t)));
                        })
                        .finally(() => clearTimeout(idle));
                }
            } catch {
                /* reconnect is best-effort — the live path is unaffected */
            }
        },
        [session, product], // eslint-disable-line react-hooks/exhaustive-deps
    );

    const startNewChat = useCallback(async () => {
        if (!opts) return;
        const id = newId();
        await upsertChat(opts, { chat_id: id, title: "" }).catch(() => undefined);
        setTurns([]);
        setChatId(id);
        setWebEnabled(false); // web is opt-in per conversation — start OFF
        setSuggestions(starterSuggestions(product, messages));
        void refreshChats();
    }, [refreshChats, session, product]); // eslint-disable-line react-hooks/exhaustive-deps

    useEffect(() => {
        const prefill = sessionStorage.getItem("shinrai.composer.prefill");
        if (prefill) {
            setInput(prefill);
            sessionStorage.removeItem("shinrai.composer.prefill");
        }
    }, []);

    useEffect(() => {
        if (!session) return;
        const requested = searchParams.get("chat");
        void (async () => {
            const rows = await refreshChats();
            if (requested && rows.some((c) => c.chat_id === requested)) {
                await openChat(requested);
            } else if (rows.length > 0) {
                await openChat(rows[0].chat_id);
            } else {
                await startNewChat();
            }
        })().catch(() => setChatId(newId()));
    }, [session, product]); // eslint-disable-line react-hooks/exhaustive-deps

    // Follow an IN-PAGE ?chat= change (e.g. a dock deep-link) — the mount effect
    // above only fires on session/product. Without this, the conversation would not
    // switch AND webEnabled would leak across chats (openChat resets it to OFF).
    const requestedChat = searchParams.get("chat");
    useEffect(() => {
        if (!session || !requestedChat || requestedChat === chatId) return;
        if (!chats.some((c) => c.chat_id === requestedChat)) return;
        void openChat(requestedChat);
    }, [requestedChat, session, chats, chatId, openChat]);

    const onDraftResolved = useCallback((turnId: string, draftId: string) => {
        setTurns((prev) =>
            prev.map((t) =>
                t.id === turnId
                    ? { ...t, drafts: t.drafts.filter((d) => d.draft_id !== draftId) }
                    : t,
            ),
        );
    }, []);

    const dispatchMessage = async (userText: string, opts?: { truncateBeforeTurnId?: string }) => {
        if (!session || !chatId || !userText.trim() || busy) return;
        const text = userText.trim();
        setBusy(true);

        const assistantId = `a_${Date.now()}`;
        setTurns((prev) => {
            let base = prev;
            if (opts?.truncateBeforeTurnId) {
                const idx = prev.findIndex((t) => t.id === opts.truncateBeforeTurnId);
                if (idx >= 0) base = prev.slice(0, idx);
            }
            return [
                ...base,
                emptyTurn(`u_${Date.now()}`, "user", text),
                { ...emptyTurn(assistantId, "assistant"), streaming: true },
            ];
        });
        setActiveSource(null);

        const current = chats.find((c) => c.chat_id === chatId);
        if (!current || !current.title) {
            void upsertChat(
                { token: session.token, product },
                { chat_id: chatId, title: text.slice(0, 40) },
            )
                .then(() => refreshChats())
                .catch(() => undefined);
        }

        try {
            abortRef.current = new AbortController();
            await postTurn(
                { token: session.token, product, signal: abortRef.current.signal },
                chatId,
                text,
                (ev) => {
                    if (ev.type === "run_started" && typeof ev.run_id === "string") {
                        runIdRef.current = ev.run_id; // for server-side Stop
                    }
                    const ui = uiControlOf(ev);
                    if (ui) {
                        if (ui.action === "toast" && ui.target) toast(ui.target);
                        if (ui.action === "navigate" && ui.target) router.push(ui.target);
                        if (ui.action === "refetch") void refreshChats();
                        return;
                    }
                    setTurns((prev) =>
                        prev.map((t) => (t.id === assistantId ? reduceTurnEvent(t, ev) : t)),
                    );
                },
                webEnabled,
            );
            void refreshChats();
            void getSuggestions({ token: session.token, product }, chatId)
                .then((rows) => setSuggestions(rows.length > 0 ? rows : starterSuggestions(product, messages)))
                .catch(() => undefined);
        } catch (err) {
            if (err instanceof DOMException && err.name === "AbortError") {
                setTurns((prev) =>
                    prev.map((t) =>
                        t.id === assistantId ? { ...t, streaming: false } : t,
                    ),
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

    const send = async () => {
        if (!input.trim()) return;
        const userText = input.trim();
        setInput("");
        await dispatchMessage(userText);
    };

    return (
        <div className="flex h-full min-h-0 min-w-0">
            <ChatHistoryRail
                chats={chats}
                activeChatId={chatId}
                open={railOpen}
                onClose={() => setRailOpen(false)}
                onSelect={(id) => void openChat(id)}
                onNewChat={() => void startNewChat()}
                onChanged={() => void refreshChats()}
            />
            <section className="flex h-full min-h-0 min-w-0 flex-1 flex-col">
                <div className="flex items-center gap-2 border-b border-[var(--line)] px-4 py-2 md:hidden">
                    <button
                        type="button"
                        className="shinrai-btn shinrai-btn-ghost px-2 text-xs"
                        onClick={() => setRailOpen(true)}
                    >
                        {messages.chatHistory}
                    </button>
                </div>
                <div className="min-h-0 flex-1 overflow-y-auto px-4 py-6 md:px-8">
                    {turns.length === 0 && !busy && (
                        <div className="flex h-full flex-col items-center justify-center gap-6 px-4">
                            <div className="rounded-full bg-[color-mix(in_srgb,var(--accent)_8%,transparent)] p-4 text-[var(--accent)]">
                                <NavIconAssistant className="h-14 w-14" />
                            </div>
                            <div className="text-center">
                                <p className="font-display text-2xl font-semibold tracking-tight">{messages.heroPrompt}</p>
                                <p className="mt-2 max-w-md text-sm text-[var(--color-muted)]">{messages.heroSubline}</p>
                            </div>
                            <div className="flex max-w-2xl flex-wrap justify-center gap-2 stagger-in">
                                {heroSuggestions.map((s) => (
                                    <button
                                        key={s.label}
                                        type="button"
                                        className="shinrai-btn shinrai-btn-ghost shinrai-card-interactive text-sm"
                                        disabled={busy}
                                        onClick={() => void dispatchMessage(s.prompt)}
                                    >
                                        {s.label}
                                    </button>
                                ))}
                            </div>
                        </div>
                    )}
                    <AgentThread
                        turns={turns}
                        activeSource={activeSource}
                        onCitationClick={(turnId, ref) =>
                            setActiveSource((prev) =>
                                prev?.turnId === turnId && prev?.ref === ref ? null : { turnId, ref },
                            )
                        }
                        onDraftResolved={onDraftResolved}
                        onRetry={(turnId) => {
                            const idx = turns.findIndex((t) => t.id === turnId);
                            const prevUser = [...turns.slice(0, idx)].reverse().find((t) => t.role === "user");
                            if (prevUser) {
                                setInput(prevUser.content);
                            }
                        }}
                        onEditUserTurn={(turnId, newContent) => {
                            void dispatchMessage(newContent, { truncateBeforeTurnId: turnId });
                        }}
                        interactionDisabled={busy}
                    />
                </div>
                <div className="glass-panel shrink-0 border-t border-[var(--glass-border)] px-4 py-4 md:px-8">
                    {turns.length > 0 && suggestions.length > 0 && (
                        <div className="mb-2 flex flex-wrap gap-1.5">
                            {suggestions.map((s) => (
                                <button
                                    key={s.label}
                                    type="button"
                                    className="shinrai-btn shinrai-btn-ghost px-2.5 py-1 text-xs"
                                    disabled={busy}
                                    onClick={() => void dispatchMessage(s.prompt)}
                                >
                                    {s.label}
                                </button>
                            ))}
                        </div>
                    )}
                    <ChatComposer
                        value={input}
                        onChange={setInput}
                        onSubmit={() => void send()}
                        placeholder={messages.composerPlaceholder}
                        disabled={!chatId}
                        busy={busy}
                        webEnabled={webEnabled}
                        onToggleWeb={() => setWebEnabled((v) => !v)}
                        onStop={() => {
                            // Cancel the run SERVER-side (it survives a mere disconnect now),
                            // then drop the local stream. Both best-effort.
                            if (opts && chatId && runIdRef.current) {
                                void stopRun(opts, chatId, runIdRef.current);
                            }
                            abortRef.current?.abort();
                        }}
                        api={opts}
                        onAttach={
                            session
                                ? async (file) => {
                                      const r = await ingestFile({ token: session.token, product }, file);
                                      setInput(
                                          (prev) =>
                                              `${prev}${prev ? " " : ""}[${messages.attached}: ${file.name} — ${r.chunks_indexed} ${messages.chunks}] `,
                                      );
                                  }
                                : undefined
                        }
                    />
                </div>
            </section>
        </div>
    );
}
