import type { ReactNode } from "react";

interface PageHeaderProps {
    title: string;
    subtitle?: string;
    actions?: ReactNode;
    className?: string;
}

export function PageHeader({ title, subtitle, actions, className = "" }: PageHeaderProps) {
    return (
        <header
            className={`flex shrink-0 flex-wrap items-start justify-between gap-3 border-b border-[var(--glass-border)] px-4 py-3 md:px-5 ${className}`.trim()}
        >
            <div className="min-w-0">
                <h1 className="font-display text-2xl font-semibold leading-tight tracking-[-0.01em] text-[var(--fg)]">{title}</h1>
                {subtitle && (
                    <p className="mt-1 text-sm leading-snug text-[var(--color-muted)]">{subtitle}</p>
                )}
            </div>
            {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
        </header>
    );
}
