"use client";

import { useSearchParams } from "next/navigation";
import { Suspense, useCallback, useEffect, useState } from "react";
import { AgentBriefing } from "@/components/agent/AgentBriefing";
import { PageCommandCenter } from "@/components/agent/PageCommandCenter";
import { AssistantDock } from "@/components/dock/AssistantDock";
import { FactoryWorkflowBanner } from "@/components/factory/FactoryWorkflow";
import { factoryPageText } from "@/lib/factoryWorkflow";
import { FilesView } from "@/components/files/FilesView";
import { FileViewer } from "@/components/files/FileViewer";
import { PageHeader } from "@/components/ui/PageHeader";
import { useApp } from "@/lib/app-context";
import { FILES_INTERNAL_KINDS } from "@/components/files/FilesView";
import { listFiles, type FileRow } from "@/lib/coreClient";

export default function FilesPage() {
    return (
        <Suspense>
            <FilesPageInner />
        </Suspense>
    );
}

function FilesPageInner() {
    const { messages, session, product, locale } = useApp();
    const params = useSearchParams();
    const fileParam = params.get("file");
    const caseParam = params.get("case");
    const [selected, setSelected] = useState<FileRow | null>(null);
    const [fileCount, setFileCount] = useState(0);
    const [loading, setLoading] = useState(true);
    const education = product === "education";
    const factory = product === "factory";

    const refreshCount = useCallback(async () => {
        if (!session) return;
        setLoading(true);
        try {
            const rows = await listFiles({ token: session.token, product });
            setFileCount(rows.filter((r) => !FILES_INTERNAL_KINDS.has(r.kind)).length);
        } catch {
            setFileCount(0);
        } finally {
            setLoading(false);
        }
    }, [session, product]);

    useEffect(() => {
        void refreshCount();
    }, [refreshCount]);

    const statusLine = (education
        ? messages.agentFilesEducationStatus
        : factory
          ? messages.agentFilesFactoryStatus
          : messages.agentFilesCorporateStatus
    ).replace("{n}", String(fileCount));
    const briefAction = education
        ? { label: messages.agentFilesEducationBrief, prompt: messages.agentFilesEducationBriefPrompt }
        : { label: messages.agentFilesCorporateBrief, prompt: messages.agentFilesCorporateBriefPrompt };
    const inspectAction = education
        ? { label: messages.dockAskEducationFile, prompt: messages.dockAskEducationFilePrompt }
        : { label: messages.dockAskFile, prompt: messages.dockAskFilePrompt };
    const dockSuggestions = factory
        ? selected
            ? [inspectAction]
            : []
        : [
              briefAction,
              { label: messages.dockSummarizeDoc, prompt: messages.dockSummarizeDocPrompt },
              inspectAction,
          ];

    return (
        <div className="flex h-full min-h-0 flex-col">
            <PageHeader
                title={messages.files}
                variant={factory ? "compact" : "default"}
                subtitle={
                    factory
                        ? undefined
                        : education
                        ? messages.filesEducationSubtitle
                          : messages.filesCorporateSubtitle
                }
            />
            {factory && (
                <div className="factory-files-workflow">
                    <FactoryWorkflowBanner
                        active="files"
                        locale={locale}
                        title={factoryPageText(locale, "files", "bannerTitle")}
                        metrics={[
                            {
                                label: factoryPageText(locale, "files", "metricIndexed"),
                                value: loading ? "..." : String(fileCount),
                                tone: fileCount > 0 ? "ready" : "waiting",
                            },
                            {
                                label: factoryPageText(locale, "files", "metricOcr"),
                                value: "Unlimited",
                                tone: "ready",
                            },
                            {
                                label: factoryPageText(locale, "files", "metricBoundary"),
                                value: "FACTORY",
                                tone: "ready",
                            },
                        ]}
                    />
                </div>
            )}
            {!factory && (
                <div className="page-cockpit-rail shrink-0">
                    <AgentBriefing
                        page="files"
                        status={statusLine}
                        loading={loading}
                        actions={[
                            briefAction,
                            { label: messages.dockSummarizeDoc, prompt: messages.dockSummarizeDocPrompt },
                            inspectAction,
                        ]}
                    />
                    <PageCommandCenter
                        title={messages.filesCommandCenter}
                        items={[
                            {
                                label: education
                                    ? messages.filesCommandLibraryEducation
                                    : messages.filesCommandLibraryCorporate,
                                value: (education
                                    ? messages.filesCommandLibraryEducationValue
                                    : messages.filesCommandLibraryCorporateValue
                                ).replace("{n}", String(fileCount)),
                                detail: education
                                    ? messages.filesCommandLibraryEducationDetail
                                    : messages.filesCommandLibraryCorporateDetail,
                                state: fileCount > 0 ? "ready" : "attention",
                            },
                            {
                                label: messages.filesCommandEvidence,
                                value: selected
                                    ? messages.filesCommandEvidenceSelected
                                    : messages.filesCommandEvidenceValue,
                                detail: selected
                                    ? messages.filesCommandEvidenceSelectedDetail.replace(
                                          "{name}",
                                          selected.name,
                                      )
                                    : messages.filesCommandEvidenceDetail,
                                state: selected ? "ready" : "waiting",
                            },
                            {
                                label: messages.filesCommandAgent,
                                value: education
                                    ? messages.filesCommandAgentEducationValue
                                    : messages.filesCommandAgentCorporateValue,
                                detail: education
                                    ? messages.filesCommandAgentEducationDetail
                                    : messages.filesCommandAgentCorporateDetail,
                                state: fileCount > 0 ? "ready" : "waiting",
                            },
                        ]}
                    />
                </div>
            )}
            <div className="files-page-layout flex min-h-0 flex-1 gap-4 p-4 md:px-5">
                <div
                    className={`files-page-list min-h-0 overflow-y-auto ${
                        selected ? "hidden lg:block lg:w-1/2" : "flex-1"
                    }`}
                >
                    <FilesView
                        onSelect={setSelected}
                        initialFileId={fileParam}
                        viewerOpen={selected !== null}
                        caseId={caseParam}
                    />
                </div>
                {selected && (
                    <div className="files-page-viewer min-h-0 flex-1">
                        <FileViewer row={selected} onClose={() => setSelected(null)} />
                    </div>
                )}
            </div>
            <AssistantDock
                page="files"
                context={
                    selected
                        ? `Selected file: ${selected.name} (kind: ${selected.kind}, ${selected.size_bytes} bytes, uploaded ${selected.created_at})`
                        : fileCount > 0
                          ? `${fileCount} ${factory ? "factory files" : education ? "education files" : "company files"} indexed.`
                          : null
                }
                suggestions={dockSuggestions}
            />
        </div>
    );
}
