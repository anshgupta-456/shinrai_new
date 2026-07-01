"use client";

import { useState } from "react";
import { PageHeader } from "@/components/ui/PageHeader";
import { useApp } from "@/lib/app-context";
import { matchQuotes, type QuoteMatchRow } from "@/lib/coreClient";

export default function QuotesPage() {
    const { session, messages, product, locale } = useApp();
    const [brief, setBrief] = useState("");
    const [busy, setBusy] = useState(false);
    const [matches, setMatches] = useState<QuoteMatchRow[]>([]);
    const [note, setNote] = useState<string | null>(null);

    if (product !== "corporate") {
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

    return (
        <div className="flex h-full min-h-0 flex-col gap-6 p-6">
            <PageHeader title={messages.quotes} subtitle={messages.quotesSubtitle} />
            <div className="flex max-w-3xl flex-col gap-3">
                <textarea
                    className="min-h-[120px] w-full rounded-lg border border-[var(--border)] bg-[var(--surface)] p-3 text-sm"
                    placeholder={messages.quotesBriefPlaceholder}
                    value={brief}
                    onChange={(e) => setBrief(e.target.value)}
                />
                <button
                    type="button"
                    className="shinrai-btn shinrai-btn-primary w-fit"
                    disabled={busy || !brief.trim() || !session}
                    onClick={() => void onMatch()}
                >
                    {busy ? messages.quotesMatching : messages.quotesMatch}
                </button>
                <p className="text-xs text-[var(--color-muted)]">{messages.quotesDraftSoon}</p>
            </div>
            {note && <p className="text-sm text-[var(--color-gold)]">{note}</p>}
            {matches.length > 0 && (
                <ul className="flex max-w-4xl flex-col gap-4">
                    {matches.map((m) => (
                        <li
                            key={m.id}
                            className="rounded-lg border border-[var(--border)] bg-[var(--surface)] p-4"
                        >
                            <div className="mb-2 flex items-baseline justify-between gap-2">
                                <span className="font-medium">{m.source_title}</span>
                                <span className="text-xs text-[var(--color-muted)]">
                                    {messages.quotesMatchScore}: {Math.round(m.score * 100)}%
                                </span>
                            </div>
                            <p className="whitespace-pre-wrap text-sm text-[var(--fg)]">{m.excerpt}</p>
                        </li>
                    ))}
                </ul>
            )}
        </div>
    );
}
