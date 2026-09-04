"use client";

/**
 * EducationKeyboardStrip — discoverable shortcuts for power users.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 */
const COPY = {
    label: { en: "Shortcuts", ja: "ショートカット" },
    navigate: { en: "↑↓ navigate list", ja: "↑↓ 一覧を移動" },
    open: { en: "Enter open", ja: "Enter で開く" },
    seal: { en: "Tab to seal", ja: "Tab で印鑑へ" },
} as const;

interface EducationKeyboardStripProps {
    locale: string;
    variant?: "list" | "seal";
}

export function EducationKeyboardStrip({ locale, variant = "list" }: EducationKeyboardStripProps) {
    const t = (key: keyof typeof COPY) => (locale === "ja" ? COPY[key].ja : COPY[key].en);

    return (
        <div className="edu-keyboard-strip" aria-label={t("label")}>
            <span className="edu-keyboard-strip-label">{t("label")}</span>
            <kbd className="edu-kbd">↑</kbd>
            <kbd className="edu-kbd">↓</kbd>
            <span className="edu-keyboard-strip-hint">{t("navigate")}</span>
            <span className="edu-keyboard-strip-sep" aria-hidden="true">
                ·
            </span>
            <kbd className="edu-kbd">Enter</kbd>
            <span className="edu-keyboard-strip-hint">{t("open")}</span>
            {variant === "seal" && (
                <>
                    <span className="edu-keyboard-strip-sep" aria-hidden="true">
                        ·
                    </span>
                    <span className="edu-keyboard-strip-hint">{t("seal")}</span>
                </>
            )}
        </div>
    );
}
