"use client";

/**
 * DockLauncher — the sole in-app hanko: opens the page-scoped AssistantDock.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 */
import { HankoSeal } from "@/components/brand/HankoSeal";
import { useApp } from "@/lib/app-context";
import { DOCK_OPEN_CHANGED_EVENT, DOCK_TOGGLE_EVENT, isDockPage, toggleAssistantDock } from "@/lib/dockLauncher";
import { usePathname } from "next/navigation";
import { useEffect, useState } from "react";

export function DockLauncher() {
    const { messages } = useApp();
    const pathname = usePathname();
    const [open, setOpen] = useState(false);

    useEffect(() => {
        const onOpenChanged = (e: Event) => {
            const detail = (e as CustomEvent<{ open?: boolean }>).detail;
            if (typeof detail?.open === "boolean") setOpen(detail.open);
        };
        window.addEventListener(DOCK_OPEN_CHANGED_EVENT, onOpenChanged);
        return () => window.removeEventListener(DOCK_OPEN_CHANGED_EVENT, onOpenChanged);
    }, []);

    if (!isDockPage(pathname)) return null;

    return (
        <button
            type="button"
            aria-label={messages.dockOpen}
            aria-pressed={open}
            title={messages.dockOpen}
            className={`relative flex h-8 w-8 items-center justify-center rounded-full transition hover:bg-[color-mix(in_srgb,var(--accent)_12%,transparent)] ${
                open
                    ? "bg-[color-mix(in_srgb,var(--accent)_10%,transparent)] ring-1 ring-[color-mix(in_srgb,var(--accent)_28%,transparent)]"
                    : ""
            }`}
            onClick={toggleAssistantDock}
        >
            <HankoSeal size={20} />
        </button>
    );
}
