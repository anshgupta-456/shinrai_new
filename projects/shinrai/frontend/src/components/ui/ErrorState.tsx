import type { ReactNode } from "react";

interface ErrorStateProps {
    title: string;
    description?: string;
    action?: ReactNode;
    className?: string;
}

export function ErrorState({ title, description, action, className = "" }: ErrorStateProps) {
    return (
        <div
            role="alert"
            className={`flex flex-col items-center justify-center gap-3 px-6 py-12 text-center ${className}`.trim()}
        >
            <p className="font-display text-base font-semibold text-[var(--color-danger)]">{title}</p>
            {description && (
                <p className="max-w-sm text-sm leading-relaxed text-[var(--color-muted)]">{description}</p>
            )}
            {action && <div className="mt-2">{action}</div>}
        </div>
    );
}
