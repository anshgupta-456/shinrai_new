import type { ReactNode } from "react";

interface PageHeaderProps {
    title: string;
    subtitle?: string;
    kicker?: string;
    actions?: ReactNode;
    className?: string;
    /** `compact` = thinner rail when a page hero/banner carries the main story (Factory workflow). */
    variant?: "default" | "compact";
}

export function PageHeader({
    title,
    subtitle,
    kicker,
    actions,
    className = "",
    variant = "default",
}: PageHeaderProps) {
    return (
        <header
            className={`page-header page-header-${variant} shrink-0 ${className}`.trim()}
        >
            <div className="page-header-inner">
                <div className="page-header-copy min-w-0">
                    {kicker && <p className="page-header-kicker">{kicker}</p>}
                    <h1 className="page-header-title">{title}</h1>
                    {subtitle && <p className="page-header-subtitle">{subtitle}</p>}
                </div>
                {actions && <div className="page-header-actions">{actions}</div>}
            </div>
        </header>
    );
}
