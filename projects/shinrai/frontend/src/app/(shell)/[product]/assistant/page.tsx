"use client";

import { AgentThread, type TraceTurn } from "@/components/trace/AgentThread";
import { ChatComposer } from "@/components/chat/ChatComposer";
import { FACTORY_SAMPLE_SKETCHES, type FactorySampleSketch } from "@/lib/factorySampleSketches";
import { PageHeader } from "@/components/shell/PageHeader";
import { PageJapanBackdrop } from "@/components/shell/ShellPageBackdrop";
import { toast } from "@/components/shell/Toast";
import { SkeletonChatTurns } from "@/components/ui/Skeleton";
import { useApp } from "@/lib/app-context";
import {
    starterSuggestions,
    type AssistantSuggestion,
} from "@/lib/assistantSuggestions";
import {
    agentApiBase,
    getChatTurns,
    getActiveRun,
    getSuggestions,
    listChats,
    postTurn,
    resumeRun,
    stopRun,
    upsertChat,
    type ChatRow,
    type FileRow,
} from "@/lib/coreClient";
import { reduceTurnEvent, uiControlOf, dedupePersistedAssistantTurns, mergeResumeTurn } from "@/lib/turnReducer";
import { NavIconAssistant } from "@/components/ui/NavIcons";
import {
    BriefingCard,
    ConnectorRail,
    briefingText,
    useConnectorData,
} from "@/components/connectors/ConnectorSurfaces";
import { productPath } from "@/lib/product-routes";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import type { ReactNode } from "react";
import {
    Sparkles, ArrowUpRight, Zap, Wand2, Quote, History, Shield, Plus, Paperclip,
} from "lucide-react";
import {
    SiGmail, SiGooglecalendar, SiGooglemeet, SiNotion, SiGoogledrive,
} from "react-icons/si";

const PRODUCT_HEADER = "x-shinrai-product";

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

function streamingAssistantTurn(id: string, extra?: Partial<TraceTurn>): TraceTurn {
    return {
        ...emptyTurn(id, "assistant"),
        streaming: true,
        thinkingStartedAt: Date.now(),
        ...extra,
    };
}

/** Client-side thinking duration when thinking_summary never arrives from SSE. */
function applyClientThinkingTiming(prev: TraceTurn, next: TraceTurn): TraceTurn {
    if (next.role !== "assistant") return next;
    if (typeof next.thinkingMs === "number") return next;
    const started = next.thinkingStartedAt ?? prev.thinkingStartedAt;
    if (!started) return next;
    const firstContent = !prev.content && Boolean(next.content);
    const streamEnded = prev.streaming && !next.streaming;
    if (!firstContent && !streamEnded) {
        return started !== next.thinkingStartedAt ? { ...next, thinkingStartedAt: started } : next;
    }
    return {
        ...next,
        thinkingStartedAt: started,
        thinkingMs: Math.max(0, Date.now() - started),
    };
}

function mapTurnEvent(prev: TraceTurn, ev: Record<string, unknown>): TraceTurn {
    return applyClientThinkingTiming(prev, reduceTurnEvent(prev, ev));
}

/** Route SSE frames onto the in-flight assistant turn (survives run_started id rename). */
function applyAssistantStreamEvent(
    prev: TraceTurn[],
    targetId: string | null,
    ev: Record<string, unknown>,
): TraceTurn[] {
    let idx = targetId ? prev.findIndex((t) => t.id === targetId) : -1;
    if (idx < 0) {
        idx = prev.findLastIndex((t) => t.role === "assistant" && t.streaming);
    }
    if (idx < 0) return prev;
    return prev.map((t, i) => (i === idx ? mapTurnEvent(t, ev) : t));
}

