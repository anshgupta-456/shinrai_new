"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useApp } from "@/lib/app-context";
import { productPath } from "@/lib/product-routes";
import { HankoSeal } from "@/components/brand/HankoSeal";
import { ApprovalsBell } from "@/components/shell/ApprovalsBell";
import { GlobalSearch } from "@/components/shell/GlobalSearch";
import { ProfileMenu } from "@/components/shell/ProfileMenu";
import { NavIcon } from "@/components/ui/NavIcons";

const CORP_NAV = [
    { segment: "assistant", key: "assistant" as const },
    { segment: "email", key: "email" as const },
    { segment: "calendar", key: "calendar" as const },
    { segment: "meetings", key: "meetings" as const },
    { segment: "files", key: "files" as const },
    { segment: "brain", key: "brain" as const },
    { segment: "approvals", key: "approvals" as const },
    { segment: "settings", key: "settings" as const },
];

const EDU_NAV = [
    { segment: "assistant", key: "assistant" as const },
    { segment: "grading", key: "grading" as const },
    { segment: "exams", key: "exams" as const },
    { segment: "files", key: "files" as const },
    { segment: "brain", key: "brain" as const },
    { segment: "approvals", key: "approvals" as const },
    { segment: "settings", key: "settings" as const },
];

export function Sidebar({ open = false, onClose }: { open?: boolean; onClose?: () => void }) {
    const pathname = usePathname();
    const { messages, product } = useApp();
    const nav = product === "education" ? EDU_NAV : CORP_NAV;

    return (
        <>
            {open && (
                <button
                    type="button"
                    aria-label={messages.close}
                    className="fixed inset-0 z-30 bg-black/40 md:hidden"
                    onClick={onClose}
                />
            )}
            <aside
                className={`fixed inset-y-0 left-0 z-40 flex w-52 shrink-0 flex-col overflow-hidden glass-panel border-r border-[var(--glass-border)] transition-transform duration-200 md:static md:w-52 md:translate-x-0 ${
                    open ? "translate-x-0 shadow-[var(--shadow-3)]" : "-translate-x-full md:shadow-none"
                }`}
            >
            <div className="border-b border-[var(--line)] px-5 py-5">
                <div className="flex items-center gap-2.5">
                    <HankoSeal size={24} />
                    <div>
                        <div className="font-display text-xl font-semibold tracking-tight leading-none">
                            {messages.brand}
                        </div>
                        <p className="mt-1 text-[0.6875rem] uppercase tracking-[0.14em] text-[var(--color-muted)]">
                            {messages.tagline}
                        </p>
                    </div>
                </div>
            </div>
            <nav className="flex flex-1 flex-col gap-0.5 p-3">
                {nav.map((item) => {
                    const href = productPath(product, item.segment);
                    const active = pathname === href || pathname.startsWith(`${href}/`);
                    return (
                        <Link
                            key={item.segment}
                            href={href}
                            onClick={onClose}
                            className={`shinrai-nav-link min-w-0 ${active ? "shinrai-nav-link-active" : "text-[var(--fg)]"}`}
                        >
                            <NavIcon name={item.key} className="h-4 w-4 shrink-0 opacity-80" />
                            <span className="min-w-0 truncate">{messages[item.key]}</span>
                        </Link>
                    );
                })}
            </nav>
            </aside>
        </>
    );
}

export function TopBar({ onMenu }: { onMenu?: () => void }) {
    const { session, messages, product } = useApp();

    return (
        <header className="relative z-50 flex h-[var(--shell-topbar-h)] shrink-0 items-center gap-3 glass-panel border-b border-[var(--glass-border)] px-4 py-2.5 md:px-6">
            <div className="flex min-w-0 shrink-0 items-center gap-2">
                <button
                    type="button"
                    aria-label={messages.menu}
                    className="shinrai-btn shinrai-btn-ghost px-2 md:hidden"
                    onClick={onMenu}
                >
                    ☰
                </button>
                <div className="hidden max-w-44 truncate text-sm text-[var(--color-muted)] lg:block">
                    {session?.tenantId}
                    {" · "}
                    {product === "corporate" ? messages.corporate : messages.education}
                </div>
            </div>
            <GlobalSearch />
            <div className="ml-auto flex shrink-0 items-center gap-2">
                <ApprovalsBell />
                <ProfileMenu />
            </div>
        </header>
    );
}