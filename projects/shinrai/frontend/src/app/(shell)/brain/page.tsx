"use client";

import { AssistantDock } from "@/components/dock/AssistantDock";
import { BrainSearch } from "@/components/brain/BrainSearch";
import { useApp } from "@/lib/app-context";
import type { BrainSearchResult } from "@/lib/coreClient";
import { useState } from "react";

export default function BrainPage() {
    const { messages } = useApp();
    const [selected, setSelected] = useState<BrainSearchResult | null>(null);

    return (
        <div className="h-full overflow-y-auto p-4 md:p-6">
            <h1 className="font-display mb-1 text-2xl font-semibold">{messages.brain}</h1>
            <p className="mb-4 text-sm text-[var(--color-muted)]">{messages.brainHint}</p>
            <BrainSearch onSelect={setSelected} />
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
