"use client";

import {
    AgentThread,
    parseApprovalDraft,
    type TraceTurn,
} from "@/components/trace/AgentThread";
import { SourcesPanel } from "@/components/sources/SourcesPanel";
import { useApp } from "@/lib/app-context";
import { listChats, postTurn, upsertChat } from "@/lib/coreClient";
import type {
    AnswerCitation,
    CitationVerification,
    PlanStep,
} from "@core-events";
import { useCallback, useEffect, useState } from "react";

function newId() {
    return `chat_${crypto.randomUUID().replace(/-/g, "").slice(0, 16)}`;
}

export default function AssistantPage() {
    const { session, product, messages } = useApp();
    const [chatId, setChatId] = useState<string | null>(null);
    const [turns, setTurns] = useState<TraceTurn[]>([]);
    const [input, setInput] = useState("");
    const [busy, setBusy] = useState(false);
    const [activeCitationRef, setActiveCitationRef] = useState<number | null>(null);
    const [latestCitations, setLatestCitations] = useState<AnswerCitation[]>([]);
    const [latestVerifications, setLatestVerifications] = useState<
        Record<number, CitationVerification>
    >({});

    useEffect(() => {
        if (!session) return;
        void (async () => {
            const chats = await listChats({ token: session.token, product });
            if (chats.length > 0) {
                setChatId(chats[0].chat_id);
            } else {
                const id = newId();
                await upsertChat({ token: session.token, product }, { chat_id: id, title: "Assistant" });
                setChatId(id);
            }
        })().catch(() => {
            const id = newId();
            setChatId(id);
        });
    }, [session, product]);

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

        const userTurn: TraceTurn = {
            id: `u_${Date.now()}`,
            role: "user",
            content: userText,
            drafts: [],
            citations: [],
            verifications: {},
            planSteps: [],
        };
        const assistantId = `a_${Date.now()}`;
        const assistantTurn: TraceTurn = {
            id: assistantId,
            role: "assistant",
            content: "",
            drafts: [],
            citations: [],
            verifications: {},
            planSteps: [],
            streaming: true,
        };
        setTurns((prev) => [...prev, userTurn, assistantTurn]);
        setLatestCitations([]);
        setLatestVerifications({});

        try {
            await postTurn({ token: session.token, product }, chatId, userText, (ev) => {
                const type = ev.type;
                if (type === "text_delta" && typeof ev.delta === "string") {
                    setTurns((prev) =>
                        prev.map((t) =>
                            t.id === assistantId
                                ? { ...t, content: t.content + ev.delta }
                                : t,
                        ),
                    );
                }
                if (type === "thinking_delta" && typeof ev.delta === "string") {
                    setTurns((prev) =>
                        prev.map((t) =>
                            t.id === assistantId
                                ? { ...t, thinking: (t.thinking ?? "") + ev.delta }
                                : t,
                        ),
                    );
                }
                if (type === "agent_sources" && Array.isArray(ev.citations)) {
                    const citations = ev.citations as AnswerCitation[];
                    setLatestCitations(citations);
                    setTurns((prev) =>
                        prev.map((t) => (t.id === assistantId ? { ...t, citations } : t)),
                    );
                }
                if (type === "citation_verification") {
                    const ref = ev.ref;
                    const verdict = ev.verdict;
                    if (typeof ref === "number" && typeof verdict === "string") {
                        setLatestVerifications((prev) => ({
                            ...prev,
                            [ref]: verdict as CitationVerification,
                        }));
                        setTurns((prev) =>
                            prev.map((t) =>
                                t.id === assistantId
                                    ? {
                                          ...t,
                                          verifications: {
                                              ...t.verifications,
                                              [ref]: verdict as CitationVerification,
                                          },
                                      }
                                    : t,
                            ),
                        );
                    }
                }
                if (type === "approval_draft") {
                    const draft = parseApprovalDraft(ev);
                    if (draft) {
                        setTurns((prev) =>
                            prev.map((t) =>
                                t.id === assistantId
                                    ? { ...t, drafts: [...t.drafts, draft] }
                                    : t,
                            ),
                        );
                    }
                }
                if (type === "agent_handover") {
                    setTurns((prev) =>
                        prev.map((t) =>
                            t.id === assistantId
                                ? {
                                      ...t,
                                      handover: {
                                          from: String(ev.from ?? ""),
                                          to: String(ev.to ?? ""),
                                          reason:
                                              typeof ev.reason === "string"
                                                  ? ev.reason
                                                  : undefined,
                                      },
                                      persona: String(ev.to ?? t.persona),
                                  }
                                : t,
                        ),
                    );
                }
                if (type === "agent_plan" && Array.isArray(ev.steps)) {
                    setTurns((prev) =>
                        prev.map((t) =>
                            t.id === assistantId
                                ? { ...t, planSteps: ev.steps as PlanStep[] }
                                : t,
                        ),
                    );
                }
                if (type === "message" && typeof ev.content === "string") {
                    setTurns((prev) =>
                        prev.map((t) =>
                            t.id === assistantId
                                ? {
                                      ...t,
                                      content: ev.content as string,
                                      persona:
                                          typeof ev.persona === "string"
                                              ? ev.persona
                                              : t.persona,
                                  }
                                : t,
                        ),
                    );
                }
                if (type === "run_error") {
                    setTurns((prev) =>
                        prev.map((t) =>
                            t.id === assistantId
                                ? {
                                      ...t,
                                      error:
                                          typeof ev.message === "string"
                                              ? ev.message
                                              : messages.runtimeUnavailable,
                                      streaming: false,
                                  }
                                : t,
                        ),
                    );
                }
                if (type === "run_finished") {
                    setTurns((prev) =>
                        prev.map((t) =>
                            t.id === assistantId ? { ...t, streaming: false } : t,
                        ),
                    );
                }
            });
        } catch (err) {
            setTurns((prev) =>
                prev.map((t) =>
                    t.id === assistantId
                        ? {
                              ...t,
                              error: err instanceof Error ? err.message : messages.runtimeUnavailable,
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
        <div className="flex h-[calc(100vh-57px)]">
            <section className="flex min-w-0 flex-1 flex-col">
                <div className="flex-1 overflow-y-auto px-6 py-6">
                    <AgentThread
                        turns={turns}
                        activeCitationRef={activeCitationRef}
                        onCitationClick={setActiveCitationRef}
                        onDraftResolved={onDraftResolved}
                    />
                </div>
                <div className="border-t border-[var(--line)] px-6 py-4">
                    <form
                        className="flex gap-2"
                        onSubmit={(e) => {
                            e.preventDefault();
                            void send();
                        }}
                    >
                        <input
                            className="min-w-0 flex-1 rounded-lg border border-[var(--line)] bg-[var(--surface)] px-4 py-3 text-sm"
                            placeholder={messages.composerPlaceholder}
                            value={input}
                            onChange={(e) => setInput(e.target.value)}
                            disabled={busy || !chatId}
                        />
                        <button
                            type="submit"
                            className="shinrai-btn shinrai-btn-primary px-5"
                            disabled={busy || !chatId}
                        >
                            {messages.send}
                        </button>
                    </form>
                </div>
            </section>
            <div className="hidden w-80 shrink-0 border-l border-[var(--line)] p-4 lg:block">
                <SourcesPanel
                    citations={latestCitations}
                    verifications={latestVerifications}
                    activeRef={activeCitationRef}
                    onSelectRef={setActiveCitationRef}
                />
            </div>
        </div>
    );
}
