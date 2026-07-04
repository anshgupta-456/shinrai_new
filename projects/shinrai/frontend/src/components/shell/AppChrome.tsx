"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useApp } from "@/lib/app-context";
import { PRODUCT_LOGO } from "@/lib/i18n";
import { productPath } from "@/lib/product-routes";
import { ApprovalsBell } from "@/components/shell/ApprovalsBell";
import { DockLauncher } from "@/components/shell/DockLauncher";
import { GlobalSearch } from "@/components/shell/GlobalSearch";
import { ProfileMenu } from "@/components/shell/ProfileMenu";
import { NavIcon } from "@/components/ui/NavIcons";
import { FactorySidebarFlow } from "@/components/factory/FactoryWorkflow";

const CORP_NAV = [
    { segment: "assistant", key: "assistant" as const },
    { segment: "email", key: "email" as const },
    { segment: "calendar", key: "calendar" as const },
    { segment: "meetings", key: "meetings" as const },
    { segment: "files", key: "files" as const },
    { segment: "brain", key: "brain" as const },
    { segment: "approvals", key: "approvals" as const },
];

const EDU_NAV = [
    { segment: "assistant", key: "assistant" as const },
    { segment: "grading", key: "grading" as const },
    { segment: "exams", key: "exams" as const },
    { segment: "files", key: "files" as const },
    { segment: "brain", key: "brain" as const },
    { segment: "approvals", key: "approvals" as const },
];

const FACTORY_NAV = [
    { segment: "assistant", key: "assistant" as const },
    { segment: "email", key: "email" as const },
    { segment: "cases", key: "rfqCockpit" as const },
    { segment: "sketch", key: "sketch" as const },
    { segment: "quotes", key: "quotes" as const },
    { segment: "files", key: "files" as const },
    { segment: "brain", key: "brain" as const },
    { segment: "approvals", key: "approvals" as const },
];

type NavItem = (typeof CORP_NAV | typeof EDU_NAV | typeof FACTORY_NAV)[number];

function SidebarNav({
    nav,
    product,
    pathname,
    messages,
    onNavigate,
}: {
    nav: readonly NavItem[];
    product: ReturnType<typeof useApp>["product"];
    pathname: string;
    messages: ReturnType<typeof useApp>["messages"];
    onNavigate?: () => void;
}) {
    return (
        <>
            {nav.map((item) => {
                const href = productPath(product, item.segment);
                const active = pathname === href || pathname.startsWith(`${href}/`);
                const label = messages[item.key];
                return (
                    <Link
                        key={item.segment}
                        href={href}
                        title={label}
                        onClick={onNavigate}
                        className={`shinrai-nav-link min-w-0 ${active ? "shinrai-nav-link-active" : "text-[var(--fg)]"}`}
                    >
                        <NavIcon name={item.key} className="h-[1.125rem] w-[1.125rem] shrink-0 opacity-85" />
                        <span className="shinrai-nav-label min-w-0 truncate">{label}</span>
                    </Link>
                );
            })}
        </>
    );
}

