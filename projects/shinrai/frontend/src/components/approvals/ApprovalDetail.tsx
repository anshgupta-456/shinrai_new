"use client";

/**
 * ApprovalDetail — what you are actually approving (E1.5).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * The moat's promise is that a human decides. A card that shows only a title and
 * a one-line summary does not let them: an exam_publish read "Publish exam ex-1 /
 * To Class 3B" with not one question visible, and a grading_commit showed a score
 * with none of its working. This renders the signed body, per action kind, so the
 * seal is an informed decision rather than a rubber stamp.
 *
 * Everything here is DISPLAY. The advisory verdicts (evidence verification,
 * self-consistency) inform the human; they never gate, never auto-resolve, and
 * never substitute for the seal.
 */
import { Markdown } from "@/components/trace/Markdown";
import {
    answerOf,
    choicesOf,
    isCorrectOption,
    parseExamQuestions,
} from "@/lib/examQuestions";

type Locale = string;

const COPY = {
    gradesheet: { en: "Gradesheet", ja: "採点内訳" },
    question: { en: "Question", ja: "設問" },
    awarded: { en: "Awarded", ja: "得点" },
    criterion: { en: "Criterion", ja: "観点" },
    evidence: { en: "Evidence from the submission", ja: "答案からの根拠" },
    total: { en: "Total", ja: "合計" },
    questions: { en: "Questions", ja: "設問" },
    correctAnswer: { en: "Correct", ja: "正解" },
    points: { en: "pts", ja: "点" },
    feedback: { en: "Feedback to the student", ja: "生徒へのフィードバック" },
    notes: { en: "Notes", ja: "メモ" },
    to: { en: "To", ja: "宛先" },
    subject: { en: "Subject", ja: "件名" },
    examTitle: { en: "Title", ja: "タイトル" },
    audience: { en: "Audience", ja: "対象" },
    opens: { en: "Opens", ja: "開始" },
    unverified: { en: "not evidenced", ja: "根拠なし" },
    notFound: { en: "quote not in the submission", ja: "答案に該当なし" },
    tooShort: { en: "quote too short to check", ja: "引用が短すぎます" },
    absent: { en: "no evidence given", ja: "根拠の記載なし" },
    unreadable: {
        en: "The submission could not be read, so no item could be checked against it.",
        ja: "答案を読み取れなかったため、根拠を照合できませんでした。",
    },
    scoreMismatch: {
        en: "The total does not equal the sum of the items.",
        ja: "合計点が内訳の合計と一致しません。",
    },
    boundsBad: {
        en: "An item awards more than its maximum.",
        ja: "満点を超える配点の設問があります。",
    },
    consistencyDisagree: {
        en: "A second pass scored this differently — review manually.",
        ja: "再採点で結果が一致しませんでした。手動で確認してください。",
    },
    evidenceOk: { en: "Every item is evidenced", ja: "全設問に根拠あり" },
    evidenceReview: {
        en: "Some items are not evidenced by the submission — review before sealing",
        ja: "答案で裏づけできない設問があります。確認してから承認してください",
    },
    bodyUnavailable: {
        en: "This draft's contents could not be verified and are not shown.",
        ja: "この下書きの内容を検証できないため表示していません。",
    },
} as const;

function t(key: keyof typeof COPY, locale: Locale): string {
    return locale === "ja" ? COPY[key].ja : COPY[key].en;
}

/** The advisory verdicts written onto the draft by the BE background checks. */
interface AdvisoryMeta {
    consistency?: string;
    recheck_scores?: number[];
    evidence?: {
        state?: "ok" | "review" | "unreadable";
        items?: number;
        verified?: number;
        flagged?: { question_id: string; evidence: string }[];
        score_matches_items?: boolean | null;
        bounds_ok?: boolean;
    };
}

export function parseAdvisoryMeta(raw: string | undefined): AdvisoryMeta {
    if (!raw) return {};
    try {
        const parsed = JSON.parse(raw) as unknown;
        return parsed && typeof parsed === "object" && !Array.isArray(parsed)
            ? (parsed as AdvisoryMeta)
            : {};
    } catch {
        return {};
    }
}

