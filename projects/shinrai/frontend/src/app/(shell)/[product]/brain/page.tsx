"use client";

/**
 * Brain — the second-brain search cockpit.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Layout from `Homepage Presets/src/routes/brain.tsx` (PageHeader hero + search, a best-match card, source tabs with
 * the evidence list, and a right rail: Memory jar · Connected sources · Recent asks). Only the page CONTENT lives here;
 * the shell supplies the sidebar, the header and the assistant dock.
 *
 * Everything shown is real, and says so when it is not there:
 *  · search      → POST /agent/brain/search (coreClient.brainSearch) → ranked hits, each labelled by Core with what it
 *                  is (email, email attachment, meeting transcript, document) — the tabs filter on that.
 *  · evidence    → click to open the CitationDocPanel at the passage (the bbox TRUST highlight) + ask the assistant.
 *  · Memory      → listMemoryFacts (durable per-tenant×product facts), also its own tab.
 *  · Connected sources → GET /agent/connectors (fast), "checking…" while it loads and an error when it cannot.
 *  · Recent asks → the user's own recent queries (localStorage); none until they search.
 * The design mock's filter chips, Filter button and sample questions did nothing and were removed; the top hit is
 * shown as the "best match", not as a synthesized answer it never was.
 */
import { CitationDocPanel } from "@/components/sources/CitationDocPanel";
import { EducationBrainPrompts } from "@/components/education/EducationBrainPrompts";
import { useApp } from "@/lib/app-context";
import { ConnectorRail } from "@/components/connectors/ConnectorSurfaces";
import {
    BrainSearchError,
    brainSearch,
    listConnectors,
    listMemoryFacts,
    type BrainSearchResult,
    type ConnectorStatus,
    type MemoryFact,
} from "@/lib/coreClient";
import { locationLabel, readableExcerpt, sourceKindOf, sourceLabel, tabOf, type BrainTab } from "@/lib/brainView";
import { productPath } from "@/lib/product-routes";
import { PageHeader } from "@/components/shell/PageHeader";
import { PageJapanBackdrop } from "@/components/shell/ShellPageBackdrop";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { Sparkles, ArrowUpRight, Quote, Clock, Database, Search, FileText, Table, Mail, Mic } from "lucide-react";

const RECENT_KEY = "shinrai.brain.recent";

/* ── local helpers ──────────────────────────────────────────────────────── */
function readLocal<T>(key: string, fallback: T): T {
    if (typeof window === "undefined") return fallback;
    try { const raw = localStorage.getItem(key); return raw ? (JSON.parse(raw) as T) : fallback; } catch { return fallback; }
}
function writeLocal(key: string, value: unknown) { try { localStorage.setItem(key, JSON.stringify(value)); } catch { /* ignore */ } }

function KindIcon({ r, className }: { r: BrainSearchResult; className: string }) {
    const kind = sourceKindOf(r);
    if (kind === "email") return <Mail className={className} />;
    if (kind === "meeting_transcript") return <Mic className={className} />;
    if (r.evidence_type === "table") return <Table className={className} />;
    return <FileText className={className} />;
}

export default function BrainPage() {
    return (
        <Suspense>
            <BrainPageInner />
        </Suspense>
    );
}

