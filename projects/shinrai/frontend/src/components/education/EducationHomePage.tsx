"use client";

/**
 * EducationHomePage — education SKU home (grading-first, not corporate mail).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 */
import { EducationHomeHub } from "@/components/education/EducationHomeHub";
import { EducationSealBanner } from "@/components/education/EducationSealBanner";
import { useEducationPulse } from "@/components/education/useEducationPulse";
import { BriefingCard, useConnectorData } from "@/components/connectors/ConnectorSurfaces";
import { useApp } from "@/lib/app-context";

const COPY = {
    greetingMorning: { en: "Good morning", ja: "おはようございます" },
    greetingAfternoon: { en: "Good afternoon", ja: "こんにちは" },
    greetingEvening: { en: "Good evening", ja: "こんばんは" },
} as const;

function tHour(hour: number, locale: string): string {
    const key =
        hour < 12 ? "greetingMorning" : hour < 18 ? "greetingAfternoon" : "greetingEvening";
    return locale === "ja" ? COPY[key].ja : COPY[key].en;
}

function jwtName(token: string): string {
    try {
        const [, payload] = token.split(".");
        if (!payload) return "";
        const json = JSON.parse(atob(payload.replace(/-/g, "+").replace(/_/g, "/"))) as {
            name?: unknown;
            email?: unknown;
        };
        if (typeof json.name === "string" && json.name) return json.name.split(" ")[0] ?? json.name;
        if (typeof json.email === "string") return json.email.split("@")[0] ?? "";
    } catch {
        /* ignore */
    }
    return "";
}

export function EducationHomePage() {
    const { session, product, locale } = useApp();
    const pulse = useEducationPulse();
    const { pendingGrades, pendingExams, submissions, graded, sources, exams, loading } = pulse;
    const connectorOpts = session ? { token: session.token, product, locale } : null;
    const { briefing, connectors, loading: connectorsLoading } = useConnectorData(connectorOpts);

    const hour = new Date().getHours();
    const today = new Date().toLocaleDateString(locale === "ja" ? "ja-JP" : "en-US", {
        weekday: "long",
        month: "long",
        day: "numeric",
    });
    const name = session ? jwtName(session.token) : "";

    return (
        <div className="edu-home-page">
            <div className="edu-home-page-ambient" aria-hidden="true" />
            <div className="edu-home-page-inner">
                <header className="edu-home-hero shinrai-card">
                    <p className="edu-home-hero-date">{today}</p>
                    <h1 className="edu-home-hero-title">
                        {tHour(hour, locale)}
                        {name ? (
                            <>
                                {locale === "ja" ? "、" : ", "}
                                <span className="edu-home-hero-name">{name}</span>
                                {locale === "ja" ? "さん" : ""}
                            </>
                        ) : null}
                    </h1>
                    <p className="edu-home-hero-sub">
                        {locale === "ja"
                            ? "採点・試験・成績 — すべて印鑑で確定します。"
                            : "Grading, exams, and records — every outcome is sealed by you."}
                    </p>
                </header>

                <EducationSealBanner
                    locale={locale}
                    gradingPending={pendingGrades}
                    examPending={pendingExams}
                />

                <div className="edu-home-stats" aria-label={locale === "ja" ? "クラス統計" : "Class stats"}>
                    {[
                        {
                            label: locale === "ja" ? "答案" : "Submissions",
                            value: submissions,
                        },
                        {
                            label: locale === "ja" ? "確定済み" : "Graded",
                            value: graded,
                        },
                        {
                            label: locale === "ja" ? "教材" : "Sources",
                            value: sources,
                        },
                        {
                            label: locale === "ja" ? "試験" : "Exams",
                            value: exams,
                        },
                    ].map((stat) => (
                        <div
                            key={stat.label}
                            className={`edu-home-stat-tile${loading ? " edu-home-stat-tile--skeleton" : ""}`}
                        >
                            <span className="edu-home-stat-value tabular">
                                {loading ? "—" : stat.value}
                            </span>
                            <span className="edu-home-stat-label">{stat.label}</span>
                        </div>
                    ))}
                </div>

                <EducationHomeHub pulse={pulse} />

                {(briefing?.items?.length || connectors.length > 0) && (
                    <section className="edu-home-briefing">
                        <BriefingCard
                            briefing={briefing}
                            connectors={connectors}
                            loading={connectorsLoading}
                            locale={locale}
                            title={locale === "ja" ? "本日のブリーフィング" : "Today's briefing"}
                            emptyLabel={
                                locale === "ja"
                                    ? "本日は報告事項がありません。"
                                    : "Nothing to report today."
                            }
                        />
                    </section>
                )}
            </div>
        </div>
    );
}
