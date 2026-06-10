"use client";

import { useApp } from "@/lib/app-context";
import type { ThemeMode } from "@/lib/app-context";
import type { Locale } from "@/lib/i18n";

export default function SettingsPage() {
    const { messages, locale, setLocale, theme, setTheme } = useApp();

    return (
        <div className="mx-auto max-w-lg p-6">
            <h1 className="font-display mb-6 text-2xl font-semibold">{messages.settings}</h1>
            <div className="shinrai-card space-y-4 p-6">
                <label className="block text-sm">
                    <span className="mb-1 block">{messages.locale}</span>
                    <select
                        className="w-full rounded-lg border border-[var(--line)] bg-transparent px-3 py-2"
                        value={locale}
                        onChange={(e) => setLocale(e.target.value as Locale)}
                    >
                        <option value="en">English</option>
                        <option value="ja">日本語</option>
                    </select>
                </label>
                <label className="block text-sm">
                    <span className="mb-1 block">{messages.theme}</span>
                    <select
                        className="w-full rounded-lg border border-[var(--line)] bg-transparent px-3 py-2"
                        value={theme}
                        onChange={(e) => setTheme(e.target.value as ThemeMode)}
                    >
                        <option value="light">{messages.themeLight}</option>
                        <option value="dark">{messages.themeDark}</option>
                        <option value="system">{messages.themeSystem}</option>
                    </select>
                </label>
            </div>
        </div>
    );
}
