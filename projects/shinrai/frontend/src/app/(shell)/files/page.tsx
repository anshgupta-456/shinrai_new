"use client";

import { AssistantDock } from "@/components/dock/AssistantDock";
import { FilesView } from "@/components/files/FilesView";
import { FileViewer } from "@/components/files/FileViewer";
import { useApp } from "@/lib/app-context";
import type { FileRow } from "@/lib/coreClient";
import { useState } from "react";

export default function FilesPage() {
    const { messages } = useApp();
    const [selected, setSelected] = useState<FileRow | null>(null);

    return (
        <div className="flex h-full min-h-0 flex-col p-4 md:p-6">
            <h1 className="font-display mb-4 shrink-0 text-2xl font-semibold">{messages.files}</h1>
            <div className="flex min-h-0 flex-1 gap-4">
                <div
                    className={`min-h-0 overflow-y-auto ${selected ? "hidden lg:block lg:w-1/2" : "flex-1"}`}
                >
                    <FilesView onSelect={setSelected} />
                </div>
                {selected && (
                    <div className="min-h-0 flex-1">
                        <FileViewer row={selected} onClose={() => setSelected(null)} />
                    </div>
                )}
            </div>
            <AssistantDock
                page="files"
                context={
                    selected
                        ? `Selected file: ${selected.name} (kind: ${selected.kind}, ${selected.size_bytes} bytes, uploaded ${selected.created_at})`
                        : null
                }
                suggestions={[
                    { label: messages.dockSummarizeDoc, prompt: messages.dockSummarizeDocPrompt },
                    { label: messages.dockAskFile, prompt: messages.dockAskFilePrompt },
                ]}
            />
        </div>
    );
}
