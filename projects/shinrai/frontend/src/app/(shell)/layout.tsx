"use client";

import { TopBar } from "@/components/shell/AppChrome";
import { AppSidebar } from "@/components/shell/AppSidebar";
import { SidebarProvider } from "@/components/shadcn/sidebar";
import { ToastHost } from "@/components/shell/Toast";
import { PageAgentBar } from "@/components/pageAgent/PageAgentBar";
import { ShellAssistantDock } from "@/components/dock/ShellAssistantDock";
import { useApp } from "@/lib/app-context";
import { useRouter } from "next/navigation";
import { useEffect, useState, type CSSProperties } from "react";

export default function ShellLayout({ children }: { children: React.ReactNode }) {
    const { session } = useApp();
    const router = useRouter();
    // Controlled so the collapsed state survives reloads: the provider writes the
    // `sidebar_state` cookie on every toggle; restore it after mount (SSR-safe).
    const [sidebarOpen, setSidebarOpen] = useState(true);

    useEffect(() => {
        if (/(?:^|;\s*)sidebar_state=false(?:;|$)/.test(document.cookie)) setSidebarOpen(false);
    }, []);

    useEffect(() => {
        if (!session) router.replace("/login");
    }, [session, router]);

    if (!session) return null;

    return (
        <SidebarProvider
            open={sidebarOpen}
            onOpenChange={setSidebarOpen}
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
                <div id="shinrai-main" className="washi min-h-0 min-w-0 flex-1 overflow-hidden">{children}</div>
                <PageAgentBar />
                <ShellAssistantDock />
                <ToastHost />
            </div>
        </SidebarProvider>
    );
}
