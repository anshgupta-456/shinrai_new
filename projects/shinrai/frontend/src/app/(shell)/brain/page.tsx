"use client";

import { AssistantDock } from "@/components/dock/AssistantDock";
import { BrainSearch } from "@/components/brain/BrainSearch";
import { useApp } from "@/lib/app-context";
import type { BrainSearchResult } from "@/lib/coreClient";
import { useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";

export default function BrainPage() {
    return (
        <Suspense>
            <BrainPageInner />
        </Suspense>
    );
}

function BrainPageInner() {
    const { messages } = useApp();
    const params = useSearchParams();
    const q = params.get("q") ?? undefined;
    const [selected, setSelected] = useState<BrainSearchResult | null>(null);

    return (
        <div className="flex h-full min-h-0 flex-col p-4 md:p-6">
            <div className="shrink-0">
                <h1 className="font-display mb-1 text-2xl font-semibold">{messages.brain}</h1>
                <p className="mb-4 text-sm text-[var(--color-muted)]">{messages.brainHint}</p>
            </div>
            <div className="min-h-0 flex-1 overflow-y-auto">
                <BrainSearch onSelect={setSelected} initialQuery={q} key={q ?? "_"} />
            </div>
            <AssistantDock
                page="brain"
                context={
                    selected
                        ? `Selected knowledge chunk from "${selected.title}" (p.${selected.page_start}): ${selected.content.slice(0, 1500)}`
                        : null
                }
                suggestions={[
                    { label: messages.dockExplainChunk, prompt: messages.dockExplainChunkPrompt },
                    { label: messages.dockFindContradictions, prompt: messages.dockFindContradictionsPrompt },
                ]}
            />
        </div>
    );
}
