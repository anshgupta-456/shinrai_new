"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { PageHeader } from "@/components/ui/PageHeader";
import { useApp } from "@/lib/app-context";
import { listDrawingThreads, type DrawingThreadRow } from "@/lib/coreClient";
import { productPath } from "@/lib/product-routes";

export default function DrawingsPage() {
    const { session, messages, product } = useApp();
    const [threads, setThreads] = useState<DrawingThreadRow[]>([]);
    const [loading, setLoading] = useState(true);

    useEffect(() => {
        if (product !== "corporate" || !session) {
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

    if (product !== "corporate") {
        return (
            <div className="p-6 text-[var(--fg)]">
                <p>{messages.featureUnavailableDesc}</p>
            </div>
        );
    }

    return (
        <div className="flex h-full min-h-0 flex-col gap-6 p-6">
            <PageHeader title={messages.drawings} subtitle={messages.drawingsSubtitle} />
            <p className="max-w-2xl text-sm text-[var(--color-muted)]">{messages.drawingsFlowHint}</p>
            <Link className="shinrai-btn shinrai-btn-primary w-fit" href={productPath("factory", "sketch")}>
                {messages.drawingsOpenFactory}
            </Link>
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
                                href={productPath("corporate", `email?thread=${encodeURIComponent(t.thread_id)}`)}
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
