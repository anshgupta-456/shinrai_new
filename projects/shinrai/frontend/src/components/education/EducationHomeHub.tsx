"use client";

/**
 * EducationHomeHub — quick paths into grading, exams, and the gradebook.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 */
import { BookOpen, ClipboardCheck, GraduationCap, Sparkles } from "lucide-react";
import Link from "next/link";
import { useApp } from "@/lib/app-context";
import { productPath } from "@/lib/product-routes";
import type { EducationPulseSnapshot } from "@/components/education/useEducationPulse";

const COPY = {
    kicker: { en: "Education workspace", ja: "教育ワークスペース" },
    title: { en: "Your class at a glance", ja: "クラスの状況" },
    subtitle: {
        en: "Grade answer sheets, author exams, and seal every record — all on-prem.",
        ja: "答案の採点・試験作成・成績確定を、すべてオンプレミスで。",
    },
    grading: { en: "Grading", ja: "採点" },
    gradingDesc: { en: "Upload sheets · AI draft · you seal", ja: "答案提出 · AI下書き · 印鑑で確定" },
    exams: { en: "Exams", ja: "試験" },
    examsDesc: { en: "Source materials · question drafts", ja: "教材 · 設問ドラフト" },
    gradebook: { en: "Gradebook", ja: "成績一覧" },
    gradebookDesc: { en: "Committed class record", ja: "確定済みの成績表" },
    assistant: { en: "Assistant", ja: "アシスタント" },
    assistantDesc: { en: "Ask about rubrics & policy", ja: "ルーブリック・方針の相談" },
    pending: { en: "awaiting seal", ja: "印鑑待ち" },
} as const;

function t<K extends keyof typeof COPY>(key: K, locale: string): string {
    return locale === "ja" ? COPY[key].ja : COPY[key].en;
}

export function EducationHomeHub({ pulse }: { pulse: EducationPulseSnapshot }) {
    const { locale } = useApp();
    const { submissions, pendingGrades, pendingExams } = pulse;

    const cards: Array<{
        href: string;
        icon: typeof ClipboardCheck;
        title: string;
        desc: string;
        badge?: string;
        accent?: boolean;
    }> = [
        {
            href: productPath("education", "grading"),
            icon: ClipboardCheck,
            title: t("grading", locale),
            desc: t("gradingDesc", locale),
            badge: pendingGrades > 0 ? `${pendingGrades} ${t("pending", locale)}` : submissions > 0 ? String(submissions) : undefined,
            accent: true,
        },
        {
            href: productPath("education", "exams"),
            icon: BookOpen,
            title: t("exams", locale),
            desc: t("examsDesc", locale),
            badge: pendingExams > 0 ? `${pendingExams} ${t("pending", locale)}` : undefined,
        },
        {
            href: productPath("education", "gradebook"),
            icon: GraduationCap,
            title: t("gradebook", locale),
            desc: t("gradebookDesc", locale),
        },
        {
            href: productPath("education", "assistant"),
            icon: Sparkles,
            title: t("assistant", locale),
            desc: t("assistantDesc", locale),
        },
    ];

    return (
        <section className="edu-home-hub" aria-labelledby="edu-home-hub-title">
            <header className="edu-home-hub-header">
                <p className="edu-home-hub-kicker">{t("kicker", locale)}</p>
                <h2 id="edu-home-hub-title" className="edu-home-hub-title">
                    {t("title", locale)}
                </h2>
                <p className="edu-home-hub-subtitle">{t("subtitle", locale)}</p>
            </header>
            <div className="edu-home-hub-grid">
                {cards.map((card) => {
                    const Icon = card.icon;
                    return (
                        <Link
                            key={card.href}
                            href={card.href}
                            className={`edu-home-hub-card${card.accent ? " edu-home-hub-card--accent" : ""}`}
                        >
                            <span className="edu-home-hub-card-icon" aria-hidden="true">
                                <Icon className="h-5 w-5" strokeWidth={1.75} />
                            </span>
                            <span className="edu-home-hub-card-body">
                                <span className="edu-home-hub-card-title">{card.title}</span>
                                <span className="edu-home-hub-card-desc">{card.desc}</span>
                            </span>
                            {card.badge && (
                                <span className="edu-home-hub-card-badge tabular">{card.badge}</span>
                            )}
                        </Link>
                    );
                })}
            </div>
        </section>
    );
}
