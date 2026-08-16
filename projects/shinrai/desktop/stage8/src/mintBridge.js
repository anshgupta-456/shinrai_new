/**
 * Mint tools → Stage 7 MoatRuntime. UI surface gets draft_id only (never token).
 */
import { MoatRuntime } from "../../stage7/src/moatRuntime.js";

/** Product allowlists — Edu cannot mint corporate email/calendar. */
export const PRODUCT_MINT_ALLOW = {
  corporate: new Set([
    "email_send_reply_draft",
    "email_send_new_draft",
    "calendar_create_event",
    "calendar_update_event",
    "task_create",
    "task_update",
    "meeting_minutes_writeback",
    "vault_put",
  ]),
  education: new Set(["vault_put", "grading_commit", "exam_publish", "task_create", "task_update"]),
};

export const TOOL_TO_ACTION = {
  shinrai_send_email: "email_send_new_draft",
  shinrai_reply_email: "email_send_reply_draft",
  shinrai_create_event: "calendar_create_event",
  shinrai_update_event: "calendar_update_event",
  shinrai_vault_put: "vault_put",
  shinrai_grading_commit: "grading_commit",
  shinrai_exam_publish: "exam_publish",
  shinrai_task_create: "task_create",
  shinrai_task_update: "task_update",
  shinrai_meeting_minutes_writeback: "meeting_minutes_writeback",
};

export function createMintBridge({ catalog, wdk, workspaceId, product }) {
  const moat = new MoatRuntime({ catalog, wdk, workspaceId, product });
  return {
    moat,
    mint(toolName, args) {
      const action_kind = TOOL_TO_ACTION[toolName];
      if (!action_kind) {
        const err = new Error(`not a mint tool: ${toolName}`);
        err.code = "NOT_MINT";
        throw err;
      }
      const allow = PRODUCT_MINT_ALLOW[product] || new Set();
      if (!allow.has(action_kind)) {
        const err = new Error(`product ${product} cannot mint ${action_kind}`);
        err.code = "PRODUCT_WALL";
        throw err;
      }
      const payload = payloadFor(action_kind, args);
      const draft = moat.mint({ action_kind, payload });
      // UI / transcript surface — draft_id only
      return {
        type: "approval_draft",
        draft_id: draft.draft_id,
        action_kind,
        status: "pending",
      };
    },
  };
}

function payloadFor(action_kind, args) {
  switch (action_kind) {
    case "email_send_new_draft":
    case "email_send_reply_draft":
      return {
        to: String(args.to || ""),
        subject: String(args.subject || ""),
        body: String(args.body || ""),
      };
    case "calendar_create_event":
    case "calendar_update_event":
      return {
        title: String(args.title || ""),
        start: String(args.start || ""),
        end: String(args.end || args.start || ""),
      };
    case "vault_put":
      return {
        key: String(args.key || ""),
        value: String(args.value || ""),
        dual_write: args.dual_write === true,
      };
    case "grading_commit":
      return {
        student_id: String(args.student_id || ""),
        score: String(args.score || ""),
      };
    case "exam_publish":
      return { exam_id: String(args.exam_id || "") };
    case "task_create":
    case "task_update":
      return { title: String(args.title || ""), body: String(args.body || "") };
    case "meeting_minutes_writeback":
      return { meeting_id: String(args.meeting_id || ""), body: String(args.body || "") };
    default:
      return {};
  }
}
