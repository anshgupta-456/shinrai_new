"use client";

import { useApp } from "@/lib/app-context";
import { WorkspaceTopbar } from "@/components/shell/WorkspaceShell";
import { IconBtn } from "@/components/ui";

export function ListTopbar({ onRefresh }: { onRefresh: () => void }) {
    const { messages } = useApp();
    return (
        <WorkspaceTopbar
            left={
                <IconBtn
                    label={messages.refresh}
                    icon={
                        <svg className="h-4 w-4" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
                            <path d="M21.5 2v6h-6M21.34 15.57a10 10 0 1 1-.57-8.38l5.67-5.67" />
                        </svg>
                    }
                    onClick={onRefresh}
                    tooltip={messages.refresh}
                />
            }
        />
    );
}
