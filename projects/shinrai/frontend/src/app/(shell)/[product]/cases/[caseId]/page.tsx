"use client";

import { use } from "react";
import { PageHeader } from "@/components/ui/PageHeader";
import { FactoryRfqCockpit } from "@/components/factory/FactoryRfqCockpit";
import { useApp } from "@/lib/app-context";

export default function FactoryCaseDetailPage({
    params,
}: {
    params: Promise<{ caseId: string; product: string }>;
}) {
    const { caseId } = use(params);
    const { session, messages, product, locale } = useApp();

    if (product !== "factory") {
        return (
            <div className="p-6 text-[var(--fg)]">
                <p>{messages.featureUnavailableDesc}</p>
            </div>
        );
    }

    if (!session) {
        return null;
    }

    return (
        <div className="factory-command-page flex h-full min-h-0 flex-col">
            <PageHeader title={messages.rfqCockpit} subtitle={decodeURIComponent(caseId)} variant="compact" />
            <div className="factory-command-scroll min-h-0 flex-1">
                <FactoryRfqCockpit caseId={decodeURIComponent(caseId)} locale={locale} product={product} token={session.token} />
            </div>
        </div>
    );
}
