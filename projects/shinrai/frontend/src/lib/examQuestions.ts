/**
 * examQuestions.ts — re-export of the SHARED exam reading rules (D-004).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * The rules used to live here AND in BE/src/lib/examPaper.ts. If they drifted,
 * the card would highlight a correct option the server had flagged as matching
 * no choice, or stay silent about a broken key. They now live once in
 * shared/educationContract.ts; this file remains only so existing imports keep
 * working.
 */
export {
    answerOf,
    choicesOf,
    isCorrectOption,
    parseExamQuestions,
    stemOf,
    type ExamQuestion,
} from "@core-education";
