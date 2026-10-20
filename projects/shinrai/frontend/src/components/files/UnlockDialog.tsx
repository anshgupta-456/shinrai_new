"use client";

import { KeyRound, Loader2, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";

/**
 * UnlockDialog — type the password of a locked PDF (bank, depository and tax statements are locked with the holder's PAN or date
 * of birth). The password lives in this component's state only: it is sent once, to unlock, and cleared when the dialog closes or
 * the request ends. It is never put in a URL, local storage or the console.
 */
export function UnlockDialog({
    fileName,
    otherLockedCount,
    busy,
    error,
    ja,
    onSubmit,
    onClose,
}: {
    fileName: string;
    /** How many OTHER locked PDFs the same password could be tried on. */
    otherLockedCount: number;
    busy: boolean;
    /** Why the last attempt failed, already translated; null when there is nothing to say. */
    error: string | null;
    ja: boolean;
    onSubmit: (password: string, alsoOthers: boolean) => void;
    onClose: () => void;
}) {
    const t = (en: string, jp: string) => (ja ? jp : en);
    const [password, setPassword] = useState("");
    const [reveal, setReveal] = useState(false);
    const [alsoOthers, setAlsoOthers] = useState(true);
    const input = useRef<HTMLInputElement>(null);

    useEffect(() => {
        input.current?.focus();
    }, []);
    useEffect(() => {
        const onKey = (e: KeyboardEvent) => {
            if (e.key === "Escape" && !busy) onClose();
        };
        window.addEventListener("keydown", onKey);
        return () => window.removeEventListener("keydown", onKey);
    }, [busy, onClose]);
    // A wrong password is selected for retyping; nothing about it is kept longer than the field needs.
    useEffect(() => {
        if (error) input.current?.select();
    }, [error]);

    const submit = () => {
        if (!password || busy) return;
        onSubmit(password, alsoOthers && otherLockedCount > 0);
    };

    return (
        <div
            className="fixed inset-0 z-50 grid place-items-center bg-slate-900/40 p-4"
            role="presentation"
            onMouseDown={(e) => {
                if (e.target === e.currentTarget && !busy) onClose();
            }}
        >
            <div
                role="dialog"
                aria-modal="true"
                aria-labelledby="unlock-title"
                className="w-full max-w-md rounded-2xl border border-slate-200 bg-white p-5 shadow-xl"
            >
                <div className="flex items-start justify-between gap-3">
                    <div className="flex min-w-0 items-start gap-3">
                        <span className="grid h-9 w-9 shrink-0 place-items-center rounded-xl bg-amber-50 text-amber-700">
                            <KeyRound className="h-4 w-4" aria-hidden />
                        </span>
                        <div className="min-w-0">
                            <h2 id="unlock-title" className="text-base font-semibold text-slate-900">
                                {t("Unlock this PDF", "このPDFのロックを解除")}
                            </h2>
                            <p className="mt-0.5 truncate text-sm text-slate-500" title={fileName}>
                                {fileName}
                            </p>
                        </div>
                    </div>
                    <button
                        type="button"
                        onClick={onClose}
                        disabled={busy}
                        aria-label={t("Close", "閉じる")}
                        className="rounded-full p-1 text-slate-400 transition hover:bg-slate-100 hover:text-slate-700 disabled:opacity-40"
                    >
                        <X className="h-4 w-4" />
                    </button>
                </div>

                <form
                    className="mt-4 space-y-3"
                    onSubmit={(e) => {
                        e.preventDefault();
                        submit();
                    }}
                >
                    <p className="text-sm text-slate-600">
                        {t(
                            "Statements are usually locked with your PAN or date of birth. The password is used once to read the file and is not saved.",
                            "明細書は通常、PAN や生年月日でロックされています。パスワードはファイルの読み取りに一度だけ使われ、保存されません。",
                        )}
                    </p>
                    <label className="block">
                        <span className="mb-1 block text-xs font-medium text-slate-600">{t("Password", "パスワード")}</span>
                        <span className="flex items-center gap-2">
                            <input
                                ref={input}
                                type={reveal ? "text" : "password"}
                                value={password}
                                onChange={(e) => setPassword(e.target.value)}
                                maxLength={256}
                                autoComplete="off"
                                spellCheck={false}
                                autoCapitalize="off"
                                data-1p-ignore
                                data-lpignore="true"
                                disabled={busy}
                                aria-invalid={error ? true : undefined}
                                aria-describedby={error ? "unlock-error" : undefined}
                                className="min-w-0 flex-1 rounded-lg border border-slate-300 px-3 py-2 text-sm text-slate-900 outline-none transition focus:border-indigo-400 focus:ring-2 focus:ring-indigo-100 disabled:bg-slate-50"
                            />
                            <button
                                type="button"
                                onClick={() => setReveal((v) => !v)}
                                className="shrink-0 rounded-lg border border-slate-200 px-2.5 py-2 text-xs font-medium text-slate-600 hover:bg-slate-50"
                            >
                                {reveal ? t("Hide", "隠す") : t("Show", "表示")}
                            </button>
                        </span>
                    </label>

                    {otherLockedCount > 0 && (
                        <label className="flex cursor-pointer items-start gap-2 text-sm text-slate-700">
                            <input
                                type="checkbox"
                                checked={alsoOthers}
                                onChange={(e) => setAlsoOthers(e.target.checked)}
                                disabled={busy}
                                className="mt-0.5 h-4 w-4 rounded border-slate-300 text-indigo-600"
                            />
                            <span>
                                {t(
                                    `Also try this password on the other ${otherLockedCount} locked PDF${otherLockedCount === 1 ? "" : "s"}`,
                                    `他のロックされたPDF ${otherLockedCount} 件にも同じパスワードを試す`,
                                )}
                                <span className="block text-xs text-slate-500">
                                    {t("Files it does not open are left as they are.", "開かなかったファイルはそのまま残ります。")}
                                </span>
                            </span>
                        </label>
                    )}

                    {error && (
                        <p id="unlock-error" role="alert" className="rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-sm text-rose-800">
                            {error}
                        </p>
                    )}

                    <div className="flex justify-end gap-2 pt-1">
                        <button
                            type="button"
                            onClick={onClose}
                            disabled={busy}
                            className="rounded-lg border border-slate-200 px-3.5 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-50"
                        >
                            {t("Cancel", "キャンセル")}
                        </button>
                        <button
                            type="submit"
                            disabled={!password || busy}
                            className="inline-flex items-center gap-2 rounded-lg bg-indigo-600 px-3.5 py-2 text-sm font-semibold text-white shadow-sm transition hover:bg-indigo-700 disabled:cursor-not-allowed disabled:opacity-50"
                        >
                            {busy && <Loader2 className="h-4 w-4 animate-spin" aria-hidden />}
                            {busy ? t("Unlocking…", "解除中…") : t("Unlock and read", "解除して読み取る")}
                        </button>
                    </div>
                </form>
            </div>
        </div>
    );
}
