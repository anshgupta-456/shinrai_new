"use client";

/**
 * RubricPanel — author criteria and promote an uploaded file (E3.3).
 * Promote never invents criteria; the teacher types them.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 */
import { useApp } from "@/lib/app-context";
import {
    listFiles,
    listRubrics,
    promoteRubric,
    upsertRubric,
    type FileRow,
    type RubricRecord,
} from "@/lib/coreClient";
import { useCallback, useEffect, useState } from "react";

const COPY = {
    title: { en: "Rubrics", ja: "ルーブリック" },
    hint: {
        en: "Write criteria here, or promote an uploaded file and fill the points yourself. The assistant never invents a rubric.",
        ja: "観点はここに書くか、アップロードしたファイルを昇格してから自分で記入します。アシスタントが観点を作りません。",
    },
    empty: { en: "No rubrics yet", ja: "ルーブリックはまだありません" },
    name: { en: "Title", ja: "タイトル" },
    criterion: { en: "Criterion", ja: "観点" },
    points: { en: "Max", ja: "配点" },
    add: { en: "Add criterion", ja: "観点を追加" },
    save: { en: "Save rubric", ja: "保存" },
    promote: { en: "Promote file", ja: "ファイルを昇格" },
    chooseFile: { en: "Choose a file…", ja: "ファイルを選ぶ…" },
    noFiles: { en: "No uploaded files to promote", ja: "昇格できるファイルがありません" },
} as const;

function t(key: keyof typeof COPY, locale: string): string {
    return locale === "ja" ? COPY[key].ja : COPY[key].en;
}

const SKIP_KINDS = new Set(["grade", "exam", "submission"]);

export function RubricPanel() {
    const { session, product, locale } = useApp();
    const [rubrics, setRubrics] = useState<RubricRecord[]>([]);
    const [files, setFiles] = useState<FileRow[]>([]);
    const [title, setTitle] = useState("");
    const [rows, setRows] = useState([{ label: "", max_points: "" }]);
    const [fileId, setFileId] = useState("");
    const [status, setStatus] = useState("");
    const [busy, setBusy] = useState(false);

    const refresh = useCallback(async () => {
        if (!session) return;
        const opts = { token: session.token, product };
        try {
            const [r, f] = await Promise.all([
                listRubrics(opts),
                listFiles(opts).catch(() => [] as FileRow[]),
            ]);
            setRubrics(r);
            setFiles(f.filter((x) => !SKIP_KINDS.has(x.kind)));
        } catch {
            setRubrics([]);
        }
    }, [session?.token, product]);

    useEffect(() => {
        void refresh();
    }, [refresh]);

    const save = async () => {
        if (!session || busy || !title.trim()) return;
        setBusy(true);
        setStatus("");
        try {
            await upsertRubric(
                { token: session.token, product },
                {
                    title: title.trim(),
                    criteria: rows
                        .map((c) => ({ label: c.label.trim(), max_points: c.max_points.trim() }))
                        .filter((c) => c.label),
                },
            );
            setTitle("");
            setRows([{ label: "", max_points: "" }]);
            await refresh();
        } catch {
            setStatus(locale === "ja" ? "保存に失敗しました" : "Save failed");
        } finally {
            setBusy(false);
        }
    };

    const promote = async () => {
        if (!session || busy || !fileId) return;
        setBusy(true);
        setStatus("");
        try {
            await promoteRubric({ token: session.token, product }, fileId);
            setFileId("");
            await refresh();
        } catch {
            setStatus(locale === "ja" ? "昇格に失敗しました" : "Promote failed");
        } finally {
            setBusy(false);
        }
    };

    const promoted = new Set(rubrics.map((r) => r.source_file_id).filter(Boolean));
    const promotable = files.filter((f) => !promoted.has(f.file_id));

    return (
        <section className="roster-panel shinrai-card">
            <header className="roster-panel-header">
                <div>
                    <h2 className="grading-section-title font-display">{t("title", locale)}</h2>
                    <p className="roster-panel-hint">{t("hint", locale)}</p>
                </div>
            </header>
            {status && <p className="roster-panel-status">{status}</p>}
            <div className="rubric-author">
                <input
                    className="roster-bind-select"
                    value={title}
                    placeholder={t("name", locale)}
                    aria-label={t("name", locale)}
                    onChange={(e) => setTitle(e.target.value)}
                />
                {rows.map((row, i) => (
                    <div key={i} className="roster-bind-row">
                        <input
                            className="roster-bind-select"
                            value={row.label}
                            placeholder={t("criterion", locale)}
                            aria-label={t("criterion", locale)}
                            onChange={(e) => {
                                const next = [...rows];
                                next[i] = { ...next[i], label: e.target.value };
                                setRows(next);
                            }}
                        />
                        <input
                            className="roster-bind-select rubric-points-input"
                            value={row.max_points}
                            placeholder={t("points", locale)}
                            aria-label={t("points", locale)}
                            onChange={(e) => {
                                const next = [...rows];
                                next[i] = { ...next[i], max_points: e.target.value };
                                setRows(next);
                            }}
                        />
                    </div>
                ))}
                <div className="roster-bind-row">
                    <button
                        type="button"
                        className="shinrai-btn shinrai-btn-ghost"
                        onClick={() => setRows([...rows, { label: "", max_points: "" }])}
                    >
                        {t("add", locale)}
                    </button>
                    <button
                        type="button"
                        className="shinrai-btn"
                        disabled={busy || !title.trim()}
                        onClick={() => void save()}
                    >
                        {t("save", locale)}
                    </button>
                </div>
                <div className="roster-bind-row">
                    <select
                        className="roster-bind-select"
                        value={fileId}
                        aria-label={t("chooseFile", locale)}
                        onChange={(e) => setFileId(e.target.value)}
                    >
                        <option value="">{t("chooseFile", locale)}</option>
                        {promotable.map((f) => (
                            <option key={f.file_id} value={f.file_id}>
                                {f.name}
                            </option>
                        ))}
                    </select>
                    <button
                        type="button"
                        className="shinrai-btn"
                        disabled={busy || !fileId}
                        onClick={() => void promote()}
                    >
                        {t("promote", locale)}
                    </button>
                </div>
                {files.length === 0 && (
                    <p className="roster-panel-hint">{t("noFiles", locale)}</p>
                )}
            </div>
            {rubrics.length === 0 ? (
                <p className="grading-empty-line">{t("empty", locale)}</p>
            ) : (
                <ul className="roster-list" role="list">
                    {rubrics.map((r) => (
                        <li key={r.rubric_id} className="roster-row">
                            <span className="roster-name">{r.title}</span>
                            <span className="roster-meta tabular">
                                {r.criteria.length}
                                {locale === "ja" ? " 観点" : " criteria"}
                            </span>
                        </li>
                    ))}
                </ul>
            )}
        </section>
    );
}
