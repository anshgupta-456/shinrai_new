"use client";

import { useApp } from "@/lib/app-context";
import { WorkspacePrimaryBtn } from "@/components/shell/WorkspaceShell";
import type { InboxThreadSummary } from "@/lib/coreClient";

export type EmailFolderId = "inbox" | "sent" | "drafts" | "trash";

export interface EmailFolder {
    id: EmailFolderId;
    label: string;
    icon: "inbox" | "sent" | "drafts" | "trash";
    count?: number;
    disabled?: boolean;
}

function FolderIcon({ kind }: { kind: EmailFolder["icon"] }) {
    if (kind === "sent") {
        return (
            <svg className="h-4 w-4" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
                <line x1="22" y1="2" x2="11" y2="13" />
                <polygon points="22 2 15 22 11 13 2 9 22 2" />
            </svg>
        );
    }
    if (kind === "drafts") {
        return (
            <svg className="h-4 w-4" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
                <path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z" />
                <polyline points="14 2 14 8 20 8" />
            </svg>
        );
    }
    if (kind === "trash") {
        return (
            <svg className="h-4 w-4" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
                <polyline points="3 6 5 6 21 6" />
                <path d="M19 6l-1 14a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2L5 6" />
            </svg>
        );
    }
    return (
        <svg className="h-4 w-4" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
            <rect x="3" y="4" width="18" height="16" rx="2" />
            <path d="m3 8 9 6 9-6" />
        </svg>
    );
}

export interface FolderSidebarProps {
    threads: InboxThreadSummary[];
    activeFolder: EmailFolderId;
    onCompose: () => void;
    onFolderSelect?: (folder: EmailFolderId) => void;
}

/** Folder rail — inbox live; other folders shown disabled until BE folder API lands. */
export function FolderSidebar({
    threads,
    activeFolder,
    onCompose,
    onFolderSelect,
}: FolderSidebarProps) {
    const { messages, locale } = useApp();
    const unread = threads.filter((t) => t.unread).length;

    const folders: EmailFolder[] = [
        { id: "inbox", label: messages.inboxFolder, icon: "inbox", count: unread || undefined },
        {
            id: "sent",
            label: locale === "ja" ? "送信済み" : "Sent",
            icon: "sent",
            disabled: true,
        },
        {
            id: "drafts",
            label: locale === "ja" ? "下書き" : "Drafts",
            icon: "drafts",
            disabled: true,
        },
        {
            id: "trash",
            label: locale === "ja" ? "ゴミ箱" : "Trash",
            icon: "trash",
            disabled: true,
        },
    ];

    return (
        <>
            <WorkspacePrimaryBtn onClick={onCompose}>
                <svg className="h-5 w-5" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
                    <path d="M12 20h9M16.5 3.5a2.121 2.121 0 0 1 3 3L7 19l-4 1 1-4L16.5 3.5z" />
                </svg>
                <span>{messages.compose}</span>
            </WorkspacePrimaryBtn>
            <nav className="workspace-folder-list" aria-label={messages.inboxFolder}>
                {folders.map((folder) => {
                    const active = folder.id === activeFolder;
                    return (
                        <button
                            key={folder.id}
                            type="button"
                            disabled={folder.disabled}
                            className={`workspace-folder-item ${active ? "workspace-folder-item-active" : ""} ${folder.disabled ? "opacity-50" : ""}`}
                            onClick={() => !folder.disabled && onFolderSelect?.(folder.id)}
                            title={folder.disabled ? (locale === "ja" ? "近日対応" : "Coming soon") : undefined}
                        >
                            <div className="flex items-center gap-3">
                                <FolderIcon kind={folder.icon} />
                                <span>{folder.label}</span>
                            </div>
                            {folder.count != null && folder.count > 0 && (
                                <span className="text-xs font-semibold">{folder.count}</span>
                            )}
                        </button>
                    );
                })}
            </nav>
        </>
    );
}
