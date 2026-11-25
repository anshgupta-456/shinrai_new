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
import { useMemo, useState } from "react";
import { Markdown } from "@/components/trace/Markdown";
import { parseGradesheet, type GradeItem } from "@core-education";
import {
    answerOf,
    choicesOf,
    examPaperMixLine,
    isCorrectOption,
    parseExamQuestions,
    pointsOf,
    questionTypeClass,
    questionTypeLabel,
    questionTypeOf,
    type ExamQuestion,
} from "@/lib/examQuestions";

type Locale = string;

export type GradeCorrectionItem = {
    question_id: string;
    awarded: number;
    note?: string;
};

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
    paperIssues: {
        en: "Problems found in this paper — review before publishing",
        ja: "この問題用紙に不備があります。公開前に確認してください",
    },
    issue_no_stem: { en: "no question text", ja: "設問文がありません" },
    issue_no_answer: { en: "no answer recorded", ja: "解答がありません" },
    issue_answer_not_in_choices: {
        en: "the recorded answer matches none of the choices",
        ja: "解答が選択肢のいずれとも一致しません",
    },
    issue_single_choice: { en: "only one choice", ja: "選択肢が1つだけです" },
    issue_duplicate_choices: { en: "duplicate choices", ja: "選択肢が重複しています" },
    issue_duplicate_question: { en: "duplicates an earlier question", ja: "前の設問と重複しています" },
    issue_bad_points: { en: "invalid points", ja: "配点が不正です" },
    // E2.3 N-draft aggregation. Worded as a SECOND OPINION, never as a verdict:
    // the passes are the same model that wrote the paper, so "disagrees" is a
    // reason to look, not a finding of fact. The teacher owns the key.
    keyDisputed: {
        en: "Answer key questioned on some questions — a second reading disagreed",
        ja: "解答に疑義があります。再確認してください",
    },
    keyDisputedItem: {
        en: "a second reading chose",
        ja: "再確認では次を選択",
    },
    keyDisputedInstead: { en: "instead of", ja: "／記録された解答" },
    keyUnstable: {
        en: "ambiguous — repeated readings did not agree with each other",
        ja: "設問が曖昧です（再確認の結果が一致しませんでした）",
    },
    sourceMissing: {
        en: "Some keyed answers were not found in the source material — review before publishing",
        ja: "出題元の教材に見当たらない解答があります。公開前に確認してください",
    },
    sourceUnreadable: {
        en: "The source material could not be read, so keyed answers could not be checked against it.",
        ja: "出題元の教材を読み取れなかったため、解答を照合できませんでした。",
    },
    sourceNotFoundItem: {
        en: "keyed answer not found in the source material",
        ja: "出題元の教材にこの解答が見当たりません",
    },
    stemNotInSourceItem: {
        en: "this question does not appear to be about the source material",
        ja: "この設問は出題元の教材と結びついていないようです",
    },
    independentDisputed: {
        en: "A different on-prem model disagreed with the recorded key",
        ja: "別モデルが出題の解答に同意しませんでした",
    },
    independentDisputedItem: {
        en: "independent reading chose",
        ja: "独立した確認では次を選択",
    },
    examTitle: { en: "Title", ja: "タイトル" },
    audience: { en: "Audience", ja: "対象" },
    opens: { en: "Opens", ja: "開始" },
    coverageGaps: {
        en: "Untested source sections",
        ja: "出題されていない教材セクション",
    },
    coverageOk: {
        en: "Every source section is tested",
        ja: "全セクションから出題されています",
    },
    difficultyMismatch: {
        en: "Declared difficulty contradicts the deterministic proxy — review the marked items",
        ja: "指定難易度が機械判定と矛盾しています。該当設問を確認してください",
    },
    difficultyItem: { en: "declared", ja: "指定" },
    difficultyReads: { en: "but reads as", ja: "が判定は" },
    answerabilityReview: {
        en: "Some questions may not be answerable from the source material — review the marked items",
        ja: "教材だけでは解答を導けない可能性のある設問があります。確認してください",
    },
    answerabilityPartial: {
        en: "The source material is longer than the answerability check can read — only its first part was checked",
        ja: "教材が長いため、解答可否の確認は冒頭部分のみが対象です",
    },
    notInferableItem: {
        en: "the source alone may not be enough to derive this answer",
        ja: "教材のみからは解答を導けない可能性",
    },
    sourceDisagreesItem: {
        en: "answering from the source alone chose",
        ja: "教材のみから解答すると次を選択",
    },
    unverified: { en: "not evidenced", ja: "根拠なし" },
    notFound: { en: "quote not in the submission", ja: "答案に該当なし" },
    tooShort: { en: "quote too short to check", ja: "引用が短すぎます" },
    absent: { en: "no evidence given", ja: "根拠の記載なし" },
    awardSuspect: {
        en: "full marks on a hedge/partial quote — review the award",
        ja: "部分・曖昧な引用に満点 — 配点を確認",
    },
    blankCredit: { en: "marks on a blank answer", ja: "空欄への加点" },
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
    correctionsTitle: { en: "Your corrections", ja: "修正内容" },
    correctedTotal: { en: "Corrected total", ja: "修正後の合計" },
    changedCount: { en: "changed", ja: "件修正" },
    sendCorrections: { en: "Send corrections", ja: "修正を送る" },
    resetCorrections: { en: "Reset", ja: "リセット" },
    sendingCorrections: { en: "Minting…", ja: "作成中…" },
    correctionsFailed: {
        en: "Could not mint the corrected grade.",
        ja: "修正後の採点を作成できませんでした。",
    },
    correctionsHint: {
        en: "Editing does not change this draft. Sending mints a new grade card with your numbers. You still seal that one — nothing is committed until you approve.",
        ja: "編集してもこの下書きは変わりません。送信すると修正後の配点で新しい採点カードが作られます。確定するのは承認したときだけです。",
    },
    examCorrectionsHint: {
        en: "Editing does not change this draft. Sending asks the exam agent to re-issue the same paper with your answer key, and you approve that one.",
        ja: "編集してもこの下書きは変わりません。送信すると試験エージェントが同じ問題用紙を修正後の解答で再作成し、それを承認します。",
    },
    resolveClarify: { en: "Your decision", ja: "先生の判断" },
    duplicateGrade: {
        en: "Another pending grade already exists for this same submission — sealing both records two grades for one student.",
        ja: "同じ提出物に対する採点がすでに保留中です。両方を承認すると1名に2つの成績が記録されます。",
    },
    evidenceOk: { en: "Every item is evidenced", ja: "全設問に根拠あり" },
    evidenceOkNear: {
        en: "Every item matched — some with OCR divergence. Inspect the marked spans before sealing.",
        ja: "全設問が一致しました（一部はOCRの読み違いを含む近似一致）。該当箇所を確認してから承認してください。",
    },
    nearMatch: {
        en: "matched with OCR divergence — inspect the span",
        ja: "OCRの読み違いを含む近似一致 — 記載箇所を確認",
    },
    nearSpanLabel: { en: "submission reads", ja: "答案の記載" },
    evidenceReview: {
        en: "Some items are not evidenced by the submission — review before sealing",
        ja: "答案で裏づけできない設問があります。確認してから承認してください",
    },
    bodyUnavailable: {
        en: "This draft's contents could not be verified and are not shown.",
        ja: "この下書きの内容を検証できないため表示していません。",
    },
    // An approval is short-lived on purpose (a signed token with an expiry). Past it the contents cannot be shown or
    // approved, which is expected — "could not be verified" reads like tampering.
    draftExpired: {
        en: "This draft expired — approvals are short-lived on purpose. Ask for the reply again to approve it.",
        ja: "この下書きは期限切れです。承認は短時間のみ有効です。もう一度返信を準備してください。",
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
        state?: "ok" | "ok_near" | "review" | "unreadable";
        items?: number;
        verified?: number;
        /** §3.1 tolerant tier: items matched within the OCR-divergence budget. */
        near?: number;
        flagged?: { question_id: string; evidence: string; near_span?: string }[];
        score_matches_items?: boolean | null;
        bounds_ok?: boolean;
        duplicate_of?: string[];
    };
    /** E2.3 deterministic exam validation. */
    paper?: {
        questions?: number;
        issues?: { index: number; code: string }[];
        total_points?: number | null;
        clean?: boolean;
    };
    /**
     * E2.3 N-draft aggregation — the semantic half. `paper` above can prove a
     * key points at nothing; this suggests it points at the WRONG choice.
     * Absent whenever every pass failed, so its absence is "not checked", NOT
     * "no problems found".
     */
    paper_consistency?: {
        checked?: number;
        passes?: number;
        disputed?: { index: number; keyed: string; model: string; votes: number }[];
        unstable?: number[];
        skipped_free_text?: number;
        skipped_over_cap?: number;
        skipped_no_keyed_choice?: number;
        independent_checked?: number;
        independent_disputed?: { index: number; keyed: string; model: string }[];
    };
    /**
     * E-006 source occurrence — keyed answer found in source_file_ids text.
     * Not a claim of inference-answerability. Absent / no_source = not checked.
     */
    source?: {
        state?: "ok" | "review" | "unreadable" | "no_source";
        checked?: number;
        verified?: number;
        flagged?: { index: number; evidence: string }[];
        skipped_too_short?: number;
        skipped_unresolved_key?: number;
    };
    /** §5.2 coverage matrix — which source sections the paper touches. */
    coverage?: {
        state?: "ok" | "gaps" | "no_sections";
        sections_total?: number;
        sections_covered?: number;
        uncovered?: string[];
        uncovered_truncated?: boolean;
        unattributed_questions?: number[];
    };
    /** §5.2 difficulty proxy — confident target/proxy contradictions only. */
    difficulty?: {
        state?: "ok" | "review" | "no_targets";
        checked?: number;
        flagged?: { index: number; target: string; proxy: string }[];
        mix?: Record<string, number>;
    };
    /** D-008: source-grounded answerability — can the paper be sat from the
     *  sources alone? Absent = not checked, NOT "no problems found". */
    answerability?: {
        state?: "ok" | "review" | "no_source";
        checked?: number;
        verified?: number;
        flagged?: { index: number; evidence: string; source_choice?: string }[];
        /** True when the source was longer than the check could read: only its first part was checked. */
        source_partial?: boolean;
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

/* The gradesheet parser used to be re-implemented here, mirroring the server's
 * aliases and id fallback by hand. The two drifted and a row whose quote was
 * NOT found in the submission rendered clean (D-003). Both sides now read
 * shared/educationContract.ts, so the id this renders is BY CONSTRUCTION the id
 * the evidence verdict is keyed by. */

function evidenceLabel(state: string, locale: Locale): string {
    if (state === "not_found") return t("notFound", locale);
    if (state === "too_short") return t("tooShort", locale);
    if (state === "absent") return t("absent", locale);
    if (state === "award_suspect") return t("awardSuspect", locale);
    if (state === "blank_credit") return t("blankCredit", locale);
    if (state === "near") return t("nearMatch", locale);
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
    onApplyGradeCorrections,
    onCorrections,
}: {
    body: Record<string, string>;
    advisory: AdvisoryMeta;
    locale: Locale;
    onApplyGradeCorrections?: (items: GradeCorrectionItem[]) => void | Promise<void>;
    onCorrections?: (prompt: string) => void;
}) {
    const items = useMemo(() => parseGradesheet(body.per_question_json), [body.per_question_json]);
    const ev = advisory.evidence;
    // question_id → the whole flag: why it failed verification, and for the §3.1
    // tolerant tier the best-matching submission span the teacher inspects.
    const flagged = new Map((ev?.flagged ?? []).map((f) => [f.question_id, f]));

    // THE HITL PIVOT (hitl-architecture.md): the teacher corrects the extraction
    // rather than accepting or rejecting it whole. Edits live in local state and
    // change NOTHING on the server — this draft stays exactly as signed. Sending
    // asks Core to mint a NEW grading_commit from these numbers (E-005). The
    // teacher still seals; nothing lands until POST /agent/approve.
    const [edits, setEdits] = useState<Record<string, string>>({});
    const [notes, setNotes] = useState<Record<string, string>>({});
    const [sending, setSending] = useState(false);
    const [sendError, setSendError] = useState<string | null>(null);
    const canEdit = Boolean(onApplyGradeCorrections ?? onCorrections);

    const editedAwarded = (item: GradeItem, qid: string): number => {
        const raw = edits[qid];
        if (raw === undefined || raw.trim() === "") return Number(item.awarded) || 0;
        const n = Number(raw);
        return Number.isFinite(n) ? n : Number(item.awarded) || 0;
    };
    const changed = items.filter((item, i) => {
        const qid = item.question_id ?? `q${i + 1}`;
        const e = edits[qid];
        return (e !== undefined && e.trim() !== "" && Number(e) !== Number(item.awarded))
            || (notes[qid] !== undefined && notes[qid].trim() !== "");
    }).length;
    const correctedTotal = items.reduce(
        (sum, item, i) => sum + editedAwarded(item, item.question_id ?? `q${i + 1}`),
        0,
    );

    /** Changed rows only — unspecified items keep their original award. */
    const buildCorrectionItems = (): GradeCorrectionItem[] => {
        const out: GradeCorrectionItem[] = [];
        for (const [i, item] of items.entries()) {
            const qid = item.question_id ?? `q${i + 1}`;
            const e = edits[qid];
            const note = notes[qid]?.trim();
            const awardChanged =
                e !== undefined && e.trim() !== "" && Number(e) !== Number(item.awarded);
            if (!awardChanged && !note) continue;
            const row: GradeCorrectionItem = {
                question_id: qid,
                awarded: editedAwarded(item, qid),
            };
            if (note) row.note = note;
            out.push(row);
        }
        return out;
    };

    /** An UNAMBIGUOUS instruction: exact ids, exact numbers, nothing to infer. */
    const buildCorrectionPrompt = (): string => {
        const lines = items.map((item, i) => {
            const qid = item.question_id ?? `q${i + 1}`;
            const note = notes[qid]?.trim();
            return `- ${qid}: awarded ${editedAwarded(item, qid)} of ${String(item.max)}` +
                (note ? ` — teacher note: ${note}` : "");
        });
        return [
            `The teacher reviewed your grade draft for submission ${body.submission_id ?? ""} and corrected it.`,
            "Re-issue grading_commit with EXACTLY these per-question awards — do not re-grade, do not change any number, and keep each item's existing evidence_quote:",
            ...lines,
            `Total score must be ${correctedTotal}.`,
        ].join("\n");
    };

    return (
        <div className="approval-detail">
            {Array.isArray(ev?.duplicate_of) && ev.duplicate_of.length > 0 && (
                <Banner tone="warn">⚠ {t("duplicateGrade", locale)}</Banner>
            )}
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
            {/* §3.1 tolerant tier: nothing is unevidenced, but some matches carry
                OCR divergence — attention without alarm, spans marked per row. */}
            {ev?.state === "ok_near" && items.length > 0 && (
                <Banner tone="warn">
                    ≈ {t("evidenceOkNear", locale)}
                    {typeof ev.near === "number" && typeof ev.items === "number"
                        ? ` (${ev.near}/${ev.items})`
                        : ""}
                </Banner>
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
                            const flag = flagged.get(qid);
                            const state = flag?.evidence;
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
                                            {canEdit ? (
                                                <input
                                                    type="number"
                                                    className="approval-gradesheet-input tabular"
                                                    aria-label={`${qid} ${t("awarded", locale)}`}
                                                    min={0}
                                                    max={Number(item.max) || undefined}
                                                    value={edits[qid] ?? String(item.awarded ?? "")}
                                                    onChange={(e) =>
                                                        setEdits((prev) => ({ ...prev, [qid]: e.target.value }))
                                                    }
                                                />
                                            ) : (
                                                String(item.awarded ?? "–")
                                            )}
                                            {" / "}
                                            {String(item.max ?? "–")}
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
                                    {/* hitl-architecture §3: a clarify code is a WORK ITEM —
                                        a question with an input — never a silent zero. */}
                                    {canEdit && item.clarify_code && (
                                        <label className="approval-gradesheet-note">
                                            <span className="approval-gradesheet-note-label">
                                                {t("resolveClarify", locale)}
                                            </span>
                                            <input
                                                type="text"
                                                className="approval-gradesheet-note-input"
                                                value={notes[qid] ?? ""}
                                                onChange={(e) =>
                                                    setNotes((prev) => ({ ...prev, [qid]: e.target.value }))
                                                }
                                            />
                                        </label>
                                    )}
                                    {state && (
                                        <p className="approval-gradesheet-flag">
                                            {state === "near" ? "≈" : "⚠"} {evidenceLabel(state, locale)}
                                        </p>
                                    )}
                                    {/* §3.1: show BOTH strings — the model's quote is
                                        already above; this is what the submission's
                                        own text reads at the best-matching span. */}
                                    {state === "near" && flag?.near_span && (
                                        <blockquote className="approval-gradesheet-evidence approval-gradesheet-evidence--near">
                                            <span className="approval-gradesheet-near-label">
                                                {t("nearSpanLabel", locale)}:{" "}
                                            </span>
                                            {flag.near_span}
                                        </blockquote>
                                    )}
                                </li>
                            );
                        })}
                    </ul>
                    {canEdit && changed > 0 && (
                        <div className="approval-corrections">
                            <p className="approval-corrections-head">
                                <strong>{t("correctionsTitle", locale)}</strong>{" "}
                                <span className="tabular">
                                    {changed} {t("changedCount", locale)}
                                </span>
                                {" · "}
                                <span className="tabular">
                                    {t("correctedTotal", locale)}: {correctedTotal}
                                </span>
                            </p>
                            <p className="approval-corrections-hint">{t("correctionsHint", locale)}</p>
                            {sendError && (
                                <p className="approval-corrections-hint" role="alert">
                                    {sendError}
                                </p>
                            )}
                            <div className="approval-corrections-actions">
                                <button
                                    type="button"
                                    className="shinrai-btn shinrai-btn-primary"
                                    disabled={sending}
                                    onClick={() => {
                                        if (onApplyGradeCorrections) {
                                            const payload = buildCorrectionItems();
                                            if (payload.length === 0) return;
                                            setSending(true);
                                            setSendError(null);
                                            void Promise.resolve(onApplyGradeCorrections(payload))
                                                .catch(() => {
                                                    setSendError(t("correctionsFailed", locale));
                                                })
                                                .finally(() => setSending(false));
                                            return;
                                        }
                                        onCorrections?.(buildCorrectionPrompt());
                                    }}
                                >
                                    {sending ? t("sendingCorrections", locale) : t("sendCorrections", locale)}
                                </button>
                                <button
                                    type="button"
                                    className="shinrai-btn"
                                    disabled={sending}
                                    onClick={() => {
                                        setEdits({});
                                        setNotes({});
                                    }}
                                >
                                    {t("resetCorrections", locale)}
                                </button>
                            </div>
                        </div>
                    )}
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

