"use client";

/**
 * Brain — the second-brain search cockpit.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * VERBATIM visual copy of `Homepage Presets/src/routes/brain.tsx` (the design
 * source of truth): the PageHeader hero + search accent, the "Synthesized
 * answer" card, the "Source evidence tabs" section with all five tabs
 * (All sources / Documents / Mail / Meetings / Memory) and the Evidence list,
 * and the right rail (Memory jar · Connected sources · Recent asks · quote).
 * Only the page CONTENT lives here — the shell supplies the sidebar, top search
 * header and assistant dock — so it renders inside a plain max-width wrapper,
 * never AppShell/createFileRoute.
 *
 * The design is wired to REAL backend state, each fail-soft, with the mock's
 * sample content as the fallback so the layout renders fully before a search:
 *  · search      → POST /agent/brain/search (Bearer + x-shinrai-product) →
 *                  ranked chunks → the Evidence list + the Synthesized card.
 *  · evidence    → click-to-expand the CitationDocPanel (the bbox TRUST
 *                  highlight on the real source — the moat) + ask-assistant.
 *  · Memory jar  → listMemoryFacts (durable per-tenant×product facts).
 *  · Recent asks → the user's own recent brain queries (localStorage).
 *  · ?q= deep-link + "/" focus shortcut drive the same real search.
 * When there is no search yet (or no backend) the mock's SAMPLE content renders
 * so the whole design is visible — mirroring email/page.tsx's usingSample.
 */
import { CitationDocPanel } from "@/components/sources/CitationDocPanel";
import { EducationBrainPrompts } from "@/components/education/EducationBrainPrompts";
import { useApp } from "@/lib/app-context";
import { ConnectorRail, useConnectorData } from "@/components/connectors/ConnectorSurfaces";
import { listMemoryFacts, type BrainSearchResult, type MemoryFact } from "@/lib/coreClient";
import { productPath } from "@/lib/product-routes";
import { PageHeader } from "@/components/shell/PageHeader";
import { PageJapanBackdrop } from "@/components/shell/ShellPageBackdrop";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import {
    Sparkles, ArrowUpRight, Quote, Clock, Link2, Database, Filter, Search, Star, FileText, Table,
} from "lucide-react";
import { SiGmail, SiGooglecalendar, SiNotion, SiGoogledrive, SiGooglemeet } from "react-icons/si";

interface BrainSearchResponse {
    results: BrainSearchResult[];
    dense_used?: boolean;
    rerank_used?: boolean;
}

type TabId = "all" | "documents" | "mail" | "meetings" | "memory";
const RECENT_KEY = "shinrai.brain.recent";

/* ── local helpers ──────────────────────────────────────────────────────── */
function readLocal<T>(key: string, fallback: T): T {
    if (typeof window === "undefined") return fallback;
    try { const raw = localStorage.getItem(key); return raw ? (JSON.parse(raw) as T) : fallback; } catch { return fallback; }
}
function writeLocal(key: string, value: unknown) { try { localStorage.setItem(key, JSON.stringify(value)); } catch { /* ignore */ } }

export default function BrainPage() {
    return (
        <Suspense>
            <BrainPageInner />
        </Suspense>
    );
}

