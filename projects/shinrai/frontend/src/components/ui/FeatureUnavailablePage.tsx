"use client";

import { EmptyState } from "@/components/ui/EmptyState";
import { PageHeader } from "@/components/ui/PageHeader";
import { useApp } from "@/lib/app-context";

export function FeatureUnavailablePage() {
    const { messages } = useApp();
    return (
        <div className="flex h-full min-h-0 flex-col">
            <PageHeader
                title={messages.featureUnavailable}
                subtitle={messages.featureUnavailableDesc}
            />
            <EmptyState
                className="flex-1"
                title={messages.featureUnavailable}
                description={messages.featureUnavailableDesc}
            />
        </div>
    );
}
