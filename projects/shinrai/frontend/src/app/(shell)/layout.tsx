"use client";

import { Sidebar, TopBar } from "@/components/shell/AppChrome";
import { useApp } from "@/lib/app-context";
import { useRouter } from "next/navigation";
import { useEffect } from "react";

export default function ShellLayout({ children }: { children: React.ReactNode }) {
    const { session } = useApp();
    const router = useRouter();

    useEffect(() => {
        if (!session) router.replace("/login");
    }, [session, router]);

    if (!session) return null;

    return (
        <div className="flex min-h-screen">
            <Sidebar />
            <div className="flex min-w-0 flex-1 flex-col">
                <TopBar />
                <div className="washi flex-1 overflow-hidden">{children}</div>
            </div>
        </div>
    );
}
