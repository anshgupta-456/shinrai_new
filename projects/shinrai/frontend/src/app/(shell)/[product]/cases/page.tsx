"use client";

import { PageHeader } from "@/components/ui/PageHeader";
import { FactoryRfqCaseList } from "@/components/factory/FactoryRfqCockpit";
import { FactoryWorkflowBanner } from "@/components/factory/FactoryWorkflow";
import { useApp } from "@/lib/app-context";
import { factoryPageText } from "@/lib/factoryWorkflow";

export default function FactoryCasesPage() {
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
            <PageHeader title={messages.rfqCockpit} subtitle={messages.rfqCockpitSubtitle} />
            <div className="factory-command-scroll">
                <FactoryWorkflowBanner
                    active="drawings"
                    locale={locale}
                    title={factoryPageText(locale, "drawings", "bannerTitle")}
                    subtitle={factoryPageText(locale, "drawings", "bannerSubtitle")}
                />
                <FactoryRfqCaseList locale={locale} product={product} token={session.token} />
            </div>
        </div>
    );
}
