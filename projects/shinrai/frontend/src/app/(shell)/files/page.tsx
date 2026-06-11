"use client";

import { AssistantDock } from "@/components/dock/AssistantDock";
import { FilesView } from "@/components/files/FilesView";
import { useApp } from "@/lib/app-context";
import type { FileRow } from "@/lib/coreClient";
import { useState } from "react";

export default function FilesPage() {
    const { messages } = useApp();
    const [selected, setSelected] = useState<FileRow | null>(null);

    return (
        <div className="flex h-full min-h-0 flex-col p-4 md:p-6">
            <h1 className="font-display mb-4 shrink-0 text-2xl font-semibold">{messages.files}</h1>
            <div className="min-h-0 flex-1 overflow-y-auto">
                <FilesView onSelect={setSelected} />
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