export function Sidebar({
    open = false,
    onClose,
    mini = false,
    onToggleMini,
}: {
    open?: boolean;
    onClose?: () => void;
    mini?: boolean;
    onToggleMini?: () => void;
}) {
    const pathname = usePathname();
    const { messages, product, locale } = useApp();
    const nav = product === "education" ? EDU_NAV : product === "factory" ? FACTORY_NAV : CORP_NAV;

    return (
        <>
            {open && (
                <button
                    type="button"
                    aria-label={messages.close}
                    className="fixed inset-x-0 bottom-0 top-[var(--shell-topbar-h)] z-30 bg-black/40 md:hidden"
                    onClick={onClose}
                />
            )}

            {/* Mobile drawer — full labels, no mini mode */}
            <aside
                aria-hidden={!open}
                className={`fixed top-[var(--shell-topbar-h)] bottom-0 left-0 z-40 flex w-[var(--shell-sidebar-w)] shrink-0 flex-col overflow-hidden glass-panel border-r border-[var(--glass-border)] transition-transform duration-200 md:hidden ${
                    open ? "translate-x-0 shadow-[var(--shadow-3)]" : "-translate-x-full"
                }`}
            >
                <nav className="flex flex-1 flex-col gap-1 overflow-y-auto px-2.5 py-4">
                    <SidebarNav nav={nav} product={product} pathname={pathname} messages={messages} onNavigate={onClose} />
                    {product === "factory" && <FactorySidebarFlow locale={locale} pathname={pathname} />}
                </nav>
            </aside>

            {/* Desktop rail — mini width in layout; hover expands as overlay */}
            <aside
                className="relative hidden shrink-0 md:block"
                style={{ width: mini ? "var(--shell-sidebar-w-mini)" : "var(--shell-sidebar-w)" }}
            >
                <div
                    data-mini={mini ? "true" : "false"}
                    className="shinrai-sidebar-rail absolute inset-y-0 left-0 z-40 flex flex-col overflow-hidden glass-panel border-r border-[var(--glass-border)]"
                    style={{ width: mini ? "var(--shell-sidebar-w-mini)" : "var(--shell-sidebar-w)" }}
                >
                    <nav className="flex flex-1 flex-col gap-1 overflow-y-auto overflow-x-hidden px-2 py-3.5">
                        <SidebarNav nav={nav} product={product} pathname={pathname} messages={messages} />
                        {product === "factory" && <FactorySidebarFlow locale={locale} pathname={pathname} />}
                    </nav>
                    {onToggleMini && (
                        <button
                            type="button"
                            aria-label={mini ? messages.sidebarExpand : messages.sidebarCollapse}
                            aria-pressed={mini}
                            className="flex shrink-0 items-center justify-center border-t border-[var(--line)] py-2.5 text-[var(--color-muted)] transition hover:bg-[color-mix(in_srgb,var(--line)_35%,transparent)] hover:text-[var(--fg)]"
                            onClick={onToggleMini}
                        >
                            <svg
                                className={`h-4 w-4 transition-transform ${mini ? "" : "rotate-180"}`}
                                viewBox="0 0 24 24"
                                fill="none"
                                stroke="currentColor"
                                strokeWidth="1.75"
                                aria-hidden
                            >
                                <path d="M15 6l-6 6 6 6" strokeLinecap="round" strokeLinejoin="round" />
                            </svg>
                        </button>
                    )}
                </div>
            </aside>
        </>
    );
}

export function TopBar({
    onMenu,
}: {
    onMenu?: () => void;
}) {
    const { messages, product } = useApp();
    const homeHref = productPath(product, "assistant");

    return (
        <header className="relative z-50 flex h-[var(--shell-topbar-h)] shrink-0 items-stretch glass-panel border-b border-[var(--glass-border)]">
            <Link
                href={homeHref}
                title={PRODUCT_LOGO}
                className="shinrai-header-brand hidden shrink-0 items-center px-4 md:flex"
            >
                <span className="font-display text-lg font-semibold tracking-tight whitespace-nowrap">
                    {PRODUCT_LOGO}
                </span>
            </Link>

            <div className="flex min-w-0 min-h-0 flex-1 items-center gap-2 px-3 sm:gap-3 sm:px-4 md:px-5">
                <button
                    type="button"
                    aria-label={messages.menu}
                    className="shinrai-btn shinrai-btn-ghost shrink-0 px-2 md:hidden"
                    onClick={onMenu}
                >
                    ☰
                </button>
                <Link href={homeHref} className="flex shrink-0 md:hidden">
                    <span className="font-display text-base font-semibold tracking-tight whitespace-nowrap">
                        {PRODUCT_LOGO}
                    </span>
                </Link>
                <GlobalSearch />
                <div className="ml-auto flex shrink-0 items-center gap-2">
                    <DockLauncher />
                    <ApprovalsBell />
                    <ProfileMenu />
                </div>
            </div>
        </header>
    );
}
