"use client";

import { AgentThread, type TraceTurn } from "@/components/trace/AgentThread";
import { SourcesPanel } from "@/components/sources/SourcesPanel";
import { ChatHistoryRail } from "@/components/chat/ChatHistoryRail";
import { toast } from "@/components/shell/Toast";
import { useApp } from "@/lib/app-context";
import {
    getChatTurns,
    getSuggestions,
    listChats,
    postTurn,
    upsertChat,
    type ChatRow,
} from "@/lib/coreClient";
import { ingestFile } from "@/lib/coreClient";
import { reduceTurnEvent, uiControlOf } from "@/lib/turnReducer";
import type { AnswerCitation, CitationVerification } from "@core-events";
import { HankoSeal } from "@/components/brand/HankoSeal";
import { useRouter, useSearchParams } from "next/navigation";
import { useCallback, useEffect, useState, useRef } from "react";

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

export default function AssistantPage() {
    const { session, product, messages } = useApp();
    const router = useRouter();
    const searchParams = useSearchParams();
    const [chats, setChats] = useState<ChatRow[]>([]);
    const [chatId, setChatId] = useState<string | null>(null);
    const [turns, setTurns] = useState<TraceTurn[]>([]);
    const [input, setInput] = useState("");
    const [busy, setBusy] = useState(false);
    const abortRef = useRef<AbortController | null>(null);
    const [railOpen, setRailOpen] = useState(false);
    const [attaching, setAttaching] = useState(false);
    const [activeCitationRef, setActiveCitationRef] = useState<number | null>(null);
    const [latestCitations, setLatestCitations] = useState<AnswerCitation[]>([]);
    const [latestVerifications, setLatestVerifications] = useState<
        Record<number, CitationVerification>
    >({});
    const [latestTrustScores, setLatestTrustScores] = useState<Record<number, number>>({});
    const [suggestions, setSuggestions] = useState<string[]>([]);

    const opts = session ? { token: session.token, product } : null;
    const heroSuggestions =
        product === "education"
            ? [messages.heroEdu1, messages.heroEdu2, messages.heroEdu3]
            : [messages.heroCorp1, messages.heroCorp2, messages.heroCorp3];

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
            setLatestCitations([]);
            setLatestVerifications({});
            setLatestTrustScores({});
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
                void getSuggestions(opts, id).then(setSuggestions).catch(() => undefined);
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

    const onDraftResolved = useCallback((turnId: string, draftId: string) => {
        setTurns((prev) =>
            prev.map((t) =>
                t.id === turnId
                    ? { ...t, drafts: t.drafts.filter((d) => d.draft_id !== draftId) }
                    : t,
            ),
        );
    }, []);

    const send = async () => {
        if (!session || !chatId || !input.trim() || busy) return;
        const userText = input.trim();
        setInput("");
        setBusy(true);

        const assistantId = `a_${Date.now()}`;
        setTurns((prev) => [
            ...prev,
            emptyTurn(`u_${Date.now()}`, "user", userText),
            { ...emptyTurn(assistantId, "assistant"), streaming: true },
        ]);
        setLatestCitations([]);
        setLatestVerifications({});
        setLatestTrustScores({});

        // auto-title on the chat's first message
        const current = chats.find((c) => c.chat_id === chatId);
        if (!current || !current.title) {
            void upsertChat(
                { token: session.token, product },
                { chat_id: chatId, title: userText.slice(0, 40) },
            )
                .then(() => refreshChats())
                .catch(() => undefined);
        }

        try {
            abortRef.current = new AbortController();
            await postTurn(
                { token: session.token, product, signal: abortRef.current.signal },
                chatId,
                userText,
                (ev) => {
                const ui = uiControlOf(ev);
                if (ui) {
                    if (ui.action === "toast" && ui.target) toast(ui.target);
                    if (ui.action === "navigate" && ui.target) router.push(ui.target);
                    if (ui.action === "refetch") void refreshChats();
                    return;
                }
                // side panels track the latest assistant sources
                if (ev.type === "agent_sources" && Array.isArray(ev.citations)) {
                    setLatestCitations(ev.citations as AnswerCitation[]);
                }
                if (
                    ev.type === "citation_verification" &&
                    typeof ev.ref === "number" &&
                    typeof ev.status === "string"
                ) {
                    const ref = ev.ref;
                    setLatestVerifications((prev) => ({
                        ...prev,
                        [ref]: ev.status as CitationVerification,
                    }));
                    if (typeof ev.trust_score === "number") {
                        const score = ev.trust_score;
                        setLatestTrustScores((prev) => ({ ...prev, [ref]: score }));
                    }
                }
                setTurns((prev) =>
                    prev.map((t) => (t.id === assistantId ? reduceTurnEvent(t, ev) : t)),
                );
                },
            );
            void refreshChats();
            void getSuggestions({ token: session.token, product }, chatId)
                .then(setSuggestions)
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
                            <div className="rounded-full bg-[color-mix(in_srgb,var(--accent)_8%,transparent)] p-4">
                                <HankoSeal size={56} />
                            </div>
                            <div className="text-center">
                                <p className="font-display text-2xl font-semibold tracking-tight">{messages.heroPrompt}</p>
                                <p className="mt-2 max-w-md text-sm text-[var(--color-muted)]">{messages.heroSubline}</p>
                            </div>
                            <div className="flex max-w-2xl flex-wrap justify-center gap-2 stagger-in">
                                {heroSuggestions.map((q) => (
                                    <button
                                        key={q}
                                        type="button"
                                        className="shinrai-btn shinrai-btn-ghost shinrai-card-interactive text-sm"
                                        onClick={() => setInput(q)}
                                    >
                                        {q}
                                    </button>
                                ))}
                            </div>
                        </div>
                    )}
                    <AgentThread
                        turns={turns}
                        activeCitationRef={activeCitationRef}
                        onCitationClick={setActiveCitationRef}
                        onDraftResolved={onDraftResolved}
                        onRetry={(turnId) => {
                            const idx = turns.findIndex((t) => t.id === turnId);
                            const prevUser = [...turns.slice(0, idx)].reverse().find((t) => t.role === "user");
                            if (prevUser) {
                                setInput(prevUser.content);
                            }
                        }}
                    />
                </div>
                <div className="glass-panel shrink-0 border-t border-[var(--glass-border)] px-4 py-4 md:px-8">
                    {turns.length > 0 && suggestions.length > 0 && (
                        <div className="mb-2 flex flex-wrap gap-1.5">
                            {suggestions.map((q) => (
                                <button
                                    key={q}
                                    type="button"
                                    className="shinrai-btn shinrai-btn-ghost px-2.5 py-1 text-xs"
                                    disabled={busy}
                                    onClick={() => setInput(q)}
                                >
                                    {q}
                                </button>
                            ))}
                        </div>
                    )}
                    <form
                        className="flex gap-2"
                        onSubmit={(e) => {
                            e.preventDefault();
                            void send();
                        }}
                    >
                        <label
                            className="shinrai-btn shinrai-btn-ghost cursor-pointer px-3"
                            aria-label={messages.attachFile}
                            title={messages.attachFile}
                        >
                            {attaching ? <span className="shinrai-spinner" aria-hidden /> : "📎"}
                            <input
                                type="file"
                                name="attachment"
                                hidden
                                disabled={attaching || busy}
                                onChange={(e) => {
                                    const f = e.target.files?.[0];
                                    e.target.value = "";
                                    if (!f || !session) return;
                                    setAttaching(true);
                                    void ingestFile({ token: session.token, product }, f)
                                        .then((r) =>
                                            setInput(
                                                (prev) =>
                                                    `${prev}${prev ? " " : ""}[${messages.attached}: ${f.name} — ${r.chunks_indexed} ${messages.chunks}] `,
                                            ),
                                        )
                                        .catch(() => toast(messages.ingestFailed))
                                        .finally(() => setAttaching(false));
                                }}
                            />
                        </label>
                        <input
                            name="composer"
                            className="glass-input min-w-0 flex-1 rounded-xl px-4 py-3 text-sm"
                            placeholder={messages.composerPlaceholder}
                            aria-label={messages.composerPlaceholder}
                            value={input}
                            onChange={(e) => setInput(e.target.value)}
                            disabled={busy || !chatId}
                        />
                        {busy ? (
                            <button
                                type="button"
                                className="shinrai-btn px-5"
                                style={{ background: "var(--color-danger)", color: "white" }}
                                onClick={() => abortRef.current?.abort()}
                                aria-label={messages.stop}
                            >
                                ■ {messages.stop}
                            </button>
                        ) : (
                            <button
                                type="submit"
                                className="shinrai-btn shinrai-btn-primary px-5"
                                disabled={!chatId}
                            >
                                {messages.send}
                            </button>
                        )}
                    </form>
                </div>
            </section>
            <div className="hidden w-72 shrink-0 border-l border-[var(--glass-border)] p-3 xl:block">
                <SourcesPanel
                    citations={latestCitations}
                    verifications={latestVerifications}
                    trustScores={latestTrustScores}
                    activeRef={activeCitationRef}
                    onSelectRef={setActiveCitationRef}
                />
            </div>
        </div>
    );
}
