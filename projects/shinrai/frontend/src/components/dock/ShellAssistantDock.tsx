"use client";

import { AssistantDock } from "@/components/dock/AssistantDock";
import { useApp } from "@/lib/app-context";
import { isDockPage } from "@/lib/dockLauncher";
import { usePathname } from "next/navigation";

function pageFromPath(pathname: string): string {
    const segment = pathname.split("/").filter(Boolean)[1];
    return segment && segment !== "settings" ? segment : "assistant";
}

export function ShellAssistantDock() {
    const pathname = usePathname();
    const { messages } = useApp();
    const page = pageFromPath(pathname);

    if (!isDockPage(pathname) || page === "assistant" || page === "home") {
        return null;
    }

    return (
        <AssistantDock
            page={page}
            suggestions={[{ label: messages.dockSummarizeDoc, prompt: messages.dockSummarizeDocPrompt }]}
        />
    );
}