function BrainPageInner() {
    const { session, product, locale } = useApp();
    const ja = locale === "ja";
    const opts = useMemo(() => (session ? { token: session.token, product, locale } : null), [session, product, locale]);
    const router = useRouter();
    const params = useSearchParams();
    const deepLinkQ = params.get("q") ?? undefined;

    const [query, setQuery] = useState(deepLinkQ ?? "");
    const [results, setResults] = useState<BrainSearchResult[] | null>(null);
    const [expandedId, setExpandedId] = useState<string | null>(null);
    const [busy, setBusy] = useState(false);
    const [hasSearched, setHasSearched] = useState(false);
    const [error, setError] = useState<string | null>(null);
    const [facts, setFacts] = useState<MemoryFact[] | null>(null);
    const [factsFailed, setFactsFailed] = useState(false);
    const [connectors, setConnectors] = useState<ConnectorStatus[]>([]);
    const [connState, setConnState] = useState<"loading" | "failed" | undefined>("loading");
    const [recent, setRecent] = useState<string[]>(() => readLocal<string[]>(RECENT_KEY, []));
    const [tab, setTab] = useState<BrainTab>("all");

    const searchRef = useRef<HTMLInputElement>(null);
    const autoRan = useRef(false);
    const activeQuery = useRef("");

    /* ── durable memory ───────────────────────────────────────────────────── */
    useEffect(() => {
        if (!opts) return;
        let cancelled = false;
        setFactsFailed(false);
        listMemoryFacts(opts)
            .then((f) => { if (!cancelled) setFacts(f); })
            .catch(() => { if (!cancelled) { setFacts(null); setFactsFailed(true); } });
        return () => { cancelled = true; };
    }, [opts]);

    /* ── connected sources: the connector list itself, not the (slow) daily briefing ── */
    useEffect(() => {
        if (!opts) return;
        let cancelled = false;
        setConnState("loading");
        listConnectors(opts)
            .then((c) => { if (!cancelled) { setConnectors(c); setConnState(undefined); } })
            .catch(() => { if (!cancelled) { setConnectors([]); setConnState("failed"); } });
        return () => { cancelled = true; };
    }, [opts]);

    /* ── real GBrain search ───────────────────────────────────────────────── */
    const runSearch = useCallback(
        async (raw: string) => {
            const q = raw.trim();
            if (!opts || !q || busy) return;
            activeQuery.current = q;
            setBusy(true);
            setError(null);
            setExpandedId(null);
            setTab("all");
            try {
                setResults(await brainSearch(opts, q));
                setHasSearched(true);
                setRecent((prev) => {
                    const next = [q, ...prev.filter((r) => r !== q)].slice(0, 5);
                    writeLocal(RECENT_KEY, next);
                    return next;
                });
            } catch (err) {
                const status = err instanceof BrainSearchError ? err.status : 0;
                setError(
                    status === 503
                        ? ja ? "ナレッジベースに今は接続できません。" : "The knowledge base is not reachable right now."
                        : ja ? "検索に失敗しました。少し待ってからもう一度お試しください。" : "Search failed — try again in a moment.",
                );
                setResults(null);
                setHasSearched(true);
            } finally {
                setBusy(false);
            }
        },
        [opts, busy, ja],
    );

    /* Deep-link (the header search → /brain?q=…) runs once. */
    useEffect(() => {
        if (deepLinkQ && !autoRan.current) {
            autoRan.current = true;
            void runSearch(deepLinkQ);
        }
    }, [deepLinkQ, runSearch]);

    /* "/" focuses the search. */
    useEffect(() => {
        const onKey = (e: KeyboardEvent) => {
            const el = document.activeElement;
            const typing = el && (el.tagName === "INPUT" || el.tagName === "TEXTAREA" || el.tagName === "SELECT" || (el as HTMLElement).isContentEditable);
            if (e.key === "/" && !e.metaKey && !e.ctrlKey && !e.altKey && !typing) {
                e.preventDefault();
                searchRef.current?.focus();
            }
        };
        window.addEventListener("keydown", onKey);
        return () => window.removeEventListener("keydown", onKey);
    }, []);

    const askAssistant = useCallback(
        (seed: string) => {
            const text = seed.trim();
            if (text) { try { sessionStorage.setItem("shinrai.composer.prefill", text); } catch { /* ignore */ } }
            router.push(productPath(product, "assistant"));
        },
        [product, router],
    );

    const toggleExpand = (r: BrainSearchResult) =>
        setExpandedId((prev) => (prev === r.chunk_id ? null : r.chunk_id));

    const maxScore = useMemo(() => {
        if (!results?.length) return 1;
        return Math.max(...results.map((r) => r.score), 0.001);
    }, [results]);

    const byTab = useMemo(() => {
        const out: Record<"documents" | "mail" | "meetings", BrainSearchResult[]> = { documents: [], mail: [], meetings: [] };
        for (const r of results ?? []) out[tabOf(sourceKindOf(r))].push(r);
        return out;
    }, [results]);
    const visible: BrainSearchResult[] =
        tab === "all" ? results ?? [] : tab === "memory" ? [] : byTab[tab];

    const notSearched = !hasSearched && !error;
    const top = results && results.length > 0 ? results[0] : null;
    const tabs: { id: BrainTab; label: string; count: number }[] = [
        { id: "all", label: ja ? "すべて" : "All sources", count: results?.length ?? 0 },
        { id: "documents", label: ja ? "文書" : "Documents", count: byTab.documents.length },
        { id: "mail", label: ja ? "メール" : "Mail", count: byTab.mail.length },
        { id: "meetings", label: ja ? "会議" : "Meetings", count: byTab.meetings.length },
        { id: "memory", label: ja ? "記憶" : "Memory", count: facts?.length ?? 0 },
    ];
    const education = product === "education";

    return (
        // The shell's #shinrai-main is overflow-hidden — the page owns its scroll.
        <div
            className={`relative h-full overflow-y-auto text-slate-800${
                education ? " edu-workspace edu-brain-page" : ""
            }`}
        >
            <PageJapanBackdrop />
        <div className="relative z-[1] mx-auto w-full max-w-[1600px] px-4 py-6 sm:px-6 lg:px-10">
            <PageHeader
                eyebrow="Brain · 記憶"
                title={
                    education
                        ? ja ? "教材と方針を検索" : "Search materials & policy"
                        : ja ? "セカンドブレインに聞く" : "Ask your second brain"
                }
                subtitle={
                    education
                        ? ja
                            ? "アップロードした教材・ルーブリック・方針を検索し、出典付きで回答します。"
                            : "Search uploaded materials, rubrics, and policy — every answer cites its source."
                        : ja
                          ? "会社の文書・メール・会議・記憶を検索します。すべての結果に出典があります。"
                          : "Search company documents, mail, meetings, and durable memory — every answer cites its source."
                }
                accent={
                    <div className="mt-5 max-w-2xl">
                        <form
                            className="flex items-center gap-2 rounded-2xl border border-slate-200 bg-white/90 p-2 pl-4 shadow-sm"
                            onSubmit={(e) => { e.preventDefault(); void runSearch(query); }}
                        >
                            <Sparkles className="h-4 w-4 shrink-0 text-indigo-500" />
                            <input
                                ref={searchRef}
                                className="flex-1 bg-transparent text-sm outline-none placeholder:text-slate-400"
                                placeholder={ja ? "文書・メール・会議について質問…" : "Ask about your documents, mail and meetings…"}
                                aria-label={ja ? "ナレッジを検索" : "Search your knowledge"}
                                value={query}
                                onChange={(e) => setQuery(e.target.value)}
                                autoComplete="off"
                                spellCheck={false}
                            />
                            <button
                                type="submit"
                                disabled={busy || !query.trim()}
                                aria-label={ja ? "検索" : "Search"}
                                aria-busy={busy}
                                className="grid h-9 w-9 place-items-center rounded-xl bg-indigo-600 text-white shadow-md hover:bg-indigo-700 disabled:opacity-50"
                            >
                                <ArrowUpRight className="h-4 w-4" />
                            </button>
                        </form>
                    </div>
                }
            />

            {education && (
                <EducationBrainPrompts
                    locale={locale}
                    onSelect={(q) => {
                        setQuery(q);
                        void runSearch(q);
                    }}
                />
            )}

            <div className="grid grid-cols-12 gap-5">
                <main className="col-span-12 space-y-4 lg:col-span-8">
                    {/* Best match */}
                    {error ? (
                        <section className="rounded-2xl border border-rose-200/70 bg-rose-50/70 p-5 text-sm text-rose-700 shadow-sm backdrop-blur" role="alert">
                            {error}
                        </section>
                    ) : notSearched ? (
                        <section className="rounded-2xl border border-slate-200/70 bg-white/85 p-6 shadow-sm backdrop-blur">
                            <div className="mb-3 flex items-center gap-2 text-[11px] font-medium uppercase tracking-[0.18em] text-indigo-500">
                                <Sparkles className="h-3.5 w-3.5" /> {ja ? "ブレインに聞く" : "Ask your Brain"}
                            </div>
                            <p className="font-serif text-lg leading-relaxed text-slate-700">
                                {ja
                                    ? "ファイル、メールのスレッド、添付ファイル、会議の文字起こしを横断して検索します。結果を開くと、その出典の箇所が表示されます。"
                                    : "Search across your files, email threads, attachments and meeting transcripts. Every result opens at the passage it came from."}
                            </p>
                        </section>
                    ) : top ? (
                        <section className="rounded-2xl border border-slate-200/70 bg-white/85 p-6 shadow-sm backdrop-blur">
                            <div className="mb-3 flex items-center gap-2 text-[11px] font-medium uppercase tracking-[0.18em] text-indigo-500">
                                <Sparkles className="h-3.5 w-3.5" /> {ja ? "最も一致した出典" : "Best match"}
                                <span className="normal-case tracking-normal text-slate-400">· {sourceLabel(sourceKindOf(top), top.evidence_type, locale)}</span>
                            </div>
                            <div className="text-sm font-semibold text-slate-800">{top.title}</div>
                            <p className="mt-1 font-serif text-lg leading-relaxed text-slate-800 line-clamp-4">
                                {readableExcerpt(top.content)}
                            </p>
                            <div className="mt-4 flex flex-wrap gap-2">
                                {results!.slice(0, 4).map((r, i) => (
                                    <Citation
                                        key={r.chunk_id}
                                        n={i + 1}
                                        icon={<KindIcon r={r} className="h-3.5 w-3.5 text-slate-600" />}
                                        label={r.title}
                                        onClick={() => toggleExpand(r)}
                                    />
                                ))}
                            </div>
                            <button
                                onClick={() => askAssistant(`Synthesize an answer from Brain for: "${activeQuery.current || query}"`)}
                                className="mt-4 inline-flex items-center gap-1 text-sm text-indigo-500 hover:text-indigo-600"
                            >
                                {ja ? "SHINRAI に出典付きの回答をまとめてもらう" : "Ask Shinrai to synthesize an answer"} <ArrowUpRight className="h-3.5 w-3.5" />
                            </button>
                        </section>
                    ) : null}

                    {/* Source tabs */}
                    <section className="rounded-2xl border border-slate-200/70 bg-white/85 shadow-sm backdrop-blur">
                        <div className="flex items-center justify-between border-b border-slate-100 px-5 pt-4">
                            <nav className="flex flex-wrap gap-6 text-sm" role="tablist">
                                {tabs.map((t) => (
                                    <TabItem key={t.id} active={tab === t.id} onClick={() => setTab(t.id)}>
                                        {t.label}{" "}
                                        {tab === t.id
                                            ? <span className="ml-1 rounded-full bg-indigo-50 px-1.5 text-[10px] text-indigo-600">{t.count}</span>
                                            : <span className="ml-1 text-slate-400">{t.count}</span>}
                                    </TabItem>
                                ))}
                            </nav>
                        </div>

                        {tab === "memory" ? (
                            <div className="space-y-2 px-5 py-4">
                                {factsFailed ? (
                                    <p className="text-sm text-rose-600" role="alert">{ja ? "記憶を読み込めませんでした。" : "Memory could not be loaded."}</p>
                                ) : !facts || facts.length === 0 ? (
                                    <p className="py-6 text-center text-sm text-slate-500">{ja ? "保存された記憶はまだありません。" : "No saved memories yet."}</p>
                                ) : (
                                    facts.map((f) => <MemChip key={f.fact_id} body={f.content} />)
                                )}
                            </div>
                        ) : busy ? (
                            <div className="px-5 py-10 text-center text-sm text-slate-400">{ja ? "検索中…" : "Searching…"}</div>
                        ) : notSearched ? (
                            <div className="px-5 py-12 text-center">
                                <p className="text-sm font-medium text-slate-600">{ja ? "まだ検索していません。" : "Nothing searched yet."}</p>
                                <p className="mt-1 text-sm text-slate-400">{ja ? "上に質問を入力して Enter を押してください。" : "Type a question above and press Enter."}</p>
                            </div>
                        ) : visible.length > 0 ? (
                            <ul className="divide-y divide-slate-100">
                                {visible.map((r) => {
                                    const index = results!.indexOf(r);
                                    const kind = sourceKindOf(r);
                                    const isExpanded = expandedId === r.chunk_id;
                                    const pct = Math.max(8, Math.round((r.score / maxScore) * 100));
                                    const where = locationLabel(r, kind);
                                    return (
                                        <li key={r.chunk_id} className="group px-5 py-4 transition hover:bg-slate-50/60">
                                            <div
                                                role="button"
                                                tabIndex={0}
                                                aria-expanded={isExpanded}
                                                onClick={() => toggleExpand(r)}
                                                onKeyDown={(e) => {
                                                    if (e.key === "Enter" || e.key === " ") { e.preventDefault(); toggleExpand(r); }
                                                }}
                                                className="flex cursor-pointer gap-3"
                                            >
                                                <span className="mt-0.5 grid h-8 w-8 shrink-0 place-items-center rounded-lg bg-slate-50 text-slate-500 ring-1 ring-slate-100">
                                                    <KindIcon r={r} className="h-4 w-4" />
                                                </span>
                                                <div className="min-w-0 flex-1">
                                                    <div className="flex items-center gap-2 text-[11px] text-slate-400">
                                                        <span className="font-medium uppercase tracking-wider">{sourceLabel(kind, r.evidence_type, locale)}</span>
                                                        {where && (<><span>·</span><span>{where}</span></>)}
                                                    </div>
                                                    <div className="mt-0.5 truncate text-sm font-semibold text-slate-800">{r.title}</div>
                                                    <p className={`mt-1 text-sm text-slate-600 ${isExpanded ? "" : "line-clamp-2"}`}>{readableExcerpt(r.content)}</p>
                                                </div>
                                                <div className="flex shrink-0 flex-col items-end gap-1">
                                                    <span className="rounded-md bg-emerald-50 px-1.5 py-0.5 text-[10px] font-medium text-emerald-700">{pct}% {ja ? "一致" : "match"}</span>
                                                    <span className="text-[10px] text-slate-400">#{index + 1}</span>
                                                </div>
                                            </div>

                                            {isExpanded && (
                                                <div className="mt-3 border-t border-slate-100 pt-3" onClick={(e) => e.stopPropagation()}>
                                                    <CitationDocPanel
                                                        citation={{
                                                            ref: index + 1,
                                                            document_id: r.document_id,
                                                            title: r.title,
                                                            chunk_id: r.chunk_id,
                                                            chunk_index: r.chunk_index,
                                                            page_start: r.page_start,
                                                            page_end: r.page_end,
                                                            char_start: 0,
                                                            char_end: r.content.length,
                                                            evidence_type: r.evidence_type,
                                                            quote: r.content.trim(),
                                                        }}
                                                        quoteFocusKey={`brain-${r.chunk_id}`}
                                                    />
                                                    <button
                                                        onClick={() => askAssistant(`About "${r.title}"${where ? ` (${where})` : ""}: ${readableExcerpt(r.content).slice(0, 280)}`)}
                                                        className="mt-3 inline-flex items-center gap-1 text-sm text-indigo-500 hover:text-indigo-600"
                                                    >
                                                        {ja ? "これについてアシスタントに聞く" : "Ask the assistant about this"} <ArrowUpRight className="h-3.5 w-3.5" />
                                                    </button>
                                                </div>
                                            )}
                                        </li>
                                    );
                                })}
                            </ul>
                        ) : (
                            <div className="px-5 py-12 text-center">
                                <p className="text-sm font-medium text-slate-600">
                                    {results && results.length > 0
                                        ? ja ? "このタブに該当する出典はありません。" : "No matching sources of this kind."
                                        : ja ? "一致する出典はありません。" : "No matching sources."}
                                </p>
                                <p className="mt-1 text-sm text-slate-400">
                                    {ja ? "言い方を変えるか、先に文書をブレインに取り込んでください。" : "Try different wording, or add the document to Brain first."}
                                </p>
                            </div>
                        )}
                    </section>
                </main>

                <aside className="col-span-12 space-y-4 lg:col-span-4">
                    <Panel title={ja ? "記憶" : "Memory jar"} icon={<Database className="h-4 w-4 text-violet-500" />}>
                        {factsFailed ? (
                            <p className="text-sm text-rose-600">{ja ? "記憶を読み込めませんでした。" : "Memory could not be loaded."}</p>
                        ) : !facts || facts.length === 0 ? (
                            <p className="text-sm text-slate-400">{ja ? "保存された記憶はまだありません。" : "No saved memories yet."}</p>
                        ) : (
                            facts.slice(0, 6).map((f) => <MemChip key={f.fact_id} body={f.content} />)
                        )}
                        <button
                            onClick={() => askAssistant(ja ? "覚えておいて: " : "Remember that ")}
                            className="mt-2 inline-flex items-center gap-1 text-sm text-indigo-500"
                        >
                            {ja ? "記憶を追加" : "Add a memory"} <ArrowUpRight className="h-3.5 w-3.5" />
                        </button>
                    </Panel>

                    <ConnectorRail
                        connectors={connectors}
                        locale={locale}
                        title={ja ? "接続済みのソース" : "Connected sources"}
                        {...(connState ? { state: connState } : {})}
                    />

                    <Panel title={ja ? "最近の検索" : "Recent asks"} icon={<Clock className="h-4 w-4 text-slate-500" />}>
                        {recent.length === 0 ? (
                            <p className="text-sm text-slate-400">{ja ? "まだ検索していません。" : "No searches yet."}</p>
                        ) : (
                            recent.map((q) => (
                                <RecentAsk key={q} q={q} onClick={() => { setQuery(q); void runSearch(q); }} />
                            ))
                        )}
                    </Panel>

                    <div className="relative overflow-hidden rounded-2xl border border-slate-200 bg-gradient-to-br from-indigo-50 via-white to-rose-50 p-5 text-center">
                        <Quote className="mx-auto mb-1 h-4 w-4 text-indigo-400" />
                        <p className="font-serif text-base italic text-slate-700">&ldquo;Knowledge is silver, memory is gold.&rdquo;</p>
                    </div>
                </aside>
            </div>
        </div>
        </div>
    );
}

