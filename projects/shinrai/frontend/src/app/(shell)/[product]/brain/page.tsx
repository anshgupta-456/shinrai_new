"use client";

import { AssistantDock } from "@/components/dock/AssistantDock";
import { AgentBriefing } from "@/components/agent/AgentBriefing";
import { PageCommandCenter } from "@/components/agent/PageCommandCenter";
import { BrainSearch } from "@/components/brain/BrainSearch";
import { MemoryPanel } from "@/components/brain/MemoryPanel";
import { PageHeader } from "@/components/ui/PageHeader";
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
    const { messages, product } = useApp();
    const params = useSearchParams();
    const q = params.get("q") ?? undefined;
    const [selected, setSelected] = useState<BrainSearchResult | null>(null);
    const education = product === "education";
    const factory = product === "factory";
    const gapPrompt = education
        ? messages.agentBrainEducationGapPrompt
        : factory
          ? messages.agentBrainFactoryGapPrompt
          : messages.agentBrainGapPrompt;

    return (
        <div className="flex h-full min-h-0 flex-col">
            <PageHeader
                title={messages.brain}
                subtitle={
                    education
                        ? messages.brainEducationHint
                        : factory
                          ? messages.brainFactoryHint
                          : messages.brainCorporateHint
                }
            />
            <div className="shrink-0 px-4 pt-3 md:px-5">
                <AgentBriefing
                    page="brain"
                    status={
                        education
                            ? messages.agentBrainEducationStatus
                            : factory
                              ? messages.agentBrainFactoryStatus
                              : messages.agentBrainCorporateStatus
                    }
                    actions={[
                        { label: messages.agentBrainGap, prompt: gapPrompt },
                        { label: messages.dockExplainChunk, prompt: messages.dockExplainChunkPrompt },
                        { label: messages.dockFindContradictions, prompt: messages.dockFindContradictionsPrompt },
                    ]}
                />
                <PageCommandCenter
                    title={messages.brainCommandCenter}
                    items={[
                        {
                            label: education
                                ? messages.brainCommandCorpusEducation
                                : factory
                                  ? messages.brainCommandCorpusFactory
                                  : messages.brainCommandCorpusCorporate,
                            value: education
                                ? messages.brainCommandCorpusEducationValue
                                : factory
                                  ? messages.brainCommandCorpusFactoryValue
                                : messages.brainCommandCorpusCorporateValue,
                            detail: education
                                ? messages.brainCommandCorpusEducationDetail
                                : factory
                                  ? messages.brainCommandCorpusFactoryDetail
                                : messages.brainCommandCorpusCorporateDetail,
                            state: "ready",
                        },
                        {
                            label: messages.brainCommandSearch,
                            value: q
                                ? messages.brainCommandSearchValue.replace("{query}", q)
                                : messages.brainCommandSearchEmpty,
                            detail: q
                                ? messages.brainCommandSearchDetail
                                : messages.brainCommandSearchEmptyDetail,
                            state: q ? "ready" : "waiting",
                        },
                        {
                            label: messages.brainCommandEvidence,
                            value: selected
                                ? messages.brainCommandEvidenceSelected
                                : messages.brainCommandEvidenceValue,
                            detail: selected
                                ? messages.brainCommandEvidenceSelectedDetail.replace(
                                      "{title}",
                                      selected.title,
                                  )
                                : messages.brainCommandEvidenceDetail,
                            state: selected ? "ready" : "waiting",
                        },
                    ]}
                />
            </div>
            <div
                className="brain-page-scroll min-h-0 flex-1 space-y-5 overflow-y-auto p-4 md:px-5"
                aria-label={messages.brain}
            >
                <BrainSearch onSelect={setSelected} initialQuery={q} key={q ?? "_"} />
                <MemoryPanel />
            </div>
            <AssistantDock
                page="brain"
                context={
                    selected
                        ? `Selected knowledge chunk from "${selected.title}" (p.${selected.page_start}): ${selected.content.slice(0, 1500)}`
                        : q
                          ? `User is searching the knowledge base for: "${q}"`
                          : null
                }
                suggestions={[
                    { label: messages.agentBrainGap, prompt: gapPrompt },
                    { label: messages.dockExplainChunk, prompt: messages.dockExplainChunkPrompt },
                    { label: messages.dockFindContradictions, prompt: messages.dockFindContradictionsPrompt },
                ]}
            />
        </div>
    );
}
