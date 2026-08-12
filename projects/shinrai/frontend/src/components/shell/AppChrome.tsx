"use client";

/**
 * TopBar — the content-column header of the shell (Homepage Presets model): it
 * sits to the right of the Radix `AppSidebar` (which owns branding + nav), holds
 * the search + actions, floats on the page (no bordered bar), and aligns to the
 * same max-w-7xl column as the page. The sidebar itself lives in AppSidebar.tsx.
 */
import Link from "next/link";
import { useEffect, useState } from "react";
import { PanelLeftClose, PanelLeftOpen, Sun } from "lucide-react";
import { useApp } from "@/lib/app-context";
import { PRODUCT_LOGO } from "@/lib/i18n";
import { productPath } from "@/lib/product-routes";
import { ApprovalsBell } from "@/components/shell/ApprovalsBell";
import { DockLauncher } from "@/components/shell/DockLauncher";
import { FontSizeControl } from "@/components/shell/FontSizeControl";
import { GlobalSearch } from "@/components/shell/GlobalSearch";
import { useSidebar } from "@/components/shadcn/sidebar";

export function TopBar() {
    const { messages, product } = useApp();
    const { toggleSidebar, open, openMobile, isMobile } = useSidebar();
    const homeHref = productPath(product, "home");
    const sidebarOpen = isMobile ? openMobile : open;

    // Mac shows ⌘, everything else Ctrl. Resolved after mount so the server and
    // the first client render agree (navigator is unavailable during SSR).
    const [shortcutHint, setShortcutHint] = useState("Ctrl+B");
    useEffect(() => {
        if (/Mac|iPhone|iPad/.test(navigator.platform || navigator.userAgent)) {
            setShortcutHint("⌘B");
        }
    }, []);

    return (
        <header className="relative z-40 flex h-[var(--shell-topbar-h)] shrink-0 items-center bg-transparent">
            <div className="mx-auto flex w-full max-w-[1600px] items-center gap-4 px-6 lg:px-10">
                {/* The ONE sidebar toggle, at every breakpoint: on mobile it opens
                    the drawer, on desktop it collapses the rail to icons. It was
                    previously `md:hidden`, which left desktop with no way to
                    collapse at all — the keyboard shortcut existed but was
                    undiscoverable. The icon reflects the current state, and the
                    title advertises ⌘B so the shortcut becomes learnable. */}
                <button
                    type="button"
                    aria-label={messages.menu}
                    aria-expanded={sidebarOpen}
                    title={`${messages.menu} (${shortcutHint})`}
                    className="shinrai-btn shinrai-btn-ghost shrink-0 px-2"
                    onClick={toggleSidebar}
                >
                    {sidebarOpen ? (
                        <PanelLeftClose className="h-4 w-4" />
                    ) : (
                        <PanelLeftOpen className="h-4 w-4" />
                    )}
                </button>
                <Link href={homeHref} className="flex shrink-0 md:hidden">
                    <span className="font-display text-base font-semibold tracking-tight whitespace-nowrap">
                        {PRODUCT_LOGO}
                    </span>
                </Link>

                <div className="flex min-w-0 flex-1 justify-start">
                    <GlobalSearch />
                </div>
                <div className="flex shrink-0 items-center gap-2">
                    <FontSizeControl />
                    {/* Weather pill (= Homepage Presets header) */}
                    <div className="hidden items-center gap-2 rounded-full border border-[var(--line)] bg-[var(--surface)] px-3 py-1.5 text-xs text-[var(--color-muted)] shadow-sm md:flex">
                        <Sun className="h-3.5 w-3.5 text-amber-500" />
                        <span className="font-medium text-[var(--fg)]">18°</span>
                        <span className="opacity-50">·</span>
                        <span>Tokyo, clear</span>
                    </div>
                    <DockLauncher />
                    <ApprovalsBell />
                </div>
            </div>
        </header>
    );
}