interface GradeItem {
    question_id?: string;
    prompt?: string;
    awarded?: number | string;
    max?: number | string;
    evidence_quote?: string;
    rubric_criterion?: string;
    clarify_code?: string;
}

/**
 * Parse the gradesheet EXACTLY as the server does.
 *
 * SOURCE OF TRUTH: BE/src/lib/gradesheet.ts::parseGradesheet. The two must agree
 * on every alias and on the question_id fallback, because the evidence verdict's
 * `flagged` list is keyed by the id the SERVER resolved. If this parser derives a
 * different id, `flagged.get(qid)` misses and a row whose quote was NOT found in
 * the submission renders clean — the exact fabrication the evidence contract
 * exists to catch. Change one side, change both.
 */
function parseGradeItems(raw: string | undefined): GradeItem[] {
    if (!raw) return [];
    let value: unknown;
    try {
        value = JSON.parse(raw);
    } catch {
        return [];
    }
    if (value && !Array.isArray(value) && typeof value === "object") {
        const o = value as Record<string, unknown>;
        value = o.items ?? o.questions ?? o.per_question ?? [];
    }
    if (!Array.isArray(value)) return [];
    const items: GradeItem[] = [];
    for (const [i, row] of value.entries()) {
        if (!row || typeof row !== "object" || Array.isArray(row)) continue;
        const o = row as Record<string, unknown>;
        const awarded = o.awarded ?? o.score ?? o.points;
        const max = o.max ?? o.max_points ?? o.out_of;
        // Mirrors the server: a row without usable numbers is not an item.
        if (awarded === undefined || max === undefined) continue;
        const id = o.question_id ?? o.id ?? o.question;
        items.push({
            question_id: typeof id === "string" && id.trim() !== "" ? id.trim() : `q${i + 1}`,
            prompt: typeof o.prompt === "string" ? o.prompt : undefined,
            awarded: awarded as number | string,
            max: max as number | string,
            evidence_quote: [o.evidence_quote, o.evidence, o.quote].find(
                (v) => typeof v === "string" && v.trim() !== "",
            ) as string | undefined,
            rubric_criterion: [o.rubric_criterion, o.criterion].find(
                (v) => typeof v === "string" && v.trim() !== "",
            ) as string | undefined,
            clarify_code: typeof o.clarify_code === "string" ? o.clarify_code : undefined,
        });
    }
    return items;
}

function evidenceLabel(state: string, locale: Locale): string {
    if (state === "not_found") return t("notFound", locale);
    if (state === "too_short") return t("tooShort", locale);
    if (state === "absent") return t("absent", locale);
    return t("unverified", locale);
}

function Banner({ tone, children }: { tone: "warn" | "ok"; children: React.ReactNode }) {
    return (
        <p className={`approval-detail-banner approval-detail-banner--${tone}`} role="note">
            {children}
        </p>
    );
}

function Field({ label, value }: { label: string; value: string }) {
    return (
        <div className="approval-detail-field">
            <span className="approval-detail-field-label">{label}</span>
            <span className="approval-detail-field-value">{value}</span>
        </div>
    );
}

