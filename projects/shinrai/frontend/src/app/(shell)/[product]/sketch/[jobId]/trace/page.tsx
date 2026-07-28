"use client";

/**
 * Engineering Trace debug page (ADR-0007).
 *
 * A developer/operator surface for answering "where did the first incorrect
 * engineering assumption enter?" — gated behind NEXT_PUBLIC_SHINRAI_FACTORY_TRACE,
 * same strangler pattern as the HITL review layer.
 */
import Link from "next/link";
import { useParams } from "next/navigation";
import { useMemo } from "react";

import { FactoryTracePanel } from "@/components/factory/FactoryTracePanel";
import { useApp } from "@/lib/app-context";
import { productPath } from "@/lib/product-routes";

function traceEnabled(): boolean {
    return process.env.NEXT_PUBLIC_SHINRAI_FACTORY_TRACE === "1";
}

export default function FactoryTracePage() {
    const { session, product, locale } = useApp();
    const params = useParams<{ jobId: string; product: string }>();
    const jobId = String(params?.jobId || "");
    const opts = useMemo(
        () => (session ? { token: session.token, product } : null),
        [session, product],
    );
    const ja = locale === "ja";

    if (!traceEnabled()) {
        return (
            <div className="shinrai-card trace-empty-card">
                <p className="trace-empty">
                    {ja
                        ? "エンジニアリング・トレースは無効です。"
                        : "The Engineering Trace surface is disabled."}
                </p>
                <p className="trace-empty-hint">NEXT_PUBLIC_SHINRAI_FACTORY_TRACE=1</p>
            </div>
        );
    }

    return (
        <div className="trace-page">
            <Link className="trace-back" href={productPath(product, "sketch")}>
                ← {ja ? "スケッチに戻る" : "Back to Sketch"}
            </Link>
            <FactoryTracePanel opts={opts} jobId={jobId} locale={ja ? "ja" : "en"} />
        </div>
    );
}
