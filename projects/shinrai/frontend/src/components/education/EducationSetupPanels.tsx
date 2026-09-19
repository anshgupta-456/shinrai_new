"use client";

/**
 * EducationSetupPanels — roster · rubrics · inbox, one tap away, never in the way.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * These three panels used to render unconditionally at the TOP of the grading
 * cockpit, above "Awaiting your seal". So the column read:
 *
 *     roster import → rubric author → webhook inbox → THE SEAL → grades
 *
 * The seal is the moat. It is the one thing on this page that only a human can
 * do, and it sat fourth, under three panels a teacher touches once a term. On a
 * laptop it was reliably off-screen.
 *
 * Setup is not daily work, so it collapses. Nothing is removed and nothing is
 * hidden behind a menu — the three tabs are always visible, always one tap, and
 * a second tap on the open tab closes it again. Default is closed, which puts
 * the seal at the top of the column where it belongs.
 */
import { useState } from "react";
import { RosterPanel } from "@/components/education/RosterPanel";
import { RubricPanel } from "@/components/education/RubricPanel";
import { WebhookInbox } from "@/components/education/WebhookInbox";
import { useApp } from "@/lib/app-context";

type PanelKey = "roster" | "rubrics" | "inbox";

const COPY = {
    setup: { en: "Class setup", ja: "クラス設定" },
    roster: { en: "Roster", ja: "名簿" },
    rubrics: { en: "Rubrics", ja: "ルーブリック" },
    inbox: { en: "LMS inbox", ja: "LMS受信" },
    hint: {
        en: "Set once per term. Grading does not wait for it.",
        ja: "学期ごとに一度設定します。採点はこれを待ちません。",
    },
} as const;

function t(key: keyof typeof COPY, locale: string): string {
    return locale === "ja" ? COPY[key].ja : COPY[key].en;
}

export function EducationSetupPanels() {
    const { locale } = useApp();
    const [open, setOpen] = useState<PanelKey | null>(null);

    const tabs: { key: PanelKey; label: string }[] = [
        { key: "roster", label: t("roster", locale) },
        { key: "rubrics", label: t("rubrics", locale) },
        { key: "inbox", label: t("inbox", locale) },
    ];

    return (
        <section className="edu-setup" aria-label={t("setup", locale)}>
            <div className="edu-setup-head">
                <h2 className="edu-setup-title">{t("setup", locale)}</h2>
                <p className="edu-setup-hint">{t("hint", locale)}</p>
            </div>
            <div className="edu-setup-tabs" role="tablist" aria-label={t("setup", locale)}>
                {tabs.map((tab) => {
                    const active = open === tab.key;
                    return (
                        <button
                            key={tab.key}
                            type="button"
                            role="tab"
                            id={`edu-setup-tab-${tab.key}`}
                            aria-selected={active}
                            aria-controls={`edu-setup-panel-${tab.key}`}
                            className={`edu-setup-tab${active ? " edu-setup-tab--active" : ""}`}
                            // A second tap closes: the tab is a disclosure, not a
                            // one-of-three selector, because "none open" is the
                            // state a teacher wants on almost every visit.
                            onClick={() => setOpen(active ? null : tab.key)}
                        >
                            {tab.label}
                        </button>
                    );
                })}
            </div>
            {open && (
                <div
                    className="edu-setup-panel"
                    role="tabpanel"
                    id={`edu-setup-panel-${open}`}
                    aria-labelledby={`edu-setup-tab-${open}`}
                >
                    {open === "roster" && <RosterPanel />}
                    {open === "rubrics" && <RubricPanel />}
                    {open === "inbox" && <WebhookInbox />}
                </div>
            )}
        </section>
    );
}