/** Upload with XHR progress — same endpoint as ingestFile; presentation-only timing. */
function ingestFileWithProgress(
    token: string,
    product: string,
    file: File,
    onProgress: (pct: number) => void,
): Promise<{ file: FileRow; chunks_indexed: number }> {
    return new Promise((resolve, reject) => {
        const q = new URLSearchParams({ filename: file.name, async: "1" });
        const xhr = new XMLHttpRequest();
        xhr.open("POST", `${agentApiBase()}/agent/ingest?${q}`);
        xhr.setRequestHeader("Authorization", `Bearer ${token}`);
        xhr.setRequestHeader(PRODUCT_HEADER, product);
        xhr.upload.addEventListener("progress", (e) => {
            if (e.lengthComputable && e.total > 0) {
                onProgress(Math.min(100, Math.round((e.loaded / e.total) * 100)));
            } else if (e.loaded > 0) {
                onProgress(50);
            }
        });
        xhr.addEventListener("load", () => {
            if (xhr.status >= 200 && xhr.status < 300) {
                try {
                    onProgress(100);
                    resolve(JSON.parse(xhr.responseText) as { file: FileRow; chunks_indexed: number });
                } catch {
                    reject(new Error("ingest parse error"));
                }
                return;
            }
            reject(new Error(`ingest ${xhr.status}: ${String(xhr.responseText).slice(0, 160)}`));
        });
        xhr.addEventListener("error", () => reject(new Error("ingest network error")));
        xhr.addEventListener("abort", () => reject(new Error("ingest aborted")));
        xhr.send(file);
    });
}

// A resumed run whose runtime died never emits run_finished — resumeRun would tail
// it forever, leaving the turn streaming:true and the composer locked (UI audit
// 2026-06-15). If no event arrives for this long, treat the run as orphaned, stop
// streaming + unlock. A live, progressing resume resets the timer on every event, so
// it is never cut short (a turn caps at ~10min server-side anyway).
const RESUME_IDLE_MS = 30_000;

