"use client";

/**
 * ShellAssistantDock — page-scoped dock on every cockpit (incl. Factory RFQ/sketch).
 * Ensures PageAgent moat handoffs and the hanko launcher work on all product routes.
 */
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
    const { messages, product } = useApp();
    const page = pageFromPath(pathname);

    if (!isDockPage(pathname) || page === "assistant") {
        return null;
    }

    const suggestions =
        product === "factory"
            ? [
                  { label: messages.pageAgentToggle, prompt: messages.dockSummarizeDocPrompt },
                  { label: messages.brainSearch, prompt: messages.brainFactoryHint },
              ]
            : [{ label: messages.dockSummarizeDoc, prompt: messages.dockSummarizeDocPrompt }];

    return <AssistantDock page={page} context={null} suggestions={suggestions} />;
}
