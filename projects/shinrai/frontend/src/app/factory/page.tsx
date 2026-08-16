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

        // `/factory/` is not this page — in production Caddy intercepts it, checks for the
        // HttpOnly bridge cookie, and reverse-proxies to the standalone Open Design app.
        // This launcher only exists to establish that cookie and hand over.
        //
        // When nothing is listening on the other side, the hand-off comes straight back
        // here: Next resolves `/factory/` to this same route, the effect runs again, mints
        // the cookie again and redirects again — an unbounded loop that also POSTs the
        // session endpoint on every pass. That is the normal state of a local checkout,
        // where the Factory app is a separate deployment, and it is also what a misrouted
        // proxy looks like in production.
        //
        // Coming back here shortly after handing over means the far side did not take it,
        // so say so instead of spinning.
        //
        // A timestamp rather than a one-shot flag, and deliberately never cleared here.
        // React StrictMode invokes this effect twice in development: a flag that the guard
        // deleted on the second pass was gone again before the navigation completed, so the
        // next page load saw a clean slate and looped anyway — which is exactly what the
        // first version of this guard did. The window also lets a later, deliberate visit
        // retry without needing a fresh tab.
        const HANDOFF_KEY = "shinrai.factory.handoff";
        const HANDOFF_WINDOW_MS = 20_000;
        const lastHandoff = Number(sessionStorage.getItem(HANDOFF_KEY) ?? 0);
        if (lastHandoff && Date.now() - lastHandoff < HANDOFF_WINDOW_MS) {
            setError(
                "The Factory workspace did not answer. It runs as a separate deployment — " +
                    "check that it is running and that /factory/ is routed to it.",
            );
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
                if (!cancelled) {
                    sessionStorage.setItem(HANDOFF_KEY, String(Date.now()));
                    window.location.replace("/factory/");
                }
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
