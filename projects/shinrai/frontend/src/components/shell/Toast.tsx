"use client";

/**
 * Toast — minimal app-wide toast via window CustomEvent (no provider churn).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 * Fire with toast("text"); the shell layout mounts <ToastHost/> once.
 */
import { useEffect, useState } from "react";

const EVENT = "shinrai:toast";

export function toast(message: string) {
    window.dispatchEvent(new CustomEvent(EVENT, { detail: message }));
}

export function ToastHost() {
    const [items, setItems] = useState<{ id: number; text: string }[]>([]);

    useEffect(() => {
        const onToast = (e: Event) => {
            const text = String((e as CustomEvent).detail ?? "");
            if (!text) return;
            const id = Date.now() + Math.random();
            setItems((prev) => [...prev, { id, text }]);
            setTimeout(() => setItems((prev) => prev.filter((t) => t.id !== id)), 4200);
        };
        window.addEventListener(EVENT, onToast);
        return () => window.removeEventListener(EVENT, onToast);
    }, []);

    if (items.length === 0) return null;
    return (
        <div className="pointer-events-none fixed bottom-4 left-1/2 z-50 flex -translate-x-1/2 flex-col gap-2">
            {items.map((t) => (
                <div
                    key={t.id}
                    role="status"
                    className="shinrai-card page-enter pointer-events-auto px-4 py-2 text-sm shadow-[var(--shadow-2)]"
                >
                    {t.text}
                </div>
            ))}
        </div>
    );
}
