import type { ReactNode } from "react";

interface EmptyStateProps {
    icon?: ReactNode;
    title: string;
    description?: string;
    action?: ReactNode;
    className?: string;
}

export function EmptyState({ icon, title, description, action, className = "" }: EmptyStateProps) {
    return (
        <div
            className={`flex flex-col items-center justify-center gap-3 px-6 py-12 text-center ${className}`.trim()}
        >
            {icon && (
                <div className="flex h-14 w-14 items-center justify-center rounded-2xl bg-[color-mix(in_srgb,var(--accent)_10%,transparent)] text-[var(--accent)]">
                    {icon}
                </div>
            )}
            <p className="font-display text-base font-semibold text-[var(--fg)]">{title}</p>
            {description && (
                <p className="max-w-sm text-sm leading-relaxed text-[var(--color-muted)]">{description}</p>
            )}
            {action && <div className="mt-2">{action}</div>}
        </div>
    );
}
