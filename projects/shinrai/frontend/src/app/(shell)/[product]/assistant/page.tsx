"use client";

import { AgentThread, type TraceTurn } from "@/components/trace/AgentThread";
import { ChatComposer } from "@/components/chat/ChatComposer";
import { FACTORY_SAMPLE_SKETCHES, type FactorySampleSketch } from "@/lib/factorySampleSketches";
import { toast } from "@/components/shell/Toast";
import { SidebarTrigger } from "@/components/shadcn/sidebar";
import { BG_JAPAN_URL } from "@/lib/brandAssets";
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
    type TurnRow,
} from "@/lib/coreClient";
import type { CitationVerification } from "@core-events";
import { reduceTurnEvent, uiControlOf, dedupePersistedAssistantTurns, mergeResumeTurn } from "@/lib/turnReducer";
import { hydrateRunStats, latestContext, latestUsage } from "@/lib/runStats";
import { hydrateTrajectory } from "@/lib/trajectoryView";
import { TrajectoryView } from "@/components/trace/TrajectoryView";
import {
    BriefingCard,
    briefingAsk,
    ConnectorRail,
    useConnectorData,
} from "@/components/connectors/ConnectorSurfaces";
import { productPath } from "@/lib/product-routes";
import { chatQuestionLabel } from "@/lib/chatLabels";
import type { Messages } from "@/lib/i18n";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import type { CSSProperties, ReactNode } from "react";
import {
    Sparkles, ArrowUpRight, Zap, Wand2, Quote, History, Plus, Paperclip, PanelRightClose, PanelRightOpen,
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

/** Persisted citations/verdicts → the same shape the SSE reducer produces. */
function hydrateTrust(row: {
    citations?: TurnRow["citations"];
    verifications?: TurnRow["verifications"];
}): Partial<TraceTurn> {
    const citations = Array.isArray(row.citations) ? row.citations : [];
    const verifications: TraceTurn["verifications"] = {};
    const trustScores: Record<number, number> = {};
    for (const v of row.verifications ?? []) {
        if (typeof v?.ref !== "number" || typeof v?.status !== "string") continue;
        verifications[v.ref] = v.status as CitationVerification;
        if (typeof v.trust_score === "number") trustScores[v.ref] = v.trust_score;
    }
    return {
        citations,
        verifications,
        ...(Object.keys(trustScores).length ? { trustScores } : {}),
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

/** Recent-chat list — same bounded internal-scroll pattern as Files (`kb-file-list-scroll`). */
const RECENT_CHAT_ROW_HEIGHT = 40;
const RECENT_CHAT_VISIBLE_ROWS = 17;

export default function AssistantPage() {
    const { session, product, messages, locale } = useApp();
    const router = useRouter();
    const searchParams = useSearchParams();
    const [chats, setChats] = useState<ChatRow[]>([]);
    const [chatId, setChatId] = useState<string | null>(null);
    const [turns, setTurns] = useState<TraceTurn[]>([]);
    const [input, setInput] = useState("");
    const [busy, setBusy] = useState(false);
    // Default OFF: outbound web access is opt-in per turn. The operator clicks the
    // globe to allow this turn to leave the box; nothing enables it on their behalf.
    const [webEnabled, setWebEnabled] = useState(false);
    const abortRef = useRef<AbortController | null>(null);
    // DURABLE-RUN: the live run_id (from run_started) so Stop can cancel the run
    // SERVER-side — since runs now survive disconnect, a local abort alone would
    // leave the run executing (and it would reappear on the next reconnect).
    const runIdRef = useRef<string | null>(null);
    const openChatGenRef = useRef(0);
    const [railOpen, setRailOpen] = useState(false);
    const [activeSource, setActiveSource] = useState<{ turnId: string; ref: number } | null>(null);
    /** The conversation as messages, or as what each answer's run did (the Trajectory tab). */
    const [view, setView] = useState<"chat" | "trajectory">("chat");
    const [suggestions, setSuggestions] = useState<AssistantSuggestion[]>([]);
    const [hydrating, setHydrating] = useState(false);
    const [rightRailOpen, setRightRailOpen] = useState(true);

    const showEmptyHero = !hydrating && turns.length === 0 && !busy && !input.trim();

    const opts = session ? { token: session.token, product, locale } : null;
    const {
        briefing,
        connectors,
        loading: connectorsLoading,
    } = useConnectorData(opts);
    const heroSuggestions = useMemo(
        () => starterSuggestions(product, messages),
        [product, messages],
    );
    // The composer's context meter follows the newest answer whose runtime reported a reading.
    const runContext = useMemo(() => latestContext(turns), [turns]);
    const lastRunUsage = useMemo(() => latestUsage(turns), [turns]);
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
            abortRef.current?.abort();
            abortRef.current = null;
            runIdRef.current = null;
            setBusy(false);
            const gen = ++openChatGenRef.current;
            setHydrating(true);
            setChatId(id);
            setTurns([]);
            setActiveSource(null);
            setWebEnabled(false); // web is per-turn opt-in; never carry the globe across chats
            try {
                const rows = dedupePersistedAssistantTurns(await getChatTurns(opts, id));
                if (gen !== openChatGenRef.current) return;
                setTurns(
                    rows.map((r) => ({
                        ...emptyTurn(`p_${r.seq}`, r.role as "user" | "assistant", r.content ?? ""),
                        persona: r.persona || undefined,
                        // Restore the TRUST chain exactly as the live stream built it
                        // (turnReducer: agent_sources + citation_verification). Without
                        // this a reloaded [n] chip is `known: false` → disabled → dead.
                        ...hydrateTrust(r),
                        // ...and what the runtime measured, so the context meter and the
                        // answer's token line are there after a reload too.
                        ...hydrateRunStats(r),
                        // ...and what the run did, step by step, for the Trajectory tab.
                        ...hydrateTrajectory(r),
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
        abortRef.current?.abort();
        abortRef.current = null;
        runIdRef.current = null;
        openChatGenRef.current += 1;
        setBusy(false);
        setInput("");
        setActiveSource(null);
        const id = newId();
        await upsertChat(opts, { chat_id: id, title: "" }).catch(() => undefined);
        setHydrating(false);
        setTurns([]);
        setChatId(id);
        setWebEnabled(false); // web is per-turn opt-in; never carry the globe across chats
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
        })().catch(async () => {
            if (!session) return;
            await startNewChat();
        });
    }, [session, product]); // eslint-disable-line react-hooks/exhaustive-deps

    // Follow an IN-PAGE ?chat= change (e.g. a dock deep-link) — the mount effect
    // above only fires on session/product. Without this, the conversation would not
    // switch AND webEnabled would leak across chats (openChat resets it each time).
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
        const activeChatId = chatId;
        const turnGen = openChatGenRef.current;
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
            const title = text.trim().slice(0, 120);
            setChats((prev) =>
                prev.map((c) => (c.chat_id === chatId ? { ...c, title } : c)),
            );
            void upsertChat(
                { token: session.token, product },
                { chat_id: chatId, title },
            )
                .then(() => refreshChats())
                .catch(() => undefined);
        }

        try {
            abortRef.current = new AbortController();
            await postTurn(
                { token: session.token, product, locale, signal: abortRef.current.signal },
                activeChatId,
                text,
                (ev) => {
                    if (turnGen !== openChatGenRef.current) return;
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
            if (turnGen !== openChatGenRef.current) return;
            void refreshChats();
            void getSuggestions({ token: session.token, product, locale }, activeChatId)
                .then((rows) => {
                    if (turnGen !== openChatGenRef.current) return;
                    setSuggestions(rows.length > 0 ? rows : starterSuggestions(product, messages));
                })
                .catch(() => undefined);
        } catch (err) {
            if (turnGen !== openChatGenRef.current) return;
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
            if (turnGen === openChatGenRef.current) setBusy(false);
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
        <div className="assistant-page relative h-full overflow-y-auto text-[var(--fg)]">
        <div className="relative z-[1] mx-auto w-full max-w-[1600px] px-4 py-4 sm:px-6 lg:px-8">
            <div className="assistant-workspace-toolbar">
                <SidebarTrigger
                    className="assistant-toolbar-btn hidden h-9 w-9 shrink-0 rounded-lg border border-[var(--line)] bg-[var(--surface)] lg:inline-flex"
                    aria-label={messages.menu}
                />
                <div className="ml-auto flex items-center gap-2">
                <button
                    type="button"
                    className="shinrai-btn shinrai-btn-primary assistant-new-chat-btn inline-flex h-9 items-center gap-1.5 rounded-lg px-3 text-sm font-medium"
                    onClick={() => void startNewChat()}
                >
                    <Plus className="h-4 w-4" aria-hidden />
                    {locale === "ja" ? "新しい会話" : "New conversation"}
                </button>
                <button
                    type="button"
                    className="assistant-toolbar-btn hidden h-9 items-center gap-1.5 rounded-lg border border-[var(--line)] bg-[var(--surface)] px-2.5 text-xs font-medium text-[var(--color-muted)] lg:inline-flex"
                    aria-expanded={rightRailOpen}
                    aria-label={
                        locale === "ja"
                            ? rightRailOpen
                                ? "右パネルを閉じる"
                                : "右パネルを開く"
                            : rightRailOpen
                              ? "Hide assistant panel"
                              : "Show assistant panel"
                    }
                    onClick={() => setRightRailOpen((v) => !v)}
                >
                    {rightRailOpen ? (
                        <PanelRightClose className="h-4 w-4" />
                    ) : (
                        <PanelRightOpen className="h-4 w-4" />
                    )}
                    <span>{locale === "ja" ? "パネル" : "Panel"}</span>
                </button>
                </div>
            </div>

            <div className="grid grid-cols-12 gap-4 lg:gap-5">
                <main
                    className={`col-span-12 space-y-4 ${rightRailOpen ? "lg:col-span-9" : "lg:col-span-12"}`}
                >
                    <section className="assistant-conversation-pane rounded-2xl">
                        <div
                            className="assistant-conversation-pane__bg"
                            style={{ backgroundImage: `url(${BG_JAPAN_URL})` }}
                            aria-hidden
                        />
                        <div className="assistant-conversation-pane__bg-wash" aria-hidden />
                        <div
                            className={`assistant-conversation-pane__content p-6 ${showEmptyHero ? "assistant-conversation-pane__content--empty" : ""}`}
                        >
                        {hydrating && <SkeletonChatTurns />}
                        {showEmptyHero && (
                            <AssistantEmptyHero
                                locale={locale}
                                suggestions={heroSuggestions}
                                disabled={busy}
                                onSuggestion={(prompt) => void dispatchMessage(prompt)}
                            />
                        )}
                        {!hydrating && !showEmptyHero && (
                            <div className="assistant-view-tabs" role="tablist" aria-label={messages.trajViewsLabel}>
                                {(["chat", "trajectory"] as const).map((tab) => (
                                    <button
                                        key={tab}
                                        type="button"
                                        role="tab"
                                        aria-selected={view === tab}
                                        className={`assistant-view-tab${view === tab ? " assistant-view-tab--on" : ""}`}
                                        onClick={() => setView(tab)}
                                    >
                                        {tab === "chat" ? messages.trajChatTab : messages.trajTab}
                                    </button>
                                ))}
                            </div>
                        )}
                        {!hydrating && !showEmptyHero && view === "trajectory" && (
                            <TrajectoryView turns={turns} onShowChat={() => setView("chat")} />
                        )}
                        {!hydrating && !showEmptyHero && view === "chat" && (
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

                        <div className="assistant-composer-wrap">
                            {turns.length > 0 && suggestions.length > 0 && (
                                <div className="mb-2 flex flex-wrap gap-1.5">
                                    {/* A follow-up chip is written by a model that read the transcript (quoted mail
                                        included), so it never sends a prompt the user has not seen: the tap puts the
                                        full prompt in the composer, and the user sends it. */}
                                    {suggestions.map((s) => (
                                        <button
                                            key={s.label}
                                            type="button"
                                            className="shinrai-btn shinrai-btn-ghost assistant-suggestion-chip px-2.5 py-1 text-xs"
                                            disabled={busy}
                                            title={s.prompt}
                                            onClick={() => setInput(s.prompt)}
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
                                                className="assistant-factory-sample-btn group flex shrink-0 items-center gap-2 rounded-xl border border-slate-200 bg-white px-2 py-1.5 text-left shadow-sm disabled:opacity-50"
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
                                context={runContext}
                                lastUsage={lastRunUsage}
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

                {rightRailOpen && (
                <aside className="col-span-12 space-y-4 lg:col-span-3">
                    {/* A1 — real deterministic briefing. Clicking a line asks the
                        Assistant about it with a fixed ask (briefingAsk), never the
                        line's own text; the SAME facts are already in its fenced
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
                        onItemClick={(item) => void dispatchMessage(briefingAsk(item, locale))}
                    />

                    {/* A2 — real connector health (same component Brain uses). */}
                    <ConnectorRail
                        connectors={connectors}
                        locale={locale}
                        title={locale === "ja" ? "接続元" : "Grounded on"}
                        {...(connectorsLoading ? { state: "loading" as const } : {})}
                    />

                    <RecentConversationsPanel
                        chats={chats}
                        activeChatId={chatId}
                        untitledLabel={messages.untitledChat}
                        onNewChat={() => void startNewChat()}
                        onOpenChat={(id) => void openChat(id)}
                    />

                    <Link
                        href={productPath(product, "brain")}
                        className="assistant-brain-link block rounded-2xl border border-slate-200 bg-white/85 p-4 text-sm text-slate-600 shadow-sm"
                    >
                        <div className="flex items-center gap-2 text-slate-800">
                            <Quote className="h-4 w-4 text-indigo-400" />
                            <span className="font-serif italic">&ldquo;An assistant that cites its sources earns trust.&rdquo;</span>
                        </div>
                        <div className="mt-1 text-xs text-slate-500">Read grounded answers in the Brain →</div>
                    </Link>
                </aside>
                )}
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

function AssistantEmptyHero({
    locale,
    suggestions,
    disabled,
    onSuggestion,
}: {
    locale: string;
    suggestions: AssistantSuggestion[];
    disabled?: boolean;
    onSuggestion: (prompt: string) => void;
}) {
    const headline =
        locale === "ja"
            ? "落ち着いた一つの助手 — 根拠のあるワークスペース"
            : "One grounded workspace, one calm assistant";

    return (
        <div className="assistant-hero">
            <div className="assistant-hero__brand">
                <div className="assistant-hero__seal" aria-hidden title="SHINRAI hanko">
                    信
                </div>
            </div>
            <div className="assistant-hero__copy">
                <h2 className="assistant-hero__headline">{headline}</h2>
            </div>
            <div className="assistant-hero__suggestions stagger-in">
                {suggestions.map((s) => (
                    <button
                        key={s.label}
                        type="button"
                        className="shinrai-btn shinrai-btn-ghost assistant-suggestion-chip text-sm"
                        disabled={disabled}
                        onClick={() => onSuggestion(s.prompt)}
                    >
                        {s.label}
                    </button>
                ))}
            </div>
        </div>
    );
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
            className="assistant-skill-card group flex items-start gap-3 rounded-xl border border-slate-200 bg-white p-3 text-left disabled:cursor-not-allowed disabled:opacity-60"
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

function RecentConversationsPanel({
    chats,
    activeChatId,
    untitledLabel,
    onNewChat,
    onOpenChat,
}: {
    chats: ChatRow[];
    activeChatId: string | null;
    untitledLabel: string;
    onNewChat: () => void;
    onOpenChat: (chatId: string) => void;
}) {
    const scrollStyle = {
        "--assistant-recent-row-h": `${RECENT_CHAT_ROW_HEIGHT}px`,
        "--assistant-recent-visible-rows": String(RECENT_CHAT_VISIBLE_ROWS),
    } as CSSProperties;

    return (
        <section className="assistant-recent-panel shrink-0 rounded-2xl border border-slate-200/70 bg-white/85 p-5 shadow-sm backdrop-blur">
            <div className="mb-3 flex items-center gap-2 text-sm font-semibold text-slate-700">
                <History className="h-4 w-4 text-slate-500" />
                Recent conversations
                <button
                    type="button"
                    onClick={onNewChat}
                    className="assistant-recent-new-btn ml-auto inline-flex items-center gap-1 rounded-lg border border-slate-200 bg-white px-2 py-1 text-[11px] font-medium text-slate-600"
                >
                    <Plus className="h-3 w-3" /> New
                </button>
            </div>
            <div
                className="assistant-recent-chats-scroll"
                style={scrollStyle}
                role="region"
                aria-label="Recent conversations"
                tabIndex={0}
            >
                {chats.length === 0 ? (
                    <p className="px-2 py-3 text-xs text-slate-500">No conversations yet.</p>
                ) : (
                    chats.map((c) => (
                        <Recent
                            key={c.chat_id}
                            q={chatQuestionLabel(c, untitledLabel)}
                            when={relTime(c.updated_at)}
                            active={c.chat_id === activeChatId}
                            onClick={() => onOpenChat(c.chat_id)}
                        />
                    ))
                )}
            </div>
        </section>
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
            className={`assistant-recent-chat-row flex w-full shrink-0 items-center gap-2 rounded-lg px-2 text-left text-sm ${active ? "is-active bg-indigo-50/60 text-indigo-700" : "text-slate-600"}`}
        >
            <History className="h-3.5 w-3.5 shrink-0 text-slate-500" />
            <span className="line-clamp-1 min-w-0 flex-1">{q}</span>
            {when && <span className="shrink-0 text-[11px] text-slate-500">{when}</span>}
        </button>
    );
}
