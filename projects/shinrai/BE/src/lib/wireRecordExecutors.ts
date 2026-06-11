/**
 * wireRecordExecutors.ts — register grading/exam/minutes executors at BE boot.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 * Always available (records persist into the ns-gated store — no external deps).
 */
import { registerActionExecutor } from "./actionExecutors.ts";
import {
    executeExamPublish,
    executeGradingCommit,
    executeMeetingMinutesWriteback,
} from "./recordExecutors.ts";

let wired = false;

/** Idempotent — safe if called twice. */
export function wireRecordExecutors(): void {
    if (wired) return;
    wired = true;
    registerActionExecutor("grading_commit", executeGradingCommit);
    registerActionExecutor("exam_publish", executeExamPublish);
    registerActionExecutor("meeting_minutes_writeback", executeMeetingMinutesWriteback);
    // eslint-disable-next-line no-console
    console.log("[shinrai-be] record executors registered (grading + exam + minutes)");
}