function BrainPageInner() {
    const { session, product, locale } = useApp();
    const opts = session ? { token: session.token, product, locale } : null;
    // A2 — real connector health for "Connected sources" (fail-soft).
    const { connectors } = useConnectorData(opts);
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
    const [recent, setRecent] = useState<string[]>(() => readLocal<string[]>(RECENT_KEY, []));
    const [tab, setTab] = useState<TabId>("all");

    const searchRef = useRef<HTMLInputElement>(null);
    const autoRan = useRef(false);
    const activeQuery = useRef("");

    /* ── durable memory (fail-soft: any failure → sample jar) ─────────────── */
    useEffect(() => {
        if (!session) return;
        let cancelled = false;
        listMemoryFacts({ token: session.token, product })
            .then((f) => { if (!cancelled) setFacts(f); })
            .catch(() => { if (!cancelled) setFacts(null); });
        return () => { cancelled = true; };
    }, [session, product]);

    /* ── real GBrain search (the endpoint the console always used) ────────── */
    const runSearch = useCallback(
        async (raw: string) => {
            const q = raw.trim();
            if (!session || !q || busy) return;
            activeQuery.current = q;
            setBusy(true);
            setError(null);
            setExpandedId(null);
            setTab("all");
            try {
                const res = await fetch("/agent/brain/search", {
                    method: "POST",
                    headers: {
                        Authorization: `Bearer ${session.token}`,
                        "x-shinrai-product": product,
                        "Content-Type": "application/json",
                    },
                    body: JSON.stringify({ query: q }),
                });
                if (!res.ok) {
                    throw new Error(
                        res.status === 503
                            ? "The knowledge base is unavailable right now."
                            : "Search failed — try again in a moment.",
                    );
                }
                const data = (await res.json()) as BrainSearchResponse;
                setResults(data.results ?? []);
                setHasSearched(true);
                setRecent((prev) => {
                    const next = [q, ...prev.filter((r) => r !== q)].slice(0, 5);
                    writeLocal(RECENT_KEY, next);
                    return next;
                });
            } catch (err) {
                setError(err instanceof Error ? err.message : "Search failed — try again.");
                setResults(null);
                setHasSearched(true);
            } finally {
                setBusy(false);
            }
        },
        [session, product, busy],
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

    /* Before any real search (or on hard error) the mock's sample renders in full. */
    const usingSample = !hasSearched && !error;
    const top = results && results.length > 0 ? results[0] : null;

    /* Tab counts reflect the real result set (or the mock's sample counts). */
    const docCount = results ? results.length : 0;
    const memCount = facts?.length ?? 0;
    const tabs: { id: TabId; label: string; count: number }[] = usingSample
        ? [
              { id: "all", label: "All sources", count: 14 },
              { id: "documents", label: "Documents", count: 6 },
              { id: "mail", label: "Mail", count: 4 },
              { id: "meetings", label: "Meetings", count: 3 },
              { id: "memory", label: "Memory", count: 1 },
          ]
        : [
              { id: "all", label: "All sources", count: docCount },
              { id: "documents", label: "Documents", count: docCount },
              { id: "mail", label: "Mail", count: 0 },
              { id: "meetings", label: "Meetings", count: 0 },
              { id: "memory", label: "Memory", count: memCount },
          ];

    const memSample = !facts || facts.length === 0;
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
                        ? locale === "ja"
                            ? "教材と方針を検索"
                            : "Search materials & policy"
                        : "Ask your second brain"
                }
                subtitle={
                    education
                        ? locale === "ja"
                            ? "アップロードした教材・ルーブリック・方針を検索し、出典付きで回答します。"
                            : "Search uploaded materials, rubrics, and policy — every answer cites its source."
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
                                placeholder="What did we decide about the Q3 budget for the platform team?"
                                aria-label="Search your knowledge"
                                value={query}
                                onChange={(e) => setQuery(e.target.value)}
                                autoComplete="off"
                                spellCheck={false}
                            />
                            <button
                                type="submit"
                                disabled={busy || !query.trim()}
                                aria-label="Search"
                                aria-busy={busy}
                                className="grid h-9 w-9 place-items-center rounded-xl bg-indigo-600 text-white shadow-md hover:bg-indigo-700 disabled:opacity-50"
                            >
                                <ArrowUpRight className="h-4 w-4" />
                            </button>
                        </form>
                        <div className="mt-2 flex flex-wrap gap-1.5">
                            {["Last 30 days", "Only my meetings", "Docs + Notion", "Include memory"].map((c) => (
                                <button key={c} className="rounded-full border border-slate-200 bg-white/70 px-2.5 py-1 text-[11px] text-slate-600 hover:bg-slate-50">
                                    {c}
                                </button>
                            ))}
                        </div>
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
                    {/* Synthesized answer */}
                    {error ? (
                        <section className="rounded-2xl border border-rose-200/70 bg-rose-50/70 p-5 text-sm text-rose-700 shadow-sm backdrop-blur" role="alert">
                            {error}
                        </section>
                    ) : usingSample ? (
                        <section className="rounded-2xl border border-slate-200/70 bg-white/85 p-6 shadow-sm backdrop-blur">
                            <div className="mb-3 flex items-center gap-2 text-[11px] font-medium uppercase tracking-[0.18em] text-indigo-500">
                                <Sparkles className="h-3.5 w-3.5" /> Synthesized answer
                            </div>
                            <p className="font-serif text-lg leading-relaxed text-slate-800">
                                The platform team&apos;s Q3 budget was capped at <span className="rounded bg-amber-100/60 px-1 text-slate-900">¥42.8M</span>,
                                a 6% increase over Q2. Hiring is frozen at 12 FTE; infra spend moved from
                                on-prem to managed services after the Jul 2 architecture review.
                            </p>
                            <div className="mt-4 flex flex-wrap gap-2">
                                <Citation n={1} icon={<SiNotion className="h-3.5 w-3.5 text-slate-800" />} label="Q3 Planning · Notion" />
                                <Citation n={2} icon={<SiGmail className="h-3.5 w-3.5 text-[#EA4335]" />} label="Re: Budget sign-off — Arjun" />
                                <Citation n={3} icon={<SiGooglemeet className="h-3.5 w-3.5 text-[#00897B]" />} label="Architecture Review · Jul 2" />
                                <Citation n={4} icon={<Database className="h-3.5 w-3.5 text-violet-600" />} label="Memory · budget-caps" />
                            </div>
                        </section>
                    ) : top ? (
                        <section className="rounded-2xl border border-slate-200/70 bg-white/85 p-6 shadow-sm backdrop-blur">
                            <div className="mb-3 flex items-center gap-2 text-[11px] font-medium uppercase tracking-[0.18em] text-indigo-500">
                                <Sparkles className="h-3.5 w-3.5" /> Synthesized answer
                            </div>
                            <p className="font-serif text-lg leading-relaxed text-slate-800 line-clamp-4">
                                {top.content}
                            </p>
                            <div className="mt-4 flex flex-wrap gap-2">
                                {results!.slice(0, 4).map((r, i) => (
                                    <Citation
                                        key={r.chunk_id}
                                        n={i + 1}
                                        icon={r.evidence_type === "table" ? <Table className="h-3.5 w-3.5 text-slate-600" /> : <FileText className="h-3.5 w-3.5 text-slate-600" />}
                                        label={r.title}
                                        onClick={() => toggleExpand(r)}
                                    />
                                ))}
                            </div>
                            <button
                                onClick={() => askAssistant(`Synthesize an answer from Brain for: "${activeQuery.current || query}"`)}
                                className="mt-4 inline-flex items-center gap-1 text-sm text-indigo-500 hover:text-indigo-600"
                            >
                                Ask Shinrai to synthesize an answer <ArrowUpRight className="h-3.5 w-3.5" />
                            </button>
                        </section>
                    ) : null}

                    {/* Source evidence tabs */}
                    <section className="rounded-2xl border border-slate-200/70 bg-white/85 shadow-sm backdrop-blur">
                        <div className="flex items-center justify-between border-b border-slate-100 px-5 pt-4">
                            <nav className="flex gap-6 text-sm">
                                {tabs.map((t) => (
                                    <TabItem key={t.id} active={tab === t.id} onClick={() => setTab(t.id)}>
                                        {t.label}{" "}
                                        {tab === t.id
                                            ? <span className="ml-1 rounded-full bg-indigo-50 px-1.5 text-[10px] text-indigo-600">{t.count}</span>
                                            : <span className="ml-1 text-slate-400">{t.count}</span>}
                                    </TabItem>
                                ))}
                            </nav>
                            <button className="flex items-center gap-1 pb-3 text-sm text-slate-500">
                                <Filter className="h-3.5 w-3.5" /> Filter
                            </button>
                        </div>

                        {busy ? (
                            <div className="px-5 py-10 text-center text-sm text-slate-400">Searching…</div>
                        ) : usingSample ? (
                            <ul className="divide-y divide-slate-100">
                                <Evidence
                                    icon={<SiNotion className="h-4 w-4 text-slate-800" />}
                                    kind="Notion doc"
                                    title="Q3 Platform Planning — v3"
                                    snippet="…final cap agreed at ¥42.8M (see line 14). Hiring frozen at 12 FTE for the quarter; overflow requests route to the exec committee…"
                                    meta="Updated 3d ago · by Arjun Mehta"
                                    score={0.94}
                                />
                                <Evidence
                                    icon={<SiGmail className="h-4 w-4 text-[#EA4335]" />}
                                    kind="Email"
                                    title="Re: Budget sign-off — final numbers"
                                    snippet="…confirming ¥42.8M ceiling. Please treat 12 FTE as the hard hiring limit until Oct 1…"
                                    meta="Arjun Mehta → you · Jul 6"
                                    score={0.91}
                                />
                                <Evidence
                                    icon={<SiGooglemeet className="h-4 w-4 text-[#00897B]" />}
                                    kind="Meeting transcript"
                                    title="Architecture Review — 02 Jul"
                                    snippet="Hiroshi: 'let's move the observability stack off on-prem before we lock the budget.' Arjun: 'agreed, we'll book it as managed services…'"
                                    meta="46 min · 8 attendees · transcript available"
                                    score={0.87}
                                />
                                <Evidence
                                    icon={<Database className="h-4 w-4 text-violet-600" />}
                                    kind="Durable memory"
                                    title="Rule · budget-caps"
                                    snippet="Platform budget caps must be recorded within 24h of any exec-committee decision, and mirrored to the finance workbook."
                                    meta="Written by you · pinned"
                                    score={0.82}
                                />
                                <Evidence
                                    icon={<SiGoogledrive className="h-4 w-4 text-[#0F9D58]" />}
                                    kind="Spreadsheet"
                                    title="FY26 · Platform.xlsx · sheet 'Q3'"
                                    snippet="Row 14 — total operating: 42,800,000 JPY. Delta vs Q2: +6.1%."
                                    meta="Owner: Finance · viewed 1d ago"
                                    score={0.78}
                                />
                            </ul>
                        ) : results && results.length > 0 ? (
                            <ul className="divide-y divide-slate-100">
                                {results.map((r, index) => {
                                    const isExpanded = expandedId === r.chunk_id;
                                    const pct = Math.max(8, Math.round((r.score / maxScore) * 100));
                                    const pageLabel = r.page_end !== r.page_start ? `p.${r.page_start}–${r.page_end}` : `p.${r.page_start}`;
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
                                                    {r.evidence_type === "table" ? <Table className="h-4 w-4" /> : <FileText className="h-4 w-4" />}
                                                </span>
                                                <div className="min-w-0 flex-1">
                                                    <div className="flex items-center gap-2 text-[11px] text-slate-400">
                                                        <span className="font-medium uppercase tracking-wider">{r.evidence_type === "table" ? "Table" : "Document"}</span>
                                                        <span>·</span>
                                                        <span>{pageLabel}</span>
                                                    </div>
                                                    <div className="mt-0.5 truncate text-sm font-semibold text-slate-800">{r.title}</div>
                                                    <p className={`mt-1 text-sm text-slate-600 ${isExpanded ? "" : "line-clamp-2"}`}>{r.content}</p>
                                                </div>
                                                <div className="flex shrink-0 flex-col items-end gap-1">
                                                    <span className="rounded-md bg-emerald-50 px-1.5 py-0.5 text-[10px] font-medium text-emerald-700">{pct}% match</span>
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
                                                        onClick={() => askAssistant(`About "${r.title}" (p.${r.page_start}): ${r.content.slice(0, 280)}`)}
                                                        className="mt-3 inline-flex items-center gap-1 text-sm text-indigo-500 hover:text-indigo-600"
                                                    >
                                                        Ask the assistant about this <ArrowUpRight className="h-3.5 w-3.5" />
                                                    </button>
                                                </div>
                                            )}
                                        </li>
                                    );
                                })}
                            </ul>
                        ) : (
                            <div className="px-5 py-12 text-center">
                                <p className="text-sm font-medium text-slate-600">No matching sources.</p>
                                <p className="mt-1 text-sm text-slate-400">Try different wording, or ingest the document into Brain first.</p>
                            </div>
                        )}
                    </section>
                </main>

                <aside className="col-span-12 space-y-4 lg:col-span-4">
                    <Panel title="Memory jar" icon={<Database className="h-4 w-4 text-violet-500" />}>
                        {memSample ? (
                            <>
                                <MemChip label="budget-caps" body="Cap decisions must be logged within 24h." />
                                <MemChip label="meeting-notes" body="All exec meetings get a 3-bullet TL;DR." />
                                <MemChip label="tone" body="Reply in the sender's language by default." />
                            </>
                        ) : (
                            facts!.slice(0, 6).map((f) => <MemChip key={f.fact_id} body={f.content} />)
                        )}
                        <button
                            onClick={() => askAssistant("Remember that ")}
                            className="mt-2 inline-flex items-center gap-1 text-sm text-indigo-500"
                        >
                            Add a memory <ArrowUpRight className="h-3.5 w-3.5" />
                        </button>
                    </Panel>

                    {/* A2 — REAL connector health (same component as the Assistant rail).
                        In preview (no session) the mock sources render instead. */}
                    {opts ? (
                        <ConnectorRail
                            connectors={connectors}
                            locale={locale}
                            title="Connected sources"
                        />
                    ) : (
                        <Panel title="Connected sources" icon={<Link2 className="h-4 w-4 text-slate-500" />}>
                            <Source icon={<SiGmail className="h-4 w-4 text-[#EA4335]" />} name="Gmail" stat="12,480 msgs · indexed 2m ago" />
                            <Source icon={<SiGooglecalendar className="h-4 w-4 text-[#4285F4]" />} name="Calendar" stat="420 events · indexed 5m ago" />
                            <Source icon={<SiGooglemeet className="h-4 w-4 text-[#00897B]" />} name="Meet" stat="86 transcripts" />
                            <Source icon={<SiNotion className="h-4 w-4 text-slate-800" />} name="Notion" stat="1,204 pages" />
                            <Source icon={<SiGoogledrive className="h-4 w-4 text-[#0F9D58]" />} name="Drive" stat="3,910 files" />
                        </Panel>
                    )}

                    <Panel title="Recent asks" icon={<Clock className="h-4 w-4 text-slate-500" />}>
                        {recent.length === 0 ? (
                            <>
                                <RecentAsk q="Who owns the vendor renewal for Datadog?" onClick={() => { setQuery("Who owns the vendor renewal for Datadog?"); void runSearch("Who owns the vendor renewal for Datadog?"); }} />
                                <RecentAsk q="Summarise last week's exec meetings." onClick={() => { setQuery("Summarise last week's exec meetings."); void runSearch("Summarise last week's exec meetings."); }} />
                                <RecentAsk q="Draft a reply to the finance audit request." onClick={() => { setQuery("Draft a reply to the finance audit request."); void runSearch("Draft a reply to the finance audit request."); }} />
                            </>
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

/* ── building blocks (verbatim classes from the Brain preset) ───────────── */
function Citation({ n, icon, label, onClick }: { n: number; icon: ReactNode; label: string; onClick?: () => void }) {
    return (
        <button onClick={onClick} className="inline-flex items-center gap-1.5 rounded-full border border-slate-200 bg-white px-2.5 py-1 text-[11px] text-slate-600 hover:border-indigo-200 hover:bg-indigo-50/40">
            <span className="grid h-4 w-4 place-items-center rounded-full bg-indigo-600 text-[9px] font-semibold text-white">{n}</span>
            {icon}
            <span className="max-w-[16rem] truncate">{label}</span>
        </button>
    );
}

function Evidence({ icon, kind, title, snippet, meta, score }: { icon: ReactNode; kind: string; title: string; snippet: string; meta: string; score: number }) {
    return (
        <li className="group flex gap-3 px-5 py-4 transition hover:bg-slate-50/60">
            <span className="mt-0.5 grid h-8 w-8 shrink-0 place-items-center rounded-lg bg-slate-50 ring-1 ring-slate-100">{icon}</span>
            <div className="min-w-0 flex-1">
                <div className="flex items-center gap-2 text-[11px] text-slate-400">
                    <span className="font-medium uppercase tracking-wider">{kind}</span>
                    <span>·</span>
                    <span>{meta}</span>
                </div>
                <div className="mt-0.5 text-sm font-semibold text-slate-800">{title}</div>
                <p className="mt-1 text-sm text-slate-600">{snippet}</p>
            </div>
            <div className="flex shrink-0 flex-col items-end gap-1">
                <span className="rounded-md bg-emerald-50 px-1.5 py-0.5 text-[10px] font-medium text-emerald-700">
                    {Math.round(score * 100)}% match
                </span>
                <button className="text-slate-300 group-hover:text-amber-400"><Star className="h-4 w-4" /></button>
            </div>
        </li>
    );
}

function TabItem({ children, active, onClick }: { children: ReactNode; active?: boolean; onClick?: () => void }) {
    return (
        <button onClick={onClick} className={`relative pb-3 text-sm ${active ? "font-semibold text-indigo-600" : "text-slate-500"}`}>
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

function MemChip({ label, body }: { label?: string; body: string }) {
    return (
        <div className="rounded-xl border border-violet-100 bg-violet-50/40 p-3">
            {label && <div className="text-[11px] font-semibold uppercase tracking-wider text-violet-700">{label}</div>}
            <p className={`${label ? "mt-0.5 " : ""}text-sm text-slate-700`}>{body}</p>
        </div>
    );
}

function Source({ icon, name, stat }: { icon: ReactNode; name: string; stat: string }) {
    return (
        <div className="flex items-center justify-between rounded-lg px-2 py-1.5 hover:bg-slate-50">
            <div className="flex items-center gap-2 text-sm text-slate-700">{icon}{name}</div>
            <div className="text-[11px] text-slate-400">{stat}</div>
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
