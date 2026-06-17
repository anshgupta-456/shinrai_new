"use client";

import type { ReactNode } from "react";

/**
 * Shared Gmail / Google Calendar workspace chrome: secondary sidebar + full-bleed main.
 * Page title lives in the primary nav rail — never duplicate it here.
 */
export function WorkspaceShell({
    sidebar,
    children,
    className = "",
}: {
    sidebar: ReactNode;
    children: ReactNode;
    className?: string;
}) {
    return (
        <div className={`workspace-shell ${className}`.trim()}>
            <aside className="workspace-sidebar">{sidebar}</aside>
            <main className="workspace-main">{children}</main>
        </div>
    );
}

export function WorkspaceTopbar({
    left,
    right,
    className = "",
}: {
    left?: ReactNode;
    right?: ReactNode;
    className?: string;
}) {
    return (
        <div className={`workspace-topbar ${className}`.trim()}>
            <div className="workspace-topbar-left">{left}</div>
            <div className="workspace-topbar-right">{right}</div>
        </div>
    );
}

export function WorkspacePrimaryBtn({
    children,
    onClick,
    className = "",
}: {
    children: ReactNode;
    onClick?: () => void;
    className?: string;
}) {
    return (
        <button type="button" className={`workspace-primary-btn ${className}`.trim()} onClick={onClick}>
            {children}
        </button>
    );
}
