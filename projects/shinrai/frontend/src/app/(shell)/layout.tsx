"use client";

import { Sidebar, TopBar } from "@/components/shell/AppChrome";
import { ToastHost } from "@/components/shell/Toast";
import { PageAgentBar } from "@/components/pageAgent/PageAgentBar";
import { ShellAssistantDock } from "@/components/dock/ShellAssistantDock";
import { useApp } from "@/lib/app-context";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";

const SIDEBAR_MINI_KEY = "shinrai.sidebar.mini";

function readSidebarMini(): boolean {
    if (typeof window === "undefined") return false;
    try {
        return localStorage.getItem(SIDEBAR_MINI_KEY) === "1";
    } catch {
        return false;
    }
}

export default function ShellLayout({ children }: { children: React.ReactNode }) {
    const { session } = useApp();
    const router = useRouter();
    const [navOpen, setNavOpen] = useState(false);
    const [sidebarMini, setSidebarMini] = useState(false);

    useEffect(() => {
        if (!session) router.replace("/login");
    }, [session, router]);

    useEffect(() => {
        setSidebarMini(readSidebarMini());
    }, []);

    const toggleSidebarMini = () => {
        setSidebarMini((prev) => {
            const next = !prev;
            try {
                localStorage.setItem(SIDEBAR_MINI_KEY, next ? "1" : "0");
            } catch {
                /* ignore */
            }
            return next;
        });
    };

    if (!session) return null;

    return (
        <div className="flex h-screen flex-col overflow-hidden">
            <a
                href="#shinrai-main"
                className="sr-only focus:not-sr-only focus:absolute focus:top-2 focus:left-2 focus:z-50 focus:rounded focus:bg-[var(--surface)] focus:px-3 focus:py-2"
            >
                Skip to content
            </a>
            <TopBar onMenu={() => setNavOpen(true)} />
            <div className="flex min-h-0 flex-1 overflow-hidden">
                <Sidebar
                    open={navOpen}
                    onClose={() => setNavOpen(false)}
                    mini={sidebarMini}
                    onToggleMini={toggleSidebarMini}
                />
                <div className="flex min-w-0 flex-1 flex-col">
                    <div id="shinrai-main" className="washi min-h-0 min-w-0 flex-1 overflow-hidden">{children}</div>
                    <PageAgentBar />
                    <ShellAssistantDock />
                    <ToastHost />
                </div>
            </div>
        </div>
    );
}
