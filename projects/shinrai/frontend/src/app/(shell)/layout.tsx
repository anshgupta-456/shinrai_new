"use client";

import { ShellPageBackdrop } from "@/components/shell/ShellPageBackdrop";
import { TopBar } from "@/components/shell/AppChrome";
import { AppSidebar } from "@/components/shell/AppSidebar";
import { SidebarProvider } from "@/components/shadcn/sidebar";
import { ToastHost } from "@/components/shell/Toast";
import { PageAgentBar } from "@/components/pageAgent/PageAgentBar";
import { ShellAssistantDock } from "@/components/dock/ShellAssistantDock";
import { useApp } from "@/lib/app-context";
import { useRouter } from "next/navigation";
import { useEffect, type CSSProperties } from "react";

/**
 * The sidebar provider WRITES `sidebar_state` on every toggle but nothing read it
 * back, so a collapsed rail silently re-expanded on the next navigation. Reading
 * it here makes the preference stick.
 *
 * Safe to read during render: this layout returns null until `session` hydrates
 * from localStorage in an effect, so the subtree never renders on the server and
 * there is no markup for the cookie value to disagree with.
 */
function readSidebarCookie(): boolean {
    if (typeof document === "undefined") return true;
    const m = document.cookie.match(/(?:^|;\s*)sidebar_state=(true|false)/);
    return m ? m[1] === "true" : true;
}

export default function ShellLayout({ children }: { children: React.ReactNode }) {
    const { session } = useApp();
    const router = useRouter();

    useEffect(() => {
        if (!session) router.replace("/login");
    }, [session, router]);

    /**
     * The SKU also goes on <html>, not only on the content pane.
     *
     * The sidebar and topbar are siblings of `#shinrai-main`, so a scope set there
     * themed the page and left the navigation in the other palette — the single most
     * prominent chrome on screen, disagreeing with everything beside it. Theming is a
     * property of the whole window, so it belongs on the root element.
     */
    useEffect(() => {
        const el = document.documentElement;
        if (session?.product) el.dataset.product = session.product;
        return () => {
            delete el.dataset.product;
        };
    }, [session?.product]);

    if (!session) return null;

    return (
        <SidebarProvider
            defaultOpen={readSidebarCookie()}
            className="h-screen overflow-hidden"
            style={{ "--sidebar-width": "16rem" } as CSSProperties}
        >
            <a
                href="#shinrai-main"
                className="sr-only focus:not-sr-only focus:absolute focus:top-2 focus:left-2 focus:z-[60] focus:rounded focus:bg-[var(--surface)] focus:px-3 focus:py-2"
            >
                Skip to content
            </a>
            {/* Radix/shadcn sidebar owns the full left edge (branding in its header) */}
            <AppSidebar />
            <div className="flex min-w-0 flex-1 flex-col bg-[var(--bg)]">
                <TopBar />
                {/* data-product scopes per-SKU theming. Education re-points the design tokens
   to the palette DESIGN-LANGUAGE §4 specifies; Corporate and Factory are
   untouched, which matters because the Factory cockpit design is locked. */}
                <div
                    id="shinrai-main"
                    data-product={session.product}
                    className="relative min-h-0 min-w-0 flex-1 overflow-hidden washi text-slate-800"
                >
                    <ShellPageBackdrop />
                    <div className="relative z-[1] h-full min-h-0">{children}</div>
                </div>
                <PageAgentBar />
                <ShellAssistantDock />
                <ToastHost />
            </div>
        </SidebarProvider>
    );
}