function ExamPaper({
    body,
    advisory,
    locale,
    onCorrections,
}: {
    body: Record<string, string>;
    advisory: AdvisoryMeta;
    locale: Locale;
    onCorrections?: (prompt: string) => void;
}) {
    const questions = parseExamQuestions(body.questions_json);
    const mixLine = examPaperMixLine(questions, locale);
    const issues = advisory.paper?.issues ?? [];
    // E2.3 second opinion. Rendered beside the deterministic issues because to a
    // teacher they are the same job — "what on this paper needs my eye" — even
    // though one is a proof and the other is a suggestion.
    const disputed = new Map(
        (advisory.paper_consistency?.disputed ?? []).map((d) => [d.index, d]),
    );
    const independentDisputed = new Map(
        (advisory.paper_consistency?.independent_disputed ?? []).map((d) => [d.index, d]),
    );
    const unstable = new Set(advisory.paper_consistency?.unstable ?? []);
    const sourceFlags = new Map(
        (advisory.source?.flagged ?? []).map((f) => [f.index, f.evidence]),
    );
    const difficultyFlags = new Map(
        (advisory.difficulty?.flagged ?? []).map((f) => [f.index, f]),
    );
    const answerabilityFlags = new Map(
        (advisory.answerability?.flagged ?? []).map((f) => [f.index, f]),
    );

    // The same HITL loop grading got in E1.4, for the other Education write.
    // examPaper.ts can now tell a teacher their answer key matches none of its
    // choices — but until this, all they could do about it was reject the whole
    // paper and ask again. Correcting the key is the fix for the most common
    // finding, so that is what is editable. Local state only: this draft stays
    // exactly as signed, and the corrected paper comes back as its own draft.
    const [keys, setKeys] = useState<Record<number, string>>({});
    const keyFor = (q: ExamQuestion, i: number): string => keys[i] ?? answerOf(q) ?? "";
    const changed = questions.filter((q, i) => (keys[i] ?? "").trim() !== "" && keys[i] !== answerOf(q));

    const buildExamCorrectionPrompt = (): string =>
        [
            `The teacher reviewed your exam draft ${body.exam_id ?? ""} and corrected the answer key.`,
            "Re-issue exam_publish with the SAME questions and title — change nothing except these answers:",
            ...changed.map((q, idx) => {
                const i = questions.indexOf(q);
                return `- Q${i + 1} (${(q.stem ?? q.question ?? "").slice(0, 60)}): answer is now ${keyFor(q, i)}`;
            }),
            "Every other question, choice, and point value must stay byte-identical.",
        ].join("\n");
    // index → the problems found at that position on the paper.
    const byIndex = new Map<number, string[]>();
    for (const it of issues) {
        byIndex.set(it.index, [...(byIndex.get(it.index) ?? []), it.code]);
    }
    const issueLabel = (code: string): string => {
        const key = `issue_${code}` as keyof typeof COPY;
        return key in COPY ? t(key, locale) : code;
    };
    return (
        <div className="approval-detail">
            {/* title becomes the published record name (executeExamPublish), so the
                teacher must see it before sealing. */}
            {issues.length > 0 && (
                <Banner tone="warn">
                    ⚠ {t("paperIssues", locale)} ({issues.length})
                </Banner>
            )}
            {disputed.size > 0 && (
                <Banner tone="warn">
                    ⚠ {t("keyDisputed", locale)} ({disputed.size})
                </Banner>
            )}
            {independentDisputed.size > 0 && (
                <Banner tone="warn">
                    ⚠ {t("independentDisputed", locale)} ({independentDisputed.size})
                </Banner>
            )}
            {advisory.source?.state === "unreadable" && (
                <Banner tone="warn">⚠ {t("sourceUnreadable", locale)}</Banner>
            )}
            {advisory.source?.state === "review" && (
                <Banner tone="warn">
                    ⚠ {t("sourceMissing", locale)}
                    {typeof advisory.source.verified === "number" &&
                    typeof advisory.source.checked === "number"
                        ? ` (${advisory.source.verified}/${advisory.source.checked})`
                        : ""}
                </Banner>
            )}
            {/* §5.2 coverage matrix — untested source sections, by path. */}
            {advisory.coverage?.state === "gaps" && (
                <Banner tone="warn">
                    ⚠ {t("coverageGaps", locale)} (
                    {(advisory.coverage.sections_total ?? 0) -
                        (advisory.coverage.sections_covered ?? 0)}
                    /{advisory.coverage.sections_total ?? 0}):{" "}
                    {(advisory.coverage.uncovered ?? []).join(" · ")}
                    {advisory.coverage.uncovered_truncated ? " …" : ""}
                </Banner>
            )}
            {advisory.coverage?.state === "ok" &&
                (advisory.coverage.sections_total ?? 0) > 0 && (
                    <Banner tone="ok">
                        ✓ {t("coverageOk", locale)} ({advisory.coverage.sections_total})
                    </Banner>
                )}
            {/* §5.2 difficulty proxy — only confident contradictions flag. */}
            {advisory.difficulty?.state === "review" && (
                <Banner tone="warn">
                    ⚠ {t("difficultyMismatch", locale)} (
                    {(advisory.difficulty.flagged ?? []).length})
                </Banner>
            )}
            {/* D-008: source-grounded answerability. */}
            {advisory.answerability?.state === "review" && (
                <Banner tone="warn">
                    ⚠ {t("answerabilityReview", locale)} (
                    {(advisory.answerability.flagged ?? []).length})
                </Banner>
            )}
            {advisory.answerability?.source_partial === true && (
                <Banner tone="warn">⚠ {t("answerabilityPartial", locale)}</Banner>
            )}
            {body.title && <Field label={t("examTitle", locale)} value={body.title} />}
            {body.audience && <Field label={t("audience", locale)} value={body.audience} />}
            {body.opens_at && <Field label={t("opens", locale)} value={body.opens_at} />}
            <h4 className="approval-detail-heading">
                {t("questions", locale)} ({questions.length})
            </h4>
            {mixLine ? <p className="approval-exam-mix tabular">{mixLine}</p> : null}
            <ol className="approval-exam-list">
                {questions.map((q, i) => {
                    const choices = choicesOf(q);
                    const qType = questionTypeOf(q);
                    const pts = pointsOf(q);
                    return (
                        <li key={i} className="approval-exam-item">
                            <p className="approval-exam-stem">{q.stem ?? q.question ?? ""}</p>
                            {(byIndex.get(i + 1) ?? []).map((code) => (
                                <p key={code} className="approval-exam-issue">
                                    ⚠ {issueLabel(code)}
                                </p>
                            ))}
                            {disputed.has(i + 1) && (
                                <p className="approval-exam-issue">
                                    ⚠ {t("keyDisputedItem", locale)}{" "}
                                    <strong>{disputed.get(i + 1)?.model}</strong>{" "}
                                    {t("keyDisputedInstead", locale)}{" "}
                                    <strong>{disputed.get(i + 1)?.keyed}</strong>
                                </p>
                            )}
                            {unstable.has(i + 1) && (
                                <p className="approval-exam-issue">⚠ {t("keyUnstable", locale)}</p>
                            )}
                            {sourceFlags.get(i + 1) === "source_not_found" && (
                                <p className="approval-exam-issue">
                                    ⚠ {t("sourceNotFoundItem", locale)}
                                </p>
                            )}
                            {sourceFlags.get(i + 1) === "stem_not_in_source" && (
                                <p className="approval-exam-issue">
                                    ⚠ {t("stemNotInSourceItem", locale)}
                                </p>
                            )}
                            {difficultyFlags.has(i + 1) && (
                                <p className="approval-exam-issue">
                                    ⚠ {t("difficultyItem", locale)}{" "}
                                    <strong>{difficultyFlags.get(i + 1)?.target}</strong>{" "}
                                    {t("difficultyReads", locale)}{" "}
                                    <strong>{difficultyFlags.get(i + 1)?.proxy}</strong>
                                </p>
                            )}
                            {answerabilityFlags.get(i + 1)?.evidence === "not_inferable" && (
                                <p className="approval-exam-issue">
                                    ⚠ {t("notInferableItem", locale)}
                                </p>
                            )}
                            {answerabilityFlags.get(i + 1)?.evidence ===
                                "source_answer_disagrees" && (
                                <p className="approval-exam-issue">
                                    ⚠ {t("sourceDisagreesItem", locale)}{" "}
                                    <strong>
                                        {answerabilityFlags.get(i + 1)?.source_choice ?? "?"}
                                    </strong>
                                </p>
                            )}
                            {independentDisputed.has(i + 1) && (
                                <p className="approval-exam-issue">
                                    ⚠ {t("independentDisputedItem", locale)}{" "}
                                    <strong>{independentDisputed.get(i + 1)?.model}</strong>{" "}
                                    {t("keyDisputedInstead", locale)}{" "}
                                    <strong>{independentDisputed.get(i + 1)?.keyed}</strong>
                                </p>
                            )}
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
                            <p className="approval-exam-q-meta">
                                <span className={`approval-exam-type approval-exam-type--${questionTypeClass(qType)}`}>
                                    {questionTypeLabel(qType, locale)}
                                </span>
                                {pts !== null && (
                                    <span className="approval-exam-points tabular">
                                        {pts} {t("points", locale)}
                                    </span>
                                )}
                            </p>
                            {onCorrections && (
                                <label className="approval-exam-key">
                                    <span className="approval-exam-key-label">
                                        {t("correctAnswer", locale)}
                                    </span>
                                    <input
                                        type="text"
                                        className="approval-exam-key-input"
                                        aria-label={`Q${i + 1} ${t("correctAnswer", locale)}`}
                                        value={keyFor(q, i)}
                                        onChange={(e) =>
                                            setKeys((prev) => ({ ...prev, [i]: e.target.value }))
                                        }
                                    />
                                </label>
                            )}
                        </li>
                    );
                })}
            </ol>
            {onCorrections && changed.length > 0 && (
                <div className="approval-corrections">
                    <p className="approval-corrections-head">
                        <strong>{t("correctionsTitle", locale)}</strong>{" "}
                        <span className="tabular">
                            {changed.length} {t("changedCount", locale)}
                        </span>
                    </p>
                    <p className="approval-corrections-hint">{t("examCorrectionsHint", locale)}</p>
                    <div className="approval-corrections-actions">
                        <button
                            type="button"
                            className="shinrai-btn shinrai-btn-primary"
                            onClick={() => onCorrections(buildExamCorrectionPrompt())}
                        >
                            {t("sendCorrections", locale)}
                        </button>
                        <button type="button" className="shinrai-btn" onClick={() => setKeys({})}>
                            {t("resetCorrections", locale)}
                        </button>
                    </div>
                </div>
            )}
            {body.notes && <p className="approval-detail-text">{body.notes}</p>}
        </div>
    );
}