function Gradesheet({
    body,
    advisory,
    locale,
}: {
    body: Record<string, string>;
    advisory: AdvisoryMeta;
    locale: Locale;
}) {
    const items = parseGradeItems(body.per_question_json);
    const ev = advisory.evidence;
    // question_id → why it failed verification.
    const flagged = new Map((ev?.flagged ?? []).map((f) => [f.question_id, f.evidence]));

    return (
        <div className="approval-detail">
            {ev?.state === "unreadable" && <Banner tone="warn">⚠ {t("unreadable", locale)}</Banner>}
            {ev?.score_matches_items === false && (
                <Banner tone="warn">⚠ {t("scoreMismatch", locale)}</Banner>
            )}
            {ev?.bounds_ok === false && <Banner tone="warn">⚠ {t("boundsBad", locale)}</Banner>}
            {advisory.consistency === "disagree" && (
                <Banner tone="warn">
                    ⚠ {t("consistencyDisagree", locale)}
                    {Array.isArray(advisory.recheck_scores) && advisory.recheck_scores.length > 0
                        ? ` (${advisory.recheck_scores.join(" / ")})`
                        : ""}
                </Banner>
            )}
            {ev?.state === "ok" && items.length > 0 && (
                <Banner tone="ok">✓ {t("evidenceOk", locale)}</Banner>
            )}
            {/* "review" is the state that MATTERS — some item could not be
                evidenced. Without this banner the only signal was a per-row ⚠,
                which a row-level id mismatch could silently swallow. */}
            {ev?.state === "review" && (
                <Banner tone="warn">
                    ⚠ {t("evidenceReview", locale)}
                    {typeof ev.verified === "number" && typeof ev.items === "number"
                        ? ` (${ev.verified}/${ev.items})`
                        : ""}
                </Banner>
            )}

            {items.length > 0 && (
                <>
                    <h4 className="approval-detail-heading">{t("gradesheet", locale)}</h4>
                    <ul className="approval-gradesheet" role="list">
                        {items.map((item, i) => {
                            const qid = item.question_id ?? `q${i + 1}`;
                            const state = flagged.get(qid);
                            return (
                                <li
                                    key={qid}
                                    className={`approval-gradesheet-row${
                                        state ? " approval-gradesheet-row--flagged" : ""
                                    }`}
                                >
                                    <div className="approval-gradesheet-head">
                                        <span className="approval-gradesheet-qid tabular">{qid}</span>
                                        <span className="approval-gradesheet-score tabular">
                                            {String(item.awarded ?? "–")} / {String(item.max ?? "–")}
                                        </span>
                                    </div>
                                    {item.prompt && (
                                        <p className="approval-gradesheet-prompt">{item.prompt}</p>
                                    )}
                                    {item.rubric_criterion && (
                                        <p className="approval-gradesheet-criterion">
                                            {t("criterion", locale)}: {item.rubric_criterion}
                                        </p>
                                    )}
                                    {item.evidence_quote && (
                                        <blockquote className="approval-gradesheet-evidence">
                                            <span className="sr-only">{t("evidence", locale)}: </span>
                                            {item.evidence_quote}
                                        </blockquote>
                                    )}
                                    {item.clarify_code && (
                                        <p className="approval-gradesheet-clarify">
                                            ⚑ {item.clarify_code}
                                        </p>
                                    )}
                                    {state && (
                                        <p className="approval-gradesheet-flag">
                                            ⚠ {evidenceLabel(state, locale)}
                                        </p>
                                    )}
                                </li>
                            );
                        })}
                    </ul>
                </>
            )}

            {body.score && (
                <p className="approval-detail-total tabular">
                    {t("total", locale)}: {body.score}
                </p>
            )}
            {body.rubric_notes && (
                <div className="approval-detail-block">
                    <h4 className="approval-detail-heading">{t("notes", locale)}</h4>
                    <p className="approval-detail-text">{body.rubric_notes}</p>
                </div>
            )}
            {body.feedback_md && (
                <div className="approval-detail-block">
                    <h4 className="approval-detail-heading">{t("feedback", locale)}</h4>
                    <Markdown
                        content={body.feedback_md}
                        citations={[]}
                        activeRef={null}
                        onCitationClick={() => undefined}
                    />
                </div>
            )}
        </div>
    );
}

