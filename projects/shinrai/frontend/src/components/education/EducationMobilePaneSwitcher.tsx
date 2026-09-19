"use client";

/**
 * EducationMobilePaneSwitcher — three-pane grading/exams on small screens.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 */
export type EducationMobilePane = "list" | "preview" | "review";

const COPY = {
    list: { en: "List", ja: "一覧" },
    preview: { en: "Preview", ja: "プレビュー" },
    review: { en: "Review", ja: "確認" },
} as const;

interface EducationMobilePaneSwitcherProps {
    pane: EducationMobilePane;
    onPaneChange: (pane: EducationMobilePane) => void;
    locale: string;
    hasPreview: boolean;
}

export function EducationMobilePaneSwitcher({
    pane,
    onPaneChange,
    locale,
    hasPreview,
}: EducationMobilePaneSwitcherProps) {
    const t = (key: keyof typeof COPY) => (locale === "ja" ? COPY[key].ja : COPY[key].en);

    const tabs: { id: EducationMobilePane; label: string; disabled?: boolean }[] = [
        { id: "list", label: t("list") },
        { id: "preview", label: t("preview"), disabled: !hasPreview },
        { id: "review", label: t("review") },
    ];

    return (
        <div
            className="edu-mobile-pane-switcher lg:hidden"
            role="tablist"
            aria-label={locale === "ja" ? "表示切替" : "Pane switcher"}
        >
            {tabs.map((tab) => (
                <button
                    key={tab.id}
                    type="button"
                    role="tab"
                    aria-selected={pane === tab.id}
                    disabled={tab.disabled}
                    className={`edu-mobile-pane-tab${pane === tab.id ? " edu-mobile-pane-tab--active" : ""}`}
                    onClick={() => onPaneChange(tab.id)}
                >
                    {tab.label}
                </button>
            ))}
        </div>
    );
}
