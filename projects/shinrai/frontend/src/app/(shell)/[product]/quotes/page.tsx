"use client";

import { useState } from "react";
import { PageHeader } from "@/components/ui/PageHeader";
import { WorkflowRail } from "@/components/ui/WorkflowRail";
import { useApp } from "@/lib/app-context";
import { draftQuote, matchQuotes, type QuoteMatchRow } from "@/lib/coreClient";

const SAMPLE_RFQ_BRIEF =
    "田中商事 / フランジ部品A / SS400 / 160mm x 100mm / φ40中心穴 / 4 x φ12ボルト穴 / 公差±0.1mm / 表面処理なし / 数量50個";

export default function QuotesPage() {
    const { session, messages, product, locale } = useApp();
    const [brief, setBrief] = useState("");
    const [busy, setBusy] = useState(false);
    const [drafting, setDrafting] = useState(false);
    const [matches, setMatches] = useState<QuoteMatchRow[]>([]);
    const [note, setNote] = useState<string | null>(null);
    const [draft, setDraft] = useState("");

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
            const res = await draftQuote({ token: session.token, product }, brief.trim(), locale);
            setMatches(res.matches);
            setDraft(res.draft_md);
            setNote(locale === "ja" ? res.note_ja : res.note_en);
        } catch {
            setDraft("");
            setNote(locale === "ja" ? "見積ドラフトを作成できませんでした。" : "Could not create quote draft.");
        } finally {
            setDrafting(false);
        }
    }

    return (
        <div className="flex h-full min-h-0 flex-col gap-6 p-6">
            <PageHeader title={messages.quotes} subtitle={messages.quotesSubtitle} />
            <WorkflowRail
                title={locale === "ja" ? "見積ワークフロー" : "Quote workflow"}
                steps={[
                    {
                        label: locale === "ja" ? "仕様確定" : "Confirmed spec",
                        detail:
                            locale === "ja"
                                ? "Drawings/Sketchで確認した寸法・材質・数量を使う"
                                : "Use reviewed dimensions, material, and quantity from Drawings/Sketch.",
                        state: brief.trim() ? "ready" : "waiting",
                    },
                    {
                        label: locale === "ja" ? "過去見積検索" : "Quote history",
                        detail:
                            matches.length > 0
                                ? locale === "ja"
                                    ? `${matches.length}件の類似見積`
                                    : `${matches.length} similar quotes`
                                : messages.quotesMatch,
                        state: matches.length > 0 ? "ready" : "waiting",
                    },
                    {
                        label: locale === "ja" ? "原価/納期確認" : "Cost and lead time",
                        detail:
                            locale === "ja"
                                ? "材料・加工・外注・納期をオペレーターが確認"
                                : "Operator reviews material, process, vendor, and delivery assumptions.",
                    },
                    {
                        label: locale === "ja" ? "見積ドラフト" : "Quote draft",
                        detail: draft
                            ? locale === "ja"
                                ? "ドラフト作成済み"
                                : "Draft ready"
                            : locale === "ja"
                              ? "過去見積を参照してドラフトを作成"
                              : "Draft from RFQ and similar quote evidence.",
                        state: draft ? "ready" : "waiting",
                    },
                    {
                        label: locale === "ja" ? "承認送付" : "Approve and send",
                        detail:
                            locale === "ja"
                                ? "送信前にHMAC承認ゲートで確認"
                                : "HMAC approval gate checks the outbound quote before send.",
                        state: "waiting",
                    },
                ]}
            />
            <div className="flex max-w-3xl flex-col gap-3">
                <textarea
                    className="min-h-[120px] w-full rounded-lg border border-[var(--border)] bg-[var(--surface)] p-3 text-sm"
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
                            ? locale === "ja"
                                ? "ドラフト作成中…"
                                : "Drafting…"
                            : locale === "ja"
                              ? "見積ドラフトを作成"
                              : "Draft quote"}
                    </button>
                    <button
                        type="button"
                        className="shinrai-btn shinrai-btn-ghost w-fit"
                        onClick={() => setBrief(SAMPLE_RFQ_BRIEF)}
                    >
                        {locale === "ja" ? "RFQサンプルを入力" : "Load RFQ sample"}
                    </button>
                </div>
                <p className="text-xs text-[var(--color-muted)]">
                    {locale === "ja"
                        ? "ドラフトは送信されません。価格・納期を確認し、送付前に承認ゲートを通してください。"
                        : "Drafts are not sent. Confirm price and lead time, then use the approval gate before sending."}
                </p>
            </div>
            {note && <p className="text-sm text-[var(--color-gold)]">{note}</p>}
            {draft && (
                <section className="flex max-w-4xl flex-col gap-3">
                    <div className="flex items-center justify-between gap-3">
                        <h2 className="text-sm font-semibold text-[var(--fg)]">
                            {locale === "ja" ? "見積ドラフト" : "Quote draft"}
                        </h2>
                        <button
                            type="button"
                            className="shinrai-btn shinrai-btn-ghost w-fit"
                            onClick={() => void navigator.clipboard?.writeText(draft)}
                        >
                            {locale === "ja" ? "コピー" : "Copy"}
                        </button>
                    </div>
                    <textarea
                        className="min-h-[360px] w-full rounded-lg border border-[var(--border)] bg-[var(--surface)] p-4 font-mono text-sm"
                        value={draft}
                        onChange={(e) => setDraft(e.target.value)}
                    />
                </section>
            )}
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