/** Fields already carried by the card's title/summary — showing them again is noise. So are a reply's threading
 *  headers: opaque Message-IDs Core syntax-checks (one id, no space or line break each), which only say where the
 *  reply sits in its thread — never who receives it or what it says. */
const SUPPRESSED_KEYS = new Set(["submission_id", "exam_id", "meeting_id", "task_id", "in_reply_to", "references"]);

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
    expired,
    meta,
    locale,
    onApplyGradeCorrections,
    onCorrections,
}: {
    actionKind: string;
    body?: Record<string, string>;
    bodyUnavailable?: boolean;
    /** The draft's expiry has passed: say that, not that it "could not be verified". */
    expired?: boolean;
    meta?: string;
    locale: Locale;
    onApplyGradeCorrections?: (items: GradeCorrectionItem[]) => void | Promise<void>;
    /** Present only where a page agent can receive corrections (exams). Absent
     *  and no onApplyGradeCorrections → the sheet renders read-only. */
    onCorrections?: (prompt: string) => void;
}) {
    const advisory = parseAdvisoryMeta(meta);

    if (bodyUnavailable || !body) {
        // Only say "unavailable" when the server told us so. A draft that simply
        // carries no body renders nothing rather than an alarming banner.
        return bodyUnavailable ? (
            <Banner tone="warn">⚠ {t(expired ? "draftExpired" : "bodyUnavailable", locale)}</Banner>
        ) : null;
    }
    if (actionKind === "grading_commit") {
        return (
            <Gradesheet
                body={body}
                advisory={advisory}
                locale={locale}
                onApplyGradeCorrections={onApplyGradeCorrections}
                onCorrections={onCorrections}
            />
        );
    }
    if (actionKind === "exam_publish") {
        return (
            <ExamPaper
                body={body}
                advisory={advisory}
                locale={locale}
                onCorrections={onCorrections}
            />
        );
    }
    return <GenericBody body={body} locale={locale} />;
}