/* ── building blocks (classes from the Brain preset) ───────────────────── */
function Citation({ n, icon, label, onClick }: { n: number; icon: ReactNode; label: string; onClick?: () => void }) {
    return (
        <button onClick={onClick} className="inline-flex items-center gap-1.5 rounded-full border border-slate-200 bg-white px-2.5 py-1 text-[11px] text-slate-600 hover:border-indigo-200 hover:bg-indigo-50/40">
            <span className="grid h-4 w-4 place-items-center rounded-full bg-indigo-600 text-[9px] font-semibold text-white">{n}</span>
            {icon}
            <span className="max-w-[16rem] truncate">{label}</span>
        </button>
    );
}

function TabItem({ children, active, onClick }: { children: ReactNode; active?: boolean; onClick?: () => void }) {
    return (
        <button role="tab" aria-selected={!!active} onClick={onClick} className={`relative pb-3 text-sm ${active ? "font-semibold text-indigo-600" : "text-slate-500"}`}>
            <span className="inline-flex items-center gap-1">{children}</span>
            {active && <span className="absolute -bottom-px left-0 right-0 h-0.5 rounded bg-indigo-500" />}
        </button>
    );
}

function Panel({ title, icon, children }: { title: string; icon?: ReactNode; children: ReactNode }) {
    return (
        <div className="rounded-2xl border border-slate-200/70 bg-white/85 p-5 shadow-sm backdrop-blur">
            <div className="mb-3 flex items-center gap-2 text-sm font-semibold text-slate-700">{icon}{title}</div>
            <div className="space-y-2">{children}</div>
        </div>
    );
}

function MemChip({ body }: { body: string }) {
    return (
        <div className="rounded-xl border border-violet-100 bg-violet-50/40 p-3">
            <p className="text-sm text-slate-700">{body}</p>
        </div>
    );
}

function RecentAsk({ q, onClick }: { q: string; onClick?: () => void }) {
    return (
        <button onClick={onClick} className="flex w-full items-start gap-2 rounded-lg px-2 py-1.5 text-left text-sm text-slate-600 hover:bg-slate-50">
            <Search className="mt-0.5 h-3.5 w-3.5 text-slate-400" />
            <span className="line-clamp-1">{q}</span>
        </button>
    );
}
