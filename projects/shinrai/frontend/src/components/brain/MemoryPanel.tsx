"use client";

/**
 * MemoryPanel — "what the assistant remembers about you" (memory v2 / M-A).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Read-only, inspectable view of the durable per-(tenant × product) semantic
 * facts the assistant has learned. ns-gated server-side (the facts come from
 * the verified principal, never a body), so a corp fact is never visible from
 * an edu session. Best-effort: any failure collapses the panel silently — it is
 * additive context, never load-bearing.
 */
import { NavIconBrain } from "@/components/ui/NavIcons";
import { useApp } from "@/lib/app-context";
import { listMemoryFacts, type MemoryFact } from "@/lib/coreClient";
import { useEffect, useMemo, useState } from "react";

function formatRelative(iso: string, locale: string): string {
    const then = new Date(iso).getTime();
    if (Number.isNaN(then)) return "";
    const diffMs = Date.now() - then;
    const days = Math.floor(diffMs / (1000 * 60 * 60 * 24));
    if (locale === "ja") {
        if (days < 1) return "今日";
        if (days === 1) return "昨日";
        if (days < 30) return `${days}日前`;
        return new Date(iso).toLocaleDateString("ja-JP", { month: "short", day: "numeric" });
    }
    if (days < 1) return "today";
    if (days === 1) return "yesterday";
    if (days < 30) return `${days}d ago`;
    return new Date(iso).toLocaleDateString("en-US", { month: "short", day: "numeric" });
}

function MemoryFactCard({ fact, locale }: { fact: MemoryFact; locale: string }) {
    const seen = formatRelative(fact.last_seen || fact.first_seen, locale);
    const seenLabel = locale === "ja" ? `最終更新 ${seen}` : `Updated ${seen}`;

    return (
        <li className="brain-memory-card">
            <p className="brain-memory-content">{fact.content}</p>
            {seen && (
                <p className="brain-memory-meta">
                    <span className="brain-memory-meta-dot" aria-hidden="true" />
                    <span>{seenLabel}</span>
                </p>
            )}
        </li>
    );
}

export function MemoryPanel() {
    const { session, product, messages, locale } = useApp();
    const [facts, setFacts] = useState<MemoryFact[] | null>(null);

    useEffect(() => {
        if (!session) return;
        let cancelled = false;
        listMemoryFacts({ token: session.token, product })
            .then((f) => {
                if (!cancelled) setFacts(f);
            })
            .catch(() => {
                if (!cancelled) setFacts(null);
            });
        return () => {
            cancelled = true;
        };
    }, [session, product]);

    const readOnlyNote = useMemo(
        () =>
            locale === "ja"
                ? "読み取り専用 — 事実は会話から自動的に学習されます。"
                : "Read-only — facts are learned automatically from your conversations.",
        [locale],
    );

    if (facts === null) return null;

    return (
        <section className="brain-memory-panel" aria-labelledby="brain-memory-heading">
            <header className="brain-memory-header">
                <div className="brain-memory-title-row">
                    <span className="brain-memory-icon" aria-hidden="true">
                        <NavIconBrain className="h-4 w-4" />
                    </span>
                    <h2 id="brain-memory-heading" className="brain-memory-title">
                        {messages.memoryPanelTitle}
                    </h2>
                    {facts.length > 0 && (
                        <span className="brain-memory-count tabular">{facts.length}</span>
                    )}
                </div>
                <p className="brain-memory-hint">{messages.memoryPanelHint}</p>
                <p className="brain-memory-readonly">{readOnlyNote}</p>
            </header>
            {facts.length === 0 ? (
                <p className="brain-memory-empty">{messages.memoryPanelEmpty}</p>
            ) : (
                <ul className="brain-memory-list">
                    {facts.map((f) => (
                        <MemoryFactCard key={f.fact_id} fact={f} locale={locale} />
                    ))}
                </ul>
            )}
        </section>
    );
}
