export type MinutesTemplateId = "standard" | "standup" | "decision_log" | "one_on_one";

export interface MinutesTemplate {
    id: MinutesTemplateId;
    labelEn: string;
    labelJa: string;
    hintEn: string;
    hintJa: string;
}

export const MINUTES_TEMPLATES: MinutesTemplate[] = [
    {
        id: "standard",
        labelEn: "Standard minutes",
        labelJa: "標準議事録",
        hintEn: "Summary · Decisions · Action items · Open questions",
        hintJa: "概要 · 決定事項 · アクション · 未決事項",
    },
    {
        id: "standup",
        labelEn: "Standup",
        labelJa: "スタンドアップ",
        hintEn: "Yesterday · Today · Blockers",
        hintJa: "昨日 · 今日 · ブロッカー",
    },
    {
        id: "decision_log",
        labelEn: "Decision log",
        labelJa: "決定ログ",
        hintEn: "Decision · Context · Owner · Deadline",
        hintJa: "決定 · 背景 · 担当 · 期限",
    },
    {
        id: "one_on_one",
        labelEn: "1:1",
        labelJa: "1on1",
        hintEn: "Topics · Feedback · Follow-ups",
        hintJa: "トピック · フィードバック · フォローアップ",
    },
];

export function templateLabel(t: MinutesTemplate, locale: string): string {
    return locale === "ja" ? t.labelJa : t.labelEn;
}

export function templateHint(t: MinutesTemplate, locale: string): string {
    return locale === "ja" ? t.hintJa : t.hintEn;
}
