"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useEffect, useState } from "react";
import {
    FactoryWorkflowBanner,
    FactoryWorkflowSurface,
} from "@/components/factory/FactoryWorkflow";
import { PageHeader } from "@/components/ui/PageHeader";
import { useApp } from "@/lib/app-context";
import {
    draftFactoryCaseQuote,
    draftQuote,
    getFactoryCase,
    matchQuotes,
    type FactoryCaseDetail,
    type QuoteMatchRow,
} from "@/lib/coreClient";
import { factoryPageText, factoryText } from "@/lib/factoryWorkflow";
import { productPath } from "@/lib/product-routes";

export default function QuotesPage() {
    const { session, messages, product, locale } = useApp();
    const searchParams = useSearchParams();
    const caseId = searchParams.get("case");
    const [brief, setBrief] = useState("");
    const [busy, setBusy] = useState(false);
    const [drafting, setDrafting] = useState(false);
    const [matches, setMatches] = useState<QuoteMatchRow[]>([]);
    const [note, setNote] = useState<string | null>(null);
    const [draft, setDraft] = useState("");
    const [caseDetail, setCaseDetail] = useState<FactoryCaseDetail | null>(null);

    useEffect(() => {
        if (!session || !caseId || product !== "factory") return;
        let cancelled = false;
        void (async () => {
            try {
                const res = await getFactoryCase({ token: session.token, product }, caseId);
                if (cancelled) return;
                setCaseDetail(res.case);
                setBrief(
                    res.case.quote_brief?.trim() ||
                        `${res.case.customer_en} / ${res.case.title_en} / ${res.case.progress_en}`,
                );
                if (res.case.quote_draft_md) setDraft(res.case.quote_draft_md);
            } catch {
                if (!cancelled) setCaseDetail(null);
            }
        })();
        return () => {
            cancelled = true;
        };
    }, [caseId, product, session]);

    if (product !== "factory") {
        return (
            <div className="p-6 text-[var(--fg)]">
                <p>{messages.featureUnavailableDesc}</p>
            </div>
        );
    }

    async function onMatch() {
        if (!session || !brief.trim()) return;
        setBusy(true);
        setNote(null);
        try {
            const res = await matchQuotes({ token: session.token, product }, brief.trim());
            setMatches(res.matches);
            setNote(locale === "ja" ? res.note_ja : res.note_en);
        } catch {
            setMatches([]);
            setNote(messages.quotesNoMatches);
        } finally {
            setBusy(false);
        }
    }

    async function onDraft() {
        if (!session || !brief.trim()) return;
        setDrafting(true);
        setNote(null);
        try {
            if (caseId) {
                const res = await draftFactoryCaseQuote({ token: session.token, product }, caseId, locale, brief.trim());
                setCaseDetail(res.case);
                setDraft(res.case.quote_draft_md ?? "");
                setNote(locale === "ja" ? "見積ドラフトを案件に保存しました。" : "Mitsumori draft saved on the case.");
            } else {
                const res = await draftQuote({ token: session.token, product }, brief.trim(), locale);
                setMatches(res.matches);
                setDraft(res.draft_md);
                setNote(locale === "ja" ? res.note_ja : res.note_en);
            }
        } catch {
            setDraft("");
            setNote(factoryPageText(locale, "quotes", "draftError"));
        } finally {
            setDrafting(false);
        }
    }

    return (
        <div className="factory-command-page flex h-full min-h-0 flex-col">
            <PageHeader title={messages.quotes} variant="compact" />
            <div className="factory-command-scroll">
                <FactoryWorkflowBanner
                    active="quotes"
                    locale={locale}
                    caseId={caseId}
                    title={factoryPageText(locale, "quotes", "bannerTitle")}
                    metrics={[
                        {
                            label: factoryPageText(locale, "quotes", "metricSpecInput"),
                            value: brief.trim()
                                ? factoryPageText(locale, "quotes", "metricReady")
                                : factoryPageText(locale, "quotes", "metricMissing"),
                            tone: brief.trim() ? "ready" : "waiting",
                        },
                        {
                            label: factoryPageText(locale, "quotes", "metricMatches"),
                            value: String(matches.length),
                            tone: matches.length > 0 ? "ready" : "waiting",
                        },
                        {
                            label: factoryPageText(locale, "quotes", "metricDraft"),
                            value: draft
                                ? factoryPageText(locale, "quotes", "metricDraftReady")
                                : factoryPageText(locale, "quotes", "metricNotYet"),
                            tone: draft ? "ready" : "waiting",
                        },
                    ]}
                />
                <FactoryWorkflowSurface>
                    {caseDetail ? (
                        <section className="factory-command-section factory-linked-case-panel">
                            <div className="factory-command-section-header">
                                <div>
                                    <p className="factory-section-kicker">{caseDetail.case_id}</p>
                                    <h2>
                                        {factoryText(locale, {
                                            en: caseDetail.title_en,
                                            ja: caseDetail.title_ja,
                                        })}
                                    </h2>
                                    <p className="factory-command-muted">
                                        {factoryText(locale, {
                                            en: caseDetail.customer_en,
                                            ja: caseDetail.customer_ja,
                                        })}
                                    </p>
                                </div>
                                <Link
                                    className="shinrai-btn shinrai-btn-ghost"
                                    href={productPath("factory", `cases/${encodeURIComponent(caseDetail.case_id)}`)}
                                >
                                    {factoryPageText(locale, "cockpit", "openCase")}
                                </Link>
                            </div>
                        </section>
                    ) : (
                        <section className="factory-command-section factory-linked-case-panel">
                            <div className="factory-command-section-header">
                                <h2>{factoryPageText(locale, "cockpit", "listTitle")}</h2>
                                <Link className="shinrai-btn shinrai-btn-primary" href={productPath("factory", "cases")}>
                                    {factoryPageText(locale, "cockpit", "listTitle")}
                                </Link>
                            </div>
                        </section>
                    )}
                    <section className="factory-command-section factory-quote-workbench">
                        <div className="factory-command-section-header">
                            <div>
                                <h2>{factoryPageText(locale, "quotes", "workbenchTitle")}</h2>
                            </div>
                        </div>
                        <textarea
                            className="factory-quote-textarea"
                            placeholder={messages.quotesBriefPlaceholder}
                            value={brief}
                            onChange={(e) => setBrief(e.target.value)}
                        />
                        <div className="flex flex-wrap gap-2">
                            <button
                                type="button"
                                className="shinrai-btn shinrai-btn-primary w-fit"
                                disabled={busy || !brief.trim() || !session}
                                onClick={() => void onMatch()}
                            >
                                {busy ? messages.quotesMatching : messages.quotesMatch}
                            </button>
                            <button
                                type="button"
                                className="shinrai-btn shinrai-btn-ghost w-fit"
                                disabled={drafting || !brief.trim() || !session}
                                onClick={() => void onDraft()}
                            >
                                {drafting
                                    ? factoryPageText(locale, "quotes", "drafting")
                                    : factoryPageText(locale, "quotes", "draftQuote")}
                            </button>
                        </div>
                    </section>
                    {note && <p className="factory-note">{note}</p>}
                    {draft && (
                        <section className="factory-command-section">
                            <div className="factory-command-section-header">
                                <div>
                                    <h2>{factoryPageText(locale, "quotes", "draftTitle")}</h2>
                                </div>
                                <button
                                    type="button"
                                    className="shinrai-btn shinrai-btn-ghost w-fit"
                                    onClick={() => void navigator.clipboard?.writeText(draft)}
                                >
                                    {factoryPageText(locale, "quotes", "copy")}
                                </button>
                            </div>
                            <textarea
                                className="factory-quote-draft"
                                value={draft}
                                onChange={(e) => setDraft(e.target.value)}
                            />
                        </section>
                    )}
                    {matches.length > 0 && (
                        <section className="factory-command-section">
                            <div className="factory-command-section-header">
                                <div>
                                    <h2>{factoryPageText(locale, "quotes", "evidenceTitle")}</h2>
                                </div>
                            </div>
                            <ul className="factory-quote-match-list">
                                {matches.map((m) => (
                                    <li key={m.id} className="factory-quote-match-row">
                                        <div>
                                            <span className="font-medium">{m.source_title}</span>
                                            <span className="text-xs text-[var(--color-muted)]">
                                                {messages.quotesMatchScore}: {Math.round(m.score * 100)}%
                                            </span>
                                        </div>
                                        <p>{m.excerpt}</p>
                                    </li>
                                ))}
                            </ul>
                        </section>
                    )}
                </FactoryWorkflowSurface>
            </div>
        </div>
    );
}
