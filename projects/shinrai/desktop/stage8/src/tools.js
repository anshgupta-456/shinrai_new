/**
 * Deterministic tool stubs for corpus runs (no live LLM).
 * Mint tools go through mintBridge; read tools return fixed text.
 */
import { TOOL_TO_ACTION } from "./mintBridge.js";

export function isMintTool(name) {
  return Object.prototype.hasOwnProperty.call(TOOL_TO_ACTION, name);
}

export function invokeTool(name, args, { mintBridge, readStore } = {}) {
  if (isMintTool(name)) {
    if (!mintBridge) throw new Error("mintBridge required");
    const draft = mintBridge.mint(name, args);
    return {
      ok: true,
      mint: true,
      tool_result: { draft_id: draft.draft_id, action_kind: draft.action_kind },
      approval_draft: draft,
    };
  }
  if (name === "shinrai_brain_search" || name === "shinrai_read_file") {
    const hit = (readStore && readStore[name]) || {
      text: "支払期限は毎月25日です",
      citation: "[1]",
    };
    return { ok: true, mint: false, tool_result: hit };
  }
  const err = new Error(`unknown tool: ${name}`);
  err.code = "UNKNOWN_TOOL";
  throw err;
}
