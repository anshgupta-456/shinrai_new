"use client";

/**
 * RosterPanel — 名簿 CSV import (E3.2). Binding a student to a grade is a
 * separate teacher confirmation on the grade card, never this import.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 */
import { useApp } from "@/lib/app-context";
import { importRosterCsv, listRoster, type RosterStudent } from "@/lib/coreClient";
import { useCallback, useEffect, useRef, useState } from "react";

const COPY = {
    title: { en: "Class roster", ja: "名簿" },
    hint: {
        en: "CSV with 氏名 (name). 出席番号 / クラス / ふりがな optional.",
        ja: "CSV（氏名列が必須。出席番号・クラス・ふりがなは任意）",
    },
    import: { en: "Import CSV", ja: "CSVを取り込む" },
    empty: { en: "No roster yet", ja: "名簿はまだありません" },
    imported: { en: "Imported {n}", ja: "{n} 人を取り込みました" },
    skipped: { en: "{n} already on the roster", ja: "{n} 人は既に名簿にいます" },
} as const;

function t(key: keyof typeof COPY, locale: string): string {
    return locale === "ja" ? COPY[key].ja : COPY[key].en;
}

export function RosterPanel() {
    const { session, product, locale } = useApp();
    const [students, setStudents] = useState<RosterStudent[]>([]);
    const [status, setStatus] = useState<string>("");
    const [busy, setBusy] = useState(false);
    const input = useRef<HTMLInputElement>(null);

    const refresh = useCallback(async () => {
        if (!session) return;
        try {
            setStudents(await listRoster({ token: session.token, product }));
        } catch {
            setStudents([]);
        }
    }, [session?.token, product]);

    useEffect(() => {
        void refresh();
    }, [refresh]);

    const onFile = async (file: File | undefined) => {
        if (!session || !file || busy) return;
        setBusy(true);
        setStatus("");
        try {
            const csv = await file.text();
            const result = await importRosterCsv({ token: session.token, product }, csv);
            setStatus(
                t("imported", locale).replace("{n}", String(result.inserted)) +
                    (result.skipped_duplicates
                        ? ` · ${t("skipped", locale).replace("{n}", String(result.skipped_duplicates))}`
                        : ""),
            );
            await refresh();
        } catch {
            setStatus(locale === "ja" ? "取り込みに失敗しました" : "Import failed");
        } finally {
            setBusy(false);
            if (input.current) input.current.value = "";
        }
    };

    return (
        <section className="roster-panel shinrai-card">
            <header className="roster-panel-header">
                <div>
                    <h2 className="grading-section-title font-display">{t("title", locale)}</h2>
                    <p className="roster-panel-hint">{t("hint", locale)}</p>
                </div>
                <button
                    type="button"
                    className="shinrai-btn"
                    disabled={busy}
                    onClick={() => input.current?.click()}
                >
                    {t("import", locale)}
                </button>
                <input
                    ref={input}
                    type="file"
                    accept=".csv,text/csv"
                    hidden
                    aria-label={t("import", locale)}
                    onChange={(e) => void onFile(e.target.files?.[0])}
                />
            </header>
            {status && <p className="roster-panel-status">{status}</p>}
            {students.length === 0 ? (
                <p className="grading-empty-line">{t("empty", locale)}</p>
            ) : (
                <ul className="roster-list" role="list">
                    {students.map((s) => (
                        <li key={s.student_id} className="roster-row">
                            <span className="roster-name">{s.roster_name}</span>
                            <span className="roster-meta tabular">
                                {[s.student_number, s.class_name].filter(Boolean).join(" · ")}
                            </span>
                        </li>
                    ))}
                </ul>
            )}
        </section>
    );
}
