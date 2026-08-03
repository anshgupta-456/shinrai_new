/**
 * Desktop agent orchestrator (§16.2) — flag-gated tool loop with budgets + durability.
 * Corpus mode uses planned tool calls (deterministic); no live model required for the gate.
 */
import { armTurn, desktopOrchestratorEnabled, ownerForToolLoop } from "./flag.js";
import { createMintBridge } from "./mintBridge.js";
import { invokeTool, isMintTool } from "./tools.js";
import { WorkflowStore } from "./workflowStore.js";

const DEFAULT_BUDGET = {
  max_tool_calls: 8,
  max_tokens: 4096,
  wall_clock_ms: 60_000,
};

export class DesktopOrchestrator {
  constructor({ catalog, wdk, workspaceId, product = "corporate", env = process.env } = {}) {
    this.env = env;
    this.catalog = catalog;
    this.wdk = wdk;
    this.workspaceId = workspaceId;
    this.product = product;
    this.workflows = new WorkflowStore(catalog, workspaceId);
    this.mintBridge = createMintBridge({ catalog, wdk, workspaceId, product });
  }

  enabled() {
    return desktopOrchestratorEnabled(this.env);
  }

  /**
   * Run a turn. `plan` is a deterministic list of tool calls for corpus/gate.
   * When flag OFF, refuses desktop start (caller should use Hermes oracle).
   */
  runTurn({ message, plan = [], budget = {}, readStore = null, chatId = null } = {}) {
    const owner = ownerForToolLoop(this.env);
    const arm = armTurn(owner);
    if (owner !== "desktop") {
      const err = new Error("desktop orchestrator flag off — use Hermes path");
      err.code = "FLAG_OFF";
      throw err;
    }
    arm.startDesktop();

    const events = [];
    const caps = { ...DEFAULT_BUDGET, ...budget };
    const workflowId = this.workflows.create({
      recipeId: "agent.tool_loop_v1",
      chatId,
      budget: caps,
    });
    this.workflows.setStatus(workflowId, "running");
    events.push({ type: "run_started", workflow_id: workflowId, message });

    const assemble = this.workflows.beginStep(workflowId, "assemble", {
      idempotencyKey: `${workflowId}:assemble`,
      input: { message },
    });
    if (!assemble.skipped) {
      this.workflows.completeStep(workflowId, "assemble", { ok: true });
    }

    let toolCalls = 0;
    for (let i = 0; i < plan.length; i += 1) {
      if (toolCalls >= caps.max_tool_calls) {
        this.workflows.setStatus(workflowId, "paused");
        events.push({ type: "budget_halt", reason: "max_tool_calls" });
        events.push({ type: "run_finished", status: "paused" });
        return { workflowId, events, status: "paused", arm };
      }

      const step = plan[i];
      const stepKey = `tool_${i}_${step.name}`;
      const begun = this.workflows.beginStep(workflowId, stepKey, {
        idempotencyKey: `${workflowId}:${stepKey}`,
        input: step,
      });
      if (begun.skipped) continue;

      events.push({ type: "tool_call", name: step.name, args: step.args || {} });
      toolCalls += 1;

      try {
        const result = invokeTool(step.name, step.args || {}, {
          mintBridge: this.mintBridge,
          readStore,
        });
        events.push({
          type: "tool_result",
          name: step.name,
          ok: result.ok,
          mint: !!result.mint,
        });
        if (result.approval_draft) {
          this.workflows.setStatus(workflowId, "awaiting_approval");
          events.push({
            type: "approval_draft",
            draft_id: result.approval_draft.draft_id,
            action_kind: result.approval_draft.action_kind,
            // never include token
          });
          this.workflows.completeStep(workflowId, stepKey, {
            draft_id: result.approval_draft.draft_id,
          });
          events.push({ type: "assistant_text", kind: "awaiting_approval" });
          events.push({ type: "run_finished", status: "awaiting_approval" });
          return {
            workflowId,
            events,
            status: "awaiting_approval",
            draft_id: result.approval_draft.draft_id,
            arm,
          };
        }
        this.workflows.completeStep(workflowId, stepKey, result.tool_result);
      } catch (err) {
        if (err.code === "PRODUCT_WALL") {
          this.workflows.setStatus(workflowId, "failed");
          events.push({ type: "tool_result", name: step.name, ok: false, mint: isMintTool(step.name) });
          events.push({ type: "run_finished", status: "blocked_product" });
          return { workflowId, events, status: "blocked_product", error: err, arm };
        }
        throw err;
      }
    }

    this.workflows.setStatus(workflowId, "done");
    events.push({ type: "assistant_text", kind: "final" });
    events.push({ type: "run_finished", status: "ok" });
    return { workflowId, events, status: "ok", arm };
  }

  /** Re-present AwaitingApproval after reopen (§16.3). */
  recoverApprovals() {
    const rows = this.workflows.listRecoverable().filter((w) => w.status === "awaiting_approval");
    return rows.map((w) => {
      const steps = this.workflows.steps(w.workflow_id);
      const mintStep = [...steps].reverse().find((s) => s.status === "done" && s.output_json?.includes("draft_id"));
      let draft_id = null;
      if (mintStep) {
        try {
          draft_id = JSON.parse(mintStep.output_json).draft_id;
        } catch {
          draft_id = null;
        }
      }
      return {
        workflow_id: w.workflow_id,
        status: w.status,
        draft_id,
        card: draft_id ? { type: "approval_draft", draft_id, re_presented: true } : null,
      };
    });
  }

  /** Resume a step marked running only if idempotent (§16.3). */
  resumeRunningStep(workflowId, stepKey) {
    const step = this.workflows.getStep(workflowId, stepKey);
    if (!step) return { action: "missing" };
    if (step.status === "done") return { action: "trust_done" };
    if (step.status === "running") {
      if (step.idempotency_key) {
        return { action: "rerun_idempotent", step };
      }
      return { action: "ask_user", step };
    }
    return { action: "noop", step };
  }
}
