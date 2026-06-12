"use client";

import { Sidebar, TopBar } from "@/components/shell/AppChrome";
import { ToastHost } from "@/components/shell/Toast";
import { useApp } from "@/lib/app-context";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";

export default function ShellLayout({ children }: { children: React.ReactNode }) {
    const { session } = useApp();
    const router = useRouter();
    const [navOpen, setNavOpen] = useState(false);

    useEffect(() => {
        if (!session) router.replace("/login");
    }, [session, router]);

    if (!session) return null;

    return (
        <div className="flex h-screen overflow-hidden">
            <a
                href="#shinrai-main"
                className="sr-only focus:not-sr-only focus:absolute focus:top-2 focus:left-2 focus:z-50 focus:rounded focus:bg-[var(--surface)] focus:px-3 focus:py-2"
            >
                Skip to content
            </a>
            <Sidebar open={navOpen} onClose={() => setNavOpen(false)} />
            <div className="flex min-w-0 flex-1 flex-col">
                <TopBar onMenu={() => setNavOpen(true)} />
                <div id="shinrai-main" className="washi min-h-0 min-w-0 flex-1 overflow-hidden">{children}</div>
                <ToastHost />
            </div>
        </div>
    );
}
