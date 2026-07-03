"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { PageHeader } from "@/components/ui/PageHeader";
import { WorkflowRail } from "@/components/ui/WorkflowRail";
import { useApp } from "@/lib/app-context";
import { listDrawingThreads, type DrawingThreadRow } from "@/lib/coreClient";
import { productPath } from "@/lib/product-routes";

export default function DrawingsPage() {
    const { session, messages, product, locale } = useApp();
    const [threads, setThreads] = useState<DrawingThreadRow[]>([]);
    const [loading, setLoading] = useState(true);

    useEffect(() => {
        if (product !== "factory" || !session) {
            setLoading(false);
            return;
        }
        let cancelled = false;
        void listDrawingThreads({ token: session.token, product })
            .then((res) => {
                if (!cancelled) setThreads(res.threads);
            })
            .catch(() => {
                if (!cancelled) setThreads([]);
            })
            .finally(() => {
                if (!cancelled) setLoading(false);
            });
        return () => {
            cancelled = true;
        };
    }, [product, session]);

    if (product !== "factory") {
        return (
            <div className="p-6 text-[var(--fg)]">
                <p>{messages.featureUnavailableDesc}</p>
            </div>
        );
    }

    return (
        <div className="flex h-full min-h-0 flex-col gap-6 p-6">
            <PageHeader title={messages.drawings} subtitle={messages.drawingsSubtitle} />
            <WorkflowRail
                title={locale === "ja" ? "図面RFQワークフロー" : "Drawing RFQ workflow"}
                steps={[
                    {
                        label: locale === "ja" ? "メール検知" : "RFQ email",
                        detail:
                            threads.length > 0
                                ? locale === "ja"
                                    ? `${threads.length}件の図面メール`
                                    : `${threads.length} drawing threads`
                                : messages.drawingsFlowHint,
                        state: threads.length > 0 ? "ready" : "waiting",
                    },
                    {
                        label: locale === "ja" ? "案件フォルダ" : "Case folder",
                        detail:
                            locale === "ja"
                                ? "顧客・日付・添付を案件単位で整理"
                                : "Group customer, date, and attachments into one case.",
                        state: threads.length > 0 ? "ready" : "waiting",
                    },
                    {
                        label: locale === "ja" ? "AI図面認識" : "AI drawing read",
                        detail:
                            locale === "ja"
                                ? "Sketchで寸法・材質・不明点を抽出"
                                : "Use Sketch to extract dimensions, material, and review gaps.",
                    },
                    {
                        label: locale === "ja" ? "オペレーター確認" : "Operator review",
                        detail:
                            locale === "ja"
                                ? "低信頼項目を補正して生成へ進む"
                                : "Correct low-confidence fields before generating geometry.",
                    },
                    {
                        label: locale === "ja" ? "見積へ連携" : "Quote handoff",
                        detail:
                            locale === "ja"
                                ? "確定仕様をQuotesで過去見積と照合"
                                : "Send confirmed specs to Quotes for history matching.",
                    },
                ]}
            />
            <p className="max-w-2xl text-sm text-[var(--color-muted)]">{messages.drawingsFlowHint}</p>
            <div className="flex flex-wrap gap-2">
                <Link className="shinrai-btn shinrai-btn-primary w-fit" href={productPath("factory", "sketch")}>
                    {messages.drawingsOpenSketch}
                </Link>
                <Link className="shinrai-btn shinrai-btn-ghost w-fit" href={productPath("factory", "quotes")}>
                    {messages.quotes}
                </Link>
            </div>
            {loading ? (
                <p className="text-sm text-[var(--color-muted)]">{messages.drawingsLoading}</p>
            ) : threads.length > 0 ? (
                <ul className="flex max-w-3xl flex-col gap-3">
                    {threads.map((t) => (
                        <li
                            key={t.thread_id}
                            className="rounded-lg border border-[var(--border)] bg-[var(--surface)] p-4"
                        >
                            <Link
                                className="font-medium text-[var(--fg)] hover:underline"
                                href={productPath("factory", "sketch")}
                            >
                                {t.subject}
                            </Link>
                            <p className="mt-1 text-sm text-[var(--color-muted)]">{t.snippet}</p>
                        </li>
                    ))}
                </ul>
            ) : (
                <p className="text-sm text-[var(--color-muted)]">{messages.drawingsEmpty}</p>
            )}
        </div>
    );
}
