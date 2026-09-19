"use client";

/**
 * EducationBrainPrompts — suggested knowledge queries for teachers.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 */
const PROMPTS = {
    rubric: {
        en: "Summarize the grading rubric for this class",
        ja: "このクラスの採点ルーブリックを要約して",
    },
    policy: {
        en: "What is our late-submission policy?",
        ja: "遅延提出の扱いはどうなっていますか？",
    },
    syllabus: {
        en: "Find chapter objectives in uploaded materials",
        ja: "アップロード教材から章の学習目標を探して",
    },
    exam: {
        en: "Draft one more multiple-choice from the source PDF",
        ja: "教材PDFから選択問題をもう1問作成して",
    },
} as const;

interface EducationBrainPromptsProps {
    locale: string;
    onSelect: (query: string) => void;
}

export function EducationBrainPrompts({ locale, onSelect }: EducationBrainPromptsProps) {
    const ja = locale === "ja";
    const items = [
        { key: "rubric", label: ja ? "ルーブリック" : "Rubric" },
        { key: "policy", label: ja ? "方針" : "Policy" },
        { key: "syllabus", label: ja ? "教材" : "Materials" },
        { key: "exam", label: ja ? "試験" : "Exams" },
    ] as const;

    return (
        <section className="edu-brain-prompts" aria-label={ja ? "おすすめの質問" : "Suggested queries"}>
            <h2 className="edu-brain-prompts-title">
                {ja ? "よく使う質問" : "Common teacher queries"}
            </h2>
            <div className="edu-brain-prompts-grid">
                {items.map((item) => (
                    <button
                        key={item.key}
                        type="button"
                        className="edu-brain-prompt-chip"
                        onClick={() =>
                            onSelect(ja ? PROMPTS[item.key].ja : PROMPTS[item.key].en)
                        }
                    >
                        <span className="edu-brain-prompt-chip-label">{item.label}</span>
                        <span className="edu-brain-prompt-chip-query">
                            {ja ? PROMPTS[item.key].ja : PROMPTS[item.key].en}
                        </span>
                    </button>
                ))}
            </div>
        </section>
    );
}