function ExamPaper({ body, locale }: { body: Record<string, string>; locale: Locale }) {
    const questions = parseExamQuestions(body.questions_json);
    return (
        <div className="approval-detail">
            {/* title becomes the published record name (executeExamPublish), so the
                teacher must see it before sealing. */}
            {body.title && <Field label={t("examTitle", locale)} value={body.title} />}
            {body.audience && <Field label={t("audience", locale)} value={body.audience} />}
            {body.opens_at && <Field label={t("opens", locale)} value={body.opens_at} />}
            <h4 className="approval-detail-heading">
                {t("questions", locale)} ({questions.length})
            </h4>
            <ol className="approval-exam-list">
                {questions.map((q, i) => {
                    const choices = choicesOf(q);
                    return (
                        <li key={i} className="approval-exam-item">
                            <p className="approval-exam-stem">{q.stem ?? q.question ?? ""}</p>
                            {choices.length > 0 && (
                                <ul className="approval-exam-options" role="list">
                                    {choices.map((choice, j) => (
                                        <li
                                            key={j}
                                            className={`approval-exam-option${
                                                isCorrectOption(choice, j, q)
                                                    ? " approval-exam-option--correct"
                                                    : ""
                                            }`}
                                        >
                                            <span className="tabular" aria-hidden="true">
                                                {String.fromCharCode(65 + j)}
                                            </span>{" "}
                                            {choice}
                                            {isCorrectOption(choice, j, q) && (
                                                // A VISIBLE marker, not styling. Which answer
                                                // is keyed correct is the substance of the
                                                // decision, so it must not depend on a CSS
                                                // class being present.
                                                <span className="approval-exam-correct-tag">
                                                    {" ✓ "}
                                                    {t("correctAnswer", locale)}
                                                </span>
                                            )}
                                        </li>
                                    ))}
                                </ul>
                            )}
                            {choices.length === 0 && answerOf(q) && (
                                <p className="approval-exam-answer">
                                    {t("correctAnswer", locale)}: {answerOf(q)}
                                </p>
                            )}
                            {typeof q.points === "number" && (
                                <p className="approval-exam-points tabular">
                                    {q.points} {t("points", locale)}
                                </p>
                            )}
                        </li>
                    );
                })}
            </ol>
            {body.notes && <p className="approval-detail-text">{body.notes}</p>}
        </div>
    );
}

/** Fields already carried by the card's title/summary — showing them again is noise. */
const SUPPRESSED_KEYS = new Set(["submission_id", "exam_id", "meeting_id", "task_id"]);

function GenericBody({ body, locale }: { body: Record<string, string>; locale: Locale }) {
    const labelFor = (key: string): string => {
        if (key === "to") return t("to", locale);
        if (key === "subject") return t("subject", locale);
        return key.replace(/_/g, " ");
    };
    const entries = Object.entries(body).filter(
        ([k, v]) => !SUPPRESSED_KEYS.has(k) && v.trim() !== "",
    );
    if (entries.length === 0) return null;
    return (
        <div className="approval-detail">
            {entries.map(([k, v]) =>
                v.length > 200 ? (
                    <div className="approval-detail-block" key={k}>
                        <h4 className="approval-detail-heading">{labelFor(k)}</h4>
                        <p className="approval-detail-text">{v}</p>
                    </div>
                ) : (
                    <Field key={k} label={labelFor(k)} value={v} />
                ),
            )}
        </div>
    );
}

export function ApprovalDetail({
    actionKind,
    body,
    bodyUnavailable,
    meta,
    locale,
}: {
    actionKind: string;
    body?: Record<string, string>;
    bodyUnavailable?: boolean;
    meta?: string;
    locale: Locale;
}) {
    const advisory = parseAdvisoryMeta(meta);

    if (bodyUnavailable || !body) {
        // Only say "unavailable" when the server told us so. A draft that simply
        // carries no body renders nothing rather than an alarming banner.
        return bodyUnavailable ? (
            <Banner tone="warn">⚠ {t("bodyUnavailable", locale)}</Banner>
        ) : null;
    }
    if (actionKind === "grading_commit") {
        return <Gradesheet body={body} advisory={advisory} locale={locale} />;
    }
    if (actionKind === "exam_publish") {
        return <ExamPaper body={body} locale={locale} />;
    }
    return <GenericBody body={body} locale={locale} />;
}