export default function AssistantPage() {
    const { session, product, messages, locale } = useApp();
    const router = useRouter();
    const searchParams = useSearchParams();
    const [chats, setChats] = useState<ChatRow[]>([]);
    const [chatId, setChatId] = useState<string | null>(null);
    const [turns, setTurns] = useState<TraceTurn[]>([]);
    const [input, setInput] = useState("");
    const [busy, setBusy] = useState(false);
    // Web access defaults ON (founder directive 2026-07-02: "web should be always
    // enabled or auto-enabled whenever the query needs it"). The globe is now an
    // opt-OUT for privacy; even when off, the BE auto-enables on clear web intent.
    const [webEnabled, setWebEnabled] = useState(true);
    const abortRef = useRef<AbortController | null>(null);
    // DURABLE-RUN: the live run_id (from run_started) so Stop can cancel the run
    // SERVER-side — since runs now survive disconnect, a local abort alone would
    // leave the run executing (and it would reappear on the next reconnect).
    const runIdRef = useRef<string | null>(null);
    const openChatGenRef = useRef(0);
    const [railOpen, setRailOpen] = useState(false);
    const [activeSource, setActiveSource] = useState<{ turnId: string; ref: number } | null>(null);
    const [suggestions, setSuggestions] = useState<AssistantSuggestion[]>([]);
    const [hydrating, setHydrating] = useState(false);

    const opts = session ? { token: session.token, product, locale } : null;
    // A1/A2 — the normalized connector abstraction (fail-soft; never throws here).
    const {
        briefing,
        connectors,
        loading: connectorsLoading,
    } = useConnectorData(opts);
    const heroSuggestions = useMemo(
        () => starterSuggestions(product, messages),
        [product, messages],
    );
    const assistantCommandItems = useMemo(
        () => [
            {
                label: messages.assistantCommandWorkspace,
                value:
                    product === "corporate"
                        ? messages.assistantCommandWorkspaceCorporateValue
                        : product === "factory"
                          ? messages.assistantCommandWorkspaceFactoryValue
                          : messages.assistantCommandWorkspaceEducationValue,
                detail:
                    product === "corporate"
                        ? messages.assistantCommandWorkspaceCorporateDetail
                        : product === "factory"
                          ? messages.assistantCommandWorkspaceFactoryDetail
                          : messages.assistantCommandWorkspaceEducationDetail,
                state: "ready" as const,
            },
            {
                label: messages.assistantCommandGrounding,
                value: messages.assistantCommandGroundingValue,
                detail: messages.assistantCommandGroundingDetail,
                state: "ready" as const,
            },
            {
                label: messages.assistantCommandMoat,
                value: messages.assistantCommandMoatValue,
                detail:
                    product === "factory"
                        ? messages.assistantCommandMoatFactoryDetail
                        : messages.assistantCommandMoatDetail,
                state: "ready" as const,
            },
        ],
        [messages, product],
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
            const gen = ++openChatGenRef.current;
            setHydrating(true);
            setChatId(id);
            setTurns([]);
            setActiveSource(null);
            setWebEnabled(true); // web defaults ON (opt-out); BE also auto-enables on intent
            try {
                const rows = dedupePersistedAssistantTurns(await getChatTurns(opts, id));
                if (gen !== openChatGenRef.current) return;
                setTurns(
                    rows.map((r) => ({
                        ...emptyTurn(`p_${r.seq}`, r.role as "user" | "assistant", r.content ?? ""),
                        persona: r.persona || undefined,
                    })),
                );
            } catch {
                if (gen !== openChatGenRef.current) return;
                setTurns([]);
            } finally {
                if (gen === openChatGenRef.current) setHydrating(false);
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
                if (!active || gen !== openChatGenRef.current) return;
                runIdRef.current = active.run_id;
                const rid = `resume_${active.run_id}`;
                setTurns((prev) =>
                    mergeResumeTurn(prev, active.run_id, (resumeId, persona) =>
                        streamingAssistantTurn(resumeId, { persona }),
                    ),
                );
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
                        setTurns((prev) =>
                            prev.map((t) => {
                                if (t.id !== rid) return t;
                                const ended = applyClientThinkingTiming(t, { ...t, streaming: false });
                                return { ...ended, streaming: false };
                            }),
                        );
                    }, RESUME_IDLE_MS);
                };
                armIdle();
                void resumeRun(
                    { token: opts.token, product, signal: ac.signal },
                    id,
                    active.run_id,
                    0,
                    (ev) => {
                        if (gen !== openChatGenRef.current) return;
                        armIdle(); // progress → reset the idle guard
                        if (uiControlOf(ev)) return;
                        setTurns((prev) =>
                            applyAssistantStreamEvent(prev, rid, ev),
                        );
                    },
                )
                    .catch(() => {
                        if (gen !== openChatGenRef.current) return;
                        setTurns((prev) =>
                            prev.map((t) => {
                                if (t.id !== rid) return t;
                                const ended = applyClientThinkingTiming(t, { ...t, streaming: false });
                                return { ...ended, streaming: false };
                            }),
                        );
                    })
                    .finally(() => clearTimeout(idle));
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
        setHydrating(false);
        setTurns([]);
        setChatId(id);
        setWebEnabled(true); // web defaults ON (opt-out); BE also auto-enables on intent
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
                const preferred = rows.find((c) => !c.chat_id.startsWith("eval-")) ?? rows[0];
                await openChat(preferred.chat_id);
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

        let activeAssistantId = `a_${Date.now()}`;
        setTurns((prev) => {
            let base = prev;
            if (opts?.truncateBeforeTurnId) {
                const idx = prev.findIndex((t) => t.id === opts.truncateBeforeTurnId);
                if (idx >= 0) base = prev.slice(0, idx);
            }
            return [
                ...base,
                emptyTurn(`u_${Date.now()}`, "user", text),
                streamingAssistantTurn(activeAssistantId),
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
                { token: session.token, product, locale, signal: abortRef.current.signal },
                chatId,
                text,
                (ev) => {
                    if (ev.type === "run_started" && typeof ev.run_id === "string") {
                        runIdRef.current = ev.run_id; // for server-side Stop
                        const rid = `resume_${ev.run_id}`;
                        const prevId = activeAssistantId;
                        activeAssistantId = rid;
                        setTurns((prev) =>
                            prev.map((t) => (t.id === prevId ? { ...t, id: rid } : t)),
                        );
                    }
                    const ui = uiControlOf(ev);
                    if (ui) {
                        if (ui.action === "toast" && ui.target) toast(ui.target);
                        if (ui.action === "navigate" && ui.target) router.push(ui.target);
                        if (ui.action === "refetch") void refreshChats();
                        return;
                    }
                        setTurns((prev) =>
                            applyAssistantStreamEvent(prev, activeAssistantId, ev),
                        );
                },
                webEnabled,
            );
            void refreshChats();
            void getSuggestions({ token: session.token, product, locale }, chatId)
                .then((rows) => setSuggestions(rows.length > 0 ? rows : starterSuggestions(product, messages)))
                .catch(() => undefined);
        } catch (err) {
            if (err instanceof DOMException && err.name === "AbortError") {
                const aid = activeAssistantId;
                setTurns((prev) =>
                    prev.map((t) => {
                        if (t.id !== aid) return t;
                        const ended = applyClientThinkingTiming(t, { ...t, streaming: false });
                        return { ...ended, streaming: false };
                    }),
                );
                setBusy(false);
                return;
            }
            const aid = activeAssistantId;
            setTurns((prev) =>
                prev.map((t) => {
                    if (t.id !== aid) return t;
                    const ended = applyClientThinkingTiming(t, {
                        ...t,
                        error: err instanceof Error ? err.message : messages.runtimeUnavailable,
                        streaming: false,
                    });
                    return {
                        ...ended,
                        error: err instanceof Error ? err.message : messages.runtimeUnavailable,
                        streaming: false,
                    };
                }),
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

    const skillIcons = [
        <SiGmail key="i0" className="h-4 w-4 text-[#EA4335]" />,
        <SiGooglecalendar key="i1" className="h-4 w-4 text-[#4285F4]" />,
        <SiGooglemeet key="i2" className="h-4 w-4 text-[#00897B]" />,
        <Wand2 key="i3" className="h-4 w-4 text-indigo-500" />,
    ];

    /**
     * Factory-only: attach one of the bundled example sketches (the verified
     * handwritten-sketch corpus) exactly as if the user uploaded it — same
     * ingest path as a manual attachment. Fail-soft: with no backend (prototype
     * preview) it still drops a labelled reference into the composer so the
     * sample is visibly "attached".
     */
    const attachSampleSketch = useCallback(
        async (s: FactorySampleSketch) => {
            const label = locale === "ja" ? s.title_ja : s.title_en;
            try {
                const res = await fetch(s.image);
                if (!res.ok) throw new Error(`sample fetch ${res.status}`);
                const blob = await res.blob();
                const file = new File([blob], `${s.id}.png`, { type: "image/png" });
                if (session) {
                    const r = await ingestFileWithProgress(
                        session.token,
                        product,
                        file,
                        () => undefined,
                    );
                    setInput(
                        (prev) =>
                            `${prev}${prev ? " " : ""}[${messages.attached}: ${label} — ${r.chunks_indexed} ${messages.chunks}] `,
                    );
                    return;
                }
                throw new Error("no session");
            } catch {
                // Preview / no-backend fallback: reference the sample + its real OCR dims.
                const dims = s.ocr_labels.length ? ` (${s.ocr_labels.join(", ")})` : "";
                setInput((prev) => `${prev}${prev ? " " : ""}[${label}${dims}] `);
            }
        },
        [locale, session, product, messages],
    );

    return (
        // The shell's #shinrai-main is overflow-hidden — the page owns its scroll.
        <div className="relative h-full overflow-y-auto text-[var(--fg)]">
            <PageJapanBackdrop />
        <div className="relative z-[1] mx-auto w-full max-w-[1600px] px-4 py-6 sm:px-6 lg:px-10">
            <PageHeader
                eyebrow="Assistant · 助手"
                title="One grounded workspace, one calm assistant"
                subtitle={
                    product !== "factory"
                        ? "Mail, calendar, meetings, files, and approvals — orchestrated in a single, cited conversation."
                        : undefined
                }
                right={
                    product !== "factory" ? (
                        <div className="hidden shrink-0 items-center gap-2 rounded-full border border-emerald-200 bg-emerald-50/70 px-3 py-1.5 text-[11px] font-medium text-emerald-700 md:inline-flex">
                            <span className="h-1.5 w-1.5 rounded-full bg-emerald-500" /> Grounded on your workspace
                        </div>
                    ) : undefined
                }
            />

            <div className="grid grid-cols-12 gap-5">
                <main className="col-span-12 space-y-4 lg:col-span-8">
                    {/* Conversation */}
                    <section className="assistant-conversation-pane rounded-2xl p-6">
                        {hydrating && <SkeletonChatTurns />}
                        {!hydrating && turns.length === 0 && !busy && (
                            <div className="assistant-hero">
                                <div className="rounded-full bg-[color-mix(in_srgb,var(--accent)_8%,transparent)] p-4 text-[var(--accent)]">
                                    <NavIconAssistant className="h-14 w-14" />
                                </div>
                                <div className="assistant-hero__copy">
                                    <p className="assistant-hero__title">{messages.heroPrompt}</p>
                                    {product !== "factory" && (
                                        <p className="assistant-hero__subline">{messages.heroSubline}</p>
                                    )}
                                </div>
                                <div className="assistant-hero__suggestions stagger-in">
                                    {heroSuggestions.map((s) => (
                                        <button
                                            key={s.label}
                                            type="button"
                                            className="shinrai-btn shinrai-btn-ghost assistant-suggestion-chip text-sm"
                                            disabled={busy}
                                            onClick={() => void dispatchMessage(s.prompt)}
                                        >
                                            {s.label}
                                        </button>
                                    ))}
                                </div>
                            </div>
                        )}
                        {!hydrating && (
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
                        )}

                        {/* Composer (inside the conversation card, per the mock) */}
                        <div className="mt-6">
                            {turns.length > 0 && suggestions.length > 0 && (
                                <div className="mb-2 flex flex-wrap gap-1.5">
                                    {suggestions.map((s) => (
                                        <button
                                            key={s.label}
                                            type="button"
                                            className="shinrai-btn shinrai-btn-ghost assistant-suggestion-chip px-2.5 py-1 text-xs"
                                            disabled={busy}
                                            onClick={() => void dispatchMessage(s.prompt)}
                                        >
                                            {s.label}
                                        </button>
                                    ))}
                                </div>
                            )}
                            {/* Factory only: attachable example sketches (the verified corpus). */}
                            {product === "factory" && (
                                <div className="mb-2">
                                    <div className="mb-1.5 flex items-center gap-1.5 text-[11px] font-medium uppercase tracking-wider text-slate-500">
                                        <Paperclip className="h-3 w-3" />
                                        {locale === "ja" ? "サンプル図面を添付" : "Attach a sample sketch"}
                                    </div>
                                    <div className="flex gap-2 overflow-x-auto pb-1">
                                        {FACTORY_SAMPLE_SKETCHES.map((s) => (
                                            <button
                                                key={s.id}
                                                type="button"
                                                disabled={busy}
                                                onClick={() => void attachSampleSketch(s)}
                                                title={s.ocr_labels.join(" · ")}
                                                className="group flex shrink-0 items-center gap-2 rounded-xl border border-slate-200 bg-white px-2 py-1.5 text-left shadow-sm transition hover:border-indigo-200 hover:shadow-md disabled:opacity-50"
                                            >
                                                {/* eslint-disable-next-line @next/next/no-img-element */}
                                                <img
                                                    src={s.image}
                                                    alt=""
                                                    className="h-9 w-9 shrink-0 rounded-lg border border-slate-100 object-cover"
                                                />
                                                <span className="min-w-0">
                                                    <span className="block truncate text-xs font-medium text-slate-700">
                                                        {locale === "ja" ? s.title_ja : s.title_en}
                                                    </span>
                                                    {s.ocr_labels[0] && (
                                                        <span className="block truncate text-[10px] text-slate-500">
                                                            {s.ocr_labels.slice(0, 2).join(" · ")}
                                                        </span>
                                                    )}
                                                </span>
                                            </button>
                                        ))}
                                    </div>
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
                                        ? async (file, onProgress) => {
                                              const r = await ingestFileWithProgress(
                                                  session.token,
                                                  product,
                                                  file,
                                                  onProgress ?? (() => undefined),
                                              );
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

                    {/* Skills grid */}
                    <section className="rounded-2xl border border-slate-200/70 bg-white/85 p-5 shadow-sm backdrop-blur">
                        <div className="mb-3 flex items-center gap-2 text-sm font-semibold text-slate-700">
                            <Zap className="h-4 w-4 text-amber-500" /> Try a skill
                        </div>
                        <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
                            {heroSuggestions.map((s, i) => (
                                <Skill
                                    key={s.label}
                                    icon={skillIcons[i % skillIcons.length]}
                                    title={s.label}
                                    body={s.prompt}
                                    disabled={busy}
                                    onClick={() => void dispatchMessage(s.prompt)}
                                />
                            ))}
                        </div>
                    </section>
                </main>

                <aside className="col-span-12 space-y-4 lg:col-span-4">
                    {/* A1 — real deterministic briefing. Clicking a line asks the
                        Assistant about it; the SAME facts are already in its
                        context (chats.ts extraInstructions), so it answers grounded. */}
                    <BriefingCard
                        briefing={briefing}
                        connectors={connectors}
                        loading={connectorsLoading}
                        locale={locale}
                        title={locale === "ja" ? "本日のブリーフィング" : "Today's briefing"}
                        emptyLabel={
                            locale === "ja"
                                ? "本日、対応が必要な項目はありません。"
                                : "Nothing needs you right now."
                        }
                        onItemClick={(item) =>
                            void dispatchMessage(
                                locale === "ja"
                                    ? `${briefingText(item, locale)} 詳しく教えてください。`
                                    : `${briefingText(item, locale)} Tell me more.`,
                            )
                        }
                    />

                    {/* A2 — real connector health (same component Brain uses). */}
                    <ConnectorRail
                        connectors={connectors}
                        locale={locale}
                        title={locale === "ja" ? "接続元" : "Grounded on"}
                    />

                    <Panel
                        title="Recent conversations"
                        icon={<History className="h-4 w-4 text-slate-500" />}
                        action={
                            <button
                                type="button"
                                onClick={() => void startNewChat()}
                                className="ml-auto inline-flex items-center gap-1 rounded-lg border border-slate-200 bg-white px-2 py-1 text-[11px] font-medium text-slate-600 hover:bg-slate-50"
                            >
                                <Plus className="h-3 w-3" /> New
                            </button>
                        }
                    >
                        {chats.length === 0 && (
                            <div className="px-2 py-3 text-xs text-slate-500">No conversations yet.</div>
                        )}
                        {chats.map((c) => (
                            <Recent
                                key={c.chat_id}
                                q={c.title || c.last_turn_preview || "New conversation"}
                                when={relTime(c.updated_at)}
                                active={c.chat_id === chatId}
                                onClick={() => void openChat(c.chat_id)}
                            />
                        ))}
                    </Panel>

                    <Link
                        href={productPath(product, "brain")}
                        className="block rounded-2xl border border-slate-200 bg-white/85 p-4 text-sm text-slate-600 shadow-sm hover:border-indigo-200"
                    >
                        <div className="flex items-center gap-2 text-slate-800">
                            <Quote className="h-4 w-4 text-indigo-400" />
                            <span className="font-serif italic">&ldquo;An assistant that cites its sources earns trust.&rdquo;</span>
                        </div>
                        <div className="mt-1 text-xs text-slate-500">Read grounded answers in the Brain →</div>
                    </Link>
                </aside>
            </div>
        </div>
        </div>
    );
}

/* ── Preset helper components (Homepage Presets assistant), wired to real handlers ── */

function relTime(iso?: string): string {
    if (!iso) return "";
    const d = new Date(iso);
    if (isNaN(d.getTime())) return "";
    const diff = Date.now() - d.getTime();
    const min = Math.floor(diff / 60000);
    if (min < 1) return "now";
    if (min < 60) return `${min}m`;
    const hr = Math.floor(min / 60);
    if (hr < 24) return `${hr}h`;
    const day = Math.floor(hr / 24);
    if (day < 7) return `${day}d`;
    return d.toLocaleDateString();
}

function Skill({
    icon,
    title,
    body,
    onClick,
    disabled,
}: {
    icon: ReactNode;
    title: string;
    body: string;
    onClick?: () => void;
    disabled?: boolean;
}) {
    return (
        <button
            type="button"
            onClick={onClick}
            disabled={disabled}
            className="group flex items-start gap-3 rounded-xl border border-slate-200 bg-white p-3 text-left transition hover:-translate-y-0.5 hover:border-indigo-200 hover:shadow-md disabled:cursor-not-allowed disabled:opacity-60"
        >
            <span className="mt-0.5 grid h-8 w-8 place-items-center rounded-lg bg-slate-50 ring-1 ring-slate-100">{icon}</span>
            <div className="min-w-0">
                <div className="text-sm font-semibold text-slate-800">{title}</div>
                <div className="mt-0.5 line-clamp-2 text-xs text-slate-500">{body}</div>
            </div>
            <ArrowUpRight className="ml-auto h-4 w-4 text-slate-300 group-hover:text-indigo-500" />
        </button>
    );
}

function Panel({
    title,
    icon,
    action,
    children,
}: {
    title: string;
    icon?: ReactNode;
    action?: ReactNode;
    children: ReactNode;
}) {
    return (
        <div className="rounded-2xl border border-slate-200/70 bg-white/85 p-5 shadow-sm backdrop-blur">
            <div className="mb-3 flex items-center gap-2 text-sm font-semibold text-slate-700">
                {icon}
                {title}
                {action}
            </div>
            <div className="space-y-2">{children}</div>
        </div>
    );
}

function Ground({ icon, name, stat }: { icon: ReactNode; name: string; stat: string }) {
    return (
        <div className="flex items-center justify-between rounded-lg px-2 py-1.5 hover:bg-slate-50">
            <div className="flex items-center gap-2 text-sm text-slate-700">{icon}{name}</div>
            <div className="text-[11px] text-slate-500">{stat}</div>
        </div>
    );
}

function Recent({
    q,
    when,
    active,
    onClick,
}: {
    q: string;
    when: string;
    active?: boolean;
    onClick?: () => void;
}) {
    return (
        <button
            type="button"
            onClick={onClick}
            className={`flex w-full items-start gap-2 rounded-lg px-2 py-1.5 text-left text-sm hover:bg-slate-50 ${active ? "bg-indigo-50/60 text-indigo-700" : "text-slate-600"}`}
        >
            <History className="mt-0.5 h-3.5 w-3.5 text-slate-500" />
            <span className="line-clamp-1 flex-1">{q}</span>
            {when && <span className="text-[11px] text-slate-500">{when}</span>}
        </button>
    );
}
