"use client";

/** Glass modal — Escape closes, backdrop click closes, body scroll stays
 *  frozen by the shell (no body scroll by doctrine). */
import { useEffect, type ReactNode } from "react";
import { useApp } from "@/lib/app-context";

interface ModalProps {
    open: boolean;
    title: string;
    subtitle?: string;
    onClose: () => void;
    children: ReactNode;
}

export function Modal({ open, title, subtitle, onClose, children }: ModalProps) {
    const { messages } = useApp();

    useEffect(() => {
        if (!open) return;
        const onKey = (e: KeyboardEvent) => {
            if (e.key === "Escape") onClose();
        };
        document.addEventListener("keydown", onKey);
        return () => document.removeEventListener("keydown", onKey);
    }, [open, onClose]);

    if (!open) return null;

    return (
        <div
            className="fixed inset-0 z-50 flex items-center justify-center p-4"
            role="dialog"
            aria-modal="true"
            aria-label={title}
        >
            <button
                type="button"
                aria-label={messages.close}
                className="absolute inset-0 bg-black/45 backdrop-blur-[2px]"
                onClick={onClose}
            />
            <div className="shinrai-card page-enter relative flex max-h-[88vh] w-full max-w-lg flex-col overflow-hidden shadow-[var(--shadow-3)]">
                <header className="shinrai-pane-header flex items-start justify-between gap-3 px-5 py-4">
                    <div>
                        <h2 className="font-display text-lg font-semibold tracking-tight">{title}</h2>
                        {subtitle && (
                            <p className="mt-0.5 text-xs text-[var(--color-muted)]">{subtitle}</p>
                        )}
                    </div>
                    <button
                        type="button"
                        aria-label={messages.close}
                        className="shinrai-btn shinrai-btn-ghost px-2 py-1 text-xs"
                        onClick={onClose}
                    >
                        ×
                    </button>
                </header>
                <div className="min-h-0 flex-1 overflow-y-auto p-5">{children}</div>
            </div>
        </div>
    );
}
