"use client";

/**
 * ProfileMenu — the YouTube-style account dropdown (founder reference
 * 2026-06-12): avatar top-right → identity block + grouped controls
 * (appearance · language · product · settings · sign out).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 */
import { useApp } from "@/lib/app-context";
import { switchProduct } from "@/lib/coreClient";
import { languageName } from "@/lib/localeNames";
import { productPath } from "@/lib/product-routes";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";

export function ProfileMenu() {
    const { session, messages, product, locale, setLocale, theme, setTheme, setSession } = useApp();
    const router = useRouter();
    const [open, setOpen] = useState(false);
    const [switching, setSwitching] = useState(false);
    const [switchError, setSwitchError] = useState<string | null>(null);
    const ref = useRef<HTMLDivElement>(null);

    useEffect(() => {
        if (!open) return;
        const onDown = (e: MouseEvent) => {
            if (ref.current && !ref.current.contains(e.target as Node)) setOpen(false);
        };
        const onKey = (e: KeyboardEvent) => {
            if (e.key === "Escape") setOpen(false);
        };
        document.addEventListener("mousedown", onDown);
        document.addEventListener("keydown", onKey);
        return () => {
            document.removeEventListener("mousedown", onDown);
            document.removeEventListener("keydown", onKey);
        };
    }, [open]);

    if (!session) return null;
    const initial = (session.tenantId.replace(/^tenant-/, "")[0] ?? "S").toUpperCase();

    const Row = ({
        children,
        onClick,
        href,
        disabled,
    }: {
        children: React.ReactNode;
        onClick?: () => void;
        href?: string;
        disabled?: boolean;
    }) => {
        const cls =
            "flex w-full items-center gap-3 px-4 py-2 text-left text-sm hover:bg-[color-mix(in_srgb,var(--line)_45%,transparent)]";
        return href ? (
            <Link href={href} className={cls} onClick={() => setOpen(false)}>
                {children}
            </Link>
        ) : (
            <button type="button" className={cls} onClick={onClick} disabled={disabled}>
                {children}
            </button>
        );
    };

    return (
        <div className="relative" ref={ref}>
            <button
                type="button"
                aria-label={messages.account}
                aria-expanded={open}
                className="flex h-8 w-8 items-center justify-center rounded-full bg-[var(--accent)] text-sm font-semibold text-white shadow-[var(--shadow-1)] transition hover:shadow-[var(--shadow-2)]"
                onClick={() => setOpen((o) => !o)}
            >
                {initial}
            </button>
            {open && (
                <div className="shinrai-popover absolute top-10 right-0 z-50 w-72 overflow-hidden py-1">
                    <div className="flex items-center gap-3 px-4 py-3">
                        <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-full bg-[var(--accent)] text-base font-semibold text-white">
                            {initial}
                        </span>
                        <div className="min-w-0">
                            <p className="truncate text-sm font-medium">{session.tenantId}</p>
                            <p className="truncate text-xs text-[var(--color-muted)]">
                                {product === "corporate" ? messages.corporate : messages.education}
                            </p>
                        </div>
                    </div>
                    <hr className="border-[var(--line)]" />
                    <Row onClick={() => setTheme(theme === "dark" ? "light" : "dark")}>
                        <span aria-hidden>{theme === "dark" ? "☀" : "🌙"}</span>
                        {messages.appearance}:{" "}
                        {theme === "dark" ? messages.themeDark : messages.themeLight}
                    </Row>
                    <div className="profile-language-control px-4 py-2">
                        <div className="mb-2 flex items-center gap-3 text-sm">
                            <span aria-hidden>文A</span>
                            <span>{messages.displayLanguage}</span>
                        </div>
                        <div className="profile-language-options" role="group" aria-label={messages.displayLanguage}>
                            {(["en", "ja"] as const).map((option) => (
                                <button
                                    key={option}
                                    type="button"
                                    className={`profile-language-option ${
                                        locale === option ? "profile-language-option-active" : ""
                                    }`}
                                    aria-pressed={locale === option}
                                    onClick={() => setLocale(option)}
                                >
                                    {languageName(locale, option)}
                                </button>
                            ))}
                        </div>
                    </div>
                    <Row
                        disabled={switching}
                        onClick={() => {
                            void (async () => {
                                if (switching) return;
                                const next = product === "corporate" ? "education" : "corporate";
                                setSwitching(true);
                                setSwitchError(null);
                                try {
                                    const switched = await switchProduct(session.token, next);
                                    setSession({
                                        ...session,
                                        token: switched.token,
                                        tenantId: switched.tenantId,
                                        product: switched.product,
                                    });
                                    router.push(productPath(switched.product, "assistant"));
                                    setOpen(false);
                                } catch {
                                    setSwitchError(messages.switchProductFailed);
                                } finally {
                                    setSwitching(false);
                                }
                            })();
                        }}
                    >
                        <span aria-hidden>⇄</span>
                        {messages.switchProduct}:{" "}
                        {product === "corporate" ? messages.education : messages.corporate}
                    </Row>
                    {switchError && (
                        <p className="px-4 pb-2 text-xs text-[var(--danger)]" role="status" aria-live="polite">
                            {switchError}
                        </p>
                    )}
                    <hr className="border-[var(--line)]" />
                    <Row href={productPath(product, "settings")}>
                        <span aria-hidden>⚙</span>
                        {messages.settings}
                    </Row>
                    <Row
                        onClick={() => {
                            setSession(null);
                            setOpen(false);
                            router.replace("/login");
                        }}
                    >
                        <span aria-hidden>↪</span>
                        {messages.signOut}
                    </Row>
                </div>
            )}
        </div>
    );
}
