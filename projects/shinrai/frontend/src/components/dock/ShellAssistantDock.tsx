"use client";

import { AssistantDock } from "@/components/dock/AssistantDock";
import { useApp } from "@/lib/app-context";
import { isDockPage } from "@/lib/dockLauncher";
import {
    buildSketchDockContext,
    getSketchCopilotContext,
    SKETCH_CONTEXT_EVENT,
    type SketchCopilotContext,
} from "@/lib/sketchCopilot";
import { usePathname } from "next/navigation";
import { useEffect, useMemo, useState } from "react";

function pageFromPath(pathname: string): string {
    const segment = pathname.split("/").filter(Boolean)[1];
    return segment && segment !== "settings" ? segment : "assistant";
}

export function ShellAssistantDock() {
    const pathname = usePathname();
    const { messages, product } = useApp();
    const page = pageFromPath(pathname);
    const [sketchCtx, setSketchCtx] = useState<SketchCopilotContext | null>(() => getSketchCopilotContext());

    useEffect(() => {
        const onCtx = (e: Event) => {
            setSketchCtx((e as CustomEvent<SketchCopilotContext | null>).detail ?? null);
        };
        window.addEventListener(SKETCH_CONTEXT_EVENT, onCtx);
        return () => window.removeEventListener(SKETCH_CONTEXT_EVENT, onCtx);
    }, []);

    const sketchContext = useMemo(
        () => (page === "sketch" && sketchCtx?.jobId ? buildSketchDockContext(sketchCtx) : null),
        [page, sketchCtx],
    );

    if (!isDockPage(pathname) || page === "assistant" || page === "home") {
        return null;
    }

    const suggestions =
        product === "factory"
            ? page === "sketch" && sketchCtx?.jobId
                ? [
                      {
                          label: messages.factorySpecTitle,
                          prompt:
                              "Explain the extracted spec vs the source sketch. What might still be missing from the drawing?",
                      },
                      {
                          label: messages.brainSearch,
                          prompt: messages.brainFactoryHint,
                      },
                  ]
                : [
                      { label: messages.pageAgentToggle, prompt: messages.dockSummarizeDocPrompt },
                      { label: messages.brainSearch, prompt: messages.brainFactoryHint },
                  ]
            : [{ label: messages.dockSummarizeDoc, prompt: messages.dockSummarizeDocPrompt }];

    return (
        <AssistantDock page={page} context={sketchContext} suggestions={suggestions} />
    );
}
