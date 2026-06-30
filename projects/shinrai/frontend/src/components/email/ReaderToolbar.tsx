"use client";

import { useApp } from "@/lib/app-context";
import { WorkspaceTopbar } from "@/components/shell/WorkspaceShell";
import { IconBtn } from "@/components/ui";

export interface ReaderToolbarProps {
    currentIndex: number;
    total: number;
    unread: boolean;
    busy: boolean;
    onBack: () => void;
    onRefresh: () => void;
    onPrev: () => void;
    onNext: () => void;
    onArchive: () => void;
    onTrash: () => void;
    onToggleRead: () => void;
}

/** Gmail-style edge-to-edge reader toolbar — essential actions only. */
export function ReaderToolbar({
    currentIndex,
    total,
    unread,
    busy,
    onBack,
    onRefresh,
    onPrev,
    onNext,
    onArchive,
    onTrash,
    onToggleRead,
}: ReaderToolbarProps) {
    const { messages } = useApp();
    const pos = currentIndex >= 0 ? currentIndex + 1 : 0;

    const iconBtn = (
        icon: React.ReactNode,
        label: string,
        onClick: () => void,
        disabled = false,
    ) => (
        <IconBtn
            label={label}
            icon={icon}
            onClick={onClick}
            isDisabled={disabled}
            tooltip={label}
            className="email-gmail-action-btn"
        />
    );

    return (
        <WorkspaceTopbar
            className="email-gmail-reader-toolbar"
            left={
                <>
                    {iconBtn(
                        <svg className="h-4 w-4" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
                            <line x1="19" y1="12" x2="5" y2="12" />
                            <polyline points="12 19 5 12 12 5" />
                        </svg>,
                        messages.backToInbox,
                        onBack,
                    )}
                    {iconBtn(
                        <svg className="h-4 w-4" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
                            <polyline points="21 8 12 13 3 8" />
                            <rect x="3" y="4" width="18" height="4" rx="1" />
                        </svg>,
                        messages.emailArchive,
                        onArchive,
                        busy,
                    )}
                    {iconBtn(
                        <svg className="h-4 w-4" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
                            <polyline points="3 6 5 6 21 6" />
                            <path d="M19 6l-1 14a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2L5 6" />
                            <path d="M10 11v6M14 11v6" />
                            <path d="M9 6V4a1 1 0 0 1 1-1h4a1 1 0 0 1 1 1v2" />
                        </svg>,
                        messages.emailDelete,
                        onTrash,
                        busy,
                    )}
                    {iconBtn(
                        unread ? (
                            <svg className="h-4 w-4" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
                                <path d="M22 12h-6l-2 3-2-3H2" />
                            </svg>
                        ) : (
                            <svg className="h-4 w-4" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
                                <path d="M4 4h16v12H4z" />
                                <path d="m22 6-10 7L2 6" />
                            </svg>
                        ),
                        unread ? messages.emailMarkRead : messages.emailMarkUnread,
                        onToggleRead,
                        busy,
                    )}
                    {iconBtn(
                        <svg className="h-4 w-4" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
                            <path d="M21.5 2v6h-6M21.34 15.57a10 10 0 1 1-.57-8.38l5.67-5.67" />
                        </svg>,
                        messages.refresh,
                        onRefresh,
                    )}
                </>
            }
            right={
                <div className="email-gmail-pagination">
                    <span className="email-gmail-pagination-label">
                        {pos} of {total}
                    </span>
                    <IconBtn
                        label={messages.previous}
                        icon={
                            <svg className="h-4 w-4" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
                                <polyline points="15 18 9 12 15 6" />
                            </svg>
                        }
                        isDisabled={currentIndex <= 0}
                        onClick={onPrev}
                        className="email-gmail-action-btn"
                    />
                    <IconBtn
                        label={messages.next}
                        icon={
                            <svg className="h-4 w-4" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
                                <polyline points="9 18 15 12 9 6" />
                            </svg>
                        }
                        isDisabled={currentIndex < 0 || currentIndex >= total - 1}
                        onClick={onNext}
                        className="email-gmail-action-btn"
                    />
                </div>
            }
        />
    );
}
