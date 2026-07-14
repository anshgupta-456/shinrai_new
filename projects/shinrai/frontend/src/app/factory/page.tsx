"use client";

import { useEffect, useState } from "react";
import { useApp } from "@/lib/app-context";
import { isJwtExpired } from "@/lib/sessionAuth";

export default function FactoryLaunchPage() {
    const { session } = useApp();
    const [error, setError] = useState<string | null>(null);

    useEffect(() => {
        if (!session || isJwtExpired(session.token)) {
            window.location.replace("/login?next=/factory");
            return;
        }

        let cancelled = false;
        void fetch("/api/factory/session", {
            method: "POST",
            headers: { Authorization: `Bearer ${session.token}` },
            cache: "no-store",
        })
            .then((response) => {
                if (!response.ok) throw new Error("Factory access was not granted");
                if (!cancelled) window.location.replace("/factory/");
            })
            .catch(() => {
                if (!cancelled) setError("Factory access requires the current SHINRAI operator session.");
            });
        return () => {
            cancelled = true;
        };
    }, [session]);

    return (
        <main className="washi flex min-h-screen items-center justify-center p-6">
            <div className="shinrai-card w-full max-w-md p-8 text-center">
                <h1 className="font-display text-2xl font-semibold">SHINRAI Factory</h1>
                <p className="mt-3 text-sm text-[var(--color-muted)]">
                    Opening the protected engineering workspace.
                </p>
                {error ? (
                    <p className="mt-4 text-sm text-[var(--color-danger)]">{error}</p>
                ) : (
                    <span className="shinrai-spinner mt-5 inline-block" aria-label="Opening Factory" />
                )}
            </div>
        </main>
    );
}
