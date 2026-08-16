/**
 * Context engine (§10.1–10.2) — sole owner of the prompt window.
 * Drop ladder is deterministic; assembly order is cache-prefix stable.
 */
import { countTokens } from "./tokens.js";

export const ASSEMBLY_ORDER = Object.freeze([
  "persona",
  "tools",
  "project_instructions",
  "pinned",
  // ── prefix boundary ──
  "summary",
  "history",
  "evidence",
  "query",
]);

const DROP_LADDER = Object.freeze([
  "tools_unused",
  "evidence_low",
  "evidence_beyond_8",
  "history_beyond_6",
  "pinned_bodies",
  "project_downgrade",
  "refuse",
]);

/**
 * @typedef {{ id: string, class: 'required'|'elastic'|'optional', kind: string, text: string, rank?: number, tokens?: number }} Block
 */

export class ContextEngine {
  /**
   * @param {object} opts
   * @param {number} opts.contextWindow
   * @param {number} opts.outputReserve
   * @param {number} [opts.safety]
   */
  constructor({ contextWindow, outputReserve, safety = 64 }) {
    this.contextWindow = contextWindow;
    this.outputReserve = outputReserve;
    this.safety = safety;
  }

  get available() {
    return this.contextWindow - this.outputReserve - this.safety;
  }

  /**
   * Assemble prompt with drop ladder until fit.
   * @param {object} cand
   * @returns {{ blocks: Block[], dropped: object[], prompt: string, tokens: number, refused: boolean, prefixBoundary: number }}
   */
  assemble(cand) {
    const blocks = this.#materialize(cand);
    const dropped = [];
    let refused = false;

    const total = () => blocks.reduce((s, b) => s + (b.tokens || countTokens(b.text)), 0);

    // annotate tokens
    for (const b of blocks) b.tokens = countTokens(b.text);

    let guard = 0;
    while (total() > this.available && guard < 64) {
      guard += 1;
      const step = this.#nextDrop(blocks);
      if (step === "refuse") {
        const req = blocks.filter((b) => b.class === "required");
        const reqTok = req.reduce((s, b) => s + b.tokens, 0);
        if (reqTok > this.available) {
          refused = true;
          dropped.push({ step: "refuse", reason: "required_exceeds_budget", tokens: reqTok });
          break;
        }
        // Exhaust remaining elastic/optional by size until fit
        const victims = blocks
          .filter((b) => b.class !== "required")
          .sort((a, b) => b.tokens - a.tokens);
        if (!victims.length) {
          refused = true;
          dropped.push({ step: "refuse", reason: "still_over_after_ladder" });
          break;
        }
        const v = victims[0];
        const at = blocks.indexOf(v);
        dropped.push({ step: "elastic_exhaust", id: v.id, tokens: v.tokens });
        blocks.splice(at, 1);
        continue;
      }
      const before = blocks.length;
      this.#applyDrop(blocks, step, dropped);
      if (blocks.length === before) {
        // apply was a shrink-in-place; re-check tokens next loop
        for (const b of blocks) b.tokens = countTokens(b.text);
      }
    }

    // Stable assembly order
    const ordered = [...blocks].sort(
      (a, b) => ASSEMBLY_ORDER.indexOf(a.kind) - ASSEMBLY_ORDER.indexOf(b.kind)
    );
    const prefixBoundary = ordered.findIndex((b) =>
      ["summary", "history", "evidence", "query"].includes(b.kind)
    );
    const prompt = ordered.map((b) => b.text).join("\n\n");
    return {
      blocks: ordered,
      dropped,
      prompt,
      tokens: total(),
      refused,
      prefixBoundary: prefixBoundary < 0 ? ordered.length : prefixBoundary,
      available: this.available,
    };
  }

  #materialize(cand) {
    /** @type {Block[]} */
    const out = [];
    const push = (id, cls, kind, text, rank) => {
      if (text == null || text === "") return;
      out.push({ id, class: cls, kind, text: String(text), rank });
    };
    push("persona", "required", "persona", cand.persona);
    push("query", "required", "query", cand.query);
    if (cand.prevAssistant) {
      push("prev_asst", "required", "history", cand.prevAssistant, 0);
    }
    if (cand.tools) push("tools", "optional", "tools", cand.tools);
    if (cand.projectInstructions) {
      push("project", "optional", "project_instructions", cand.projectInstructions);
    }
    if (Array.isArray(cand.pinned)) {
      cand.pinned.forEach((p, i) =>
        push(`pin-${i}`, "elastic", "pinned", typeof p === "string" ? p : p.body || p.title, i)
      );
    }
    if (cand.summary) push("summary", "elastic", "summary", cand.summary);
    if (Array.isArray(cand.history)) {
      cand.history.forEach((t, i) =>
        push(`turn-${i}`, "elastic", "history", t.content || t, i)
      );
    }
    if (Array.isArray(cand.evidence)) {
      cand.evidence.forEach((e, i) =>
        push(
          `ev-${i}`,
          e.verified === false ? "optional" : "elastic",
          "evidence",
          e.text || e,
          e.rank ?? i
        )
      );
    }
    return out;
  }

  #nextDrop(blocks) {
    const tools = blocks.find((b) => b.kind === "tools");
    if (tools) return "tools_unused";
    const lowEv = blocks.filter((b) => b.kind === "evidence" && b.class === "optional");
    if (lowEv.length) return "evidence_low";
    const ev = blocks.filter((b) => b.kind === "evidence").sort((a, b) => (b.rank ?? 0) - (a.rank ?? 0));
    if (ev.length > 8) return "evidence_beyond_8";
    const hist = blocks.filter((b) => b.kind === "history" && b.class === "elastic");
    if (hist.length > 6) return "history_beyond_6";
    const pins = blocks.filter((b) => b.kind === "pinned" && (b.text || "").length > 80);
    if (pins.length) return "pinned_bodies";
    const proj = blocks.find(
      (b) => b.kind === "project_instructions" && (b.text || "").length > 120
    );
    if (proj) return "project_downgrade";
    return "refuse";
  }

  #applyDrop(blocks, step, dropped) {
    if (step === "tools_unused") {
      const i = blocks.findIndex((b) => b.kind === "tools");
      if (i >= 0) {
        dropped.push({ step, id: blocks[i].id, tokens: blocks[i].tokens });
        blocks.splice(i, 1);
      }
      return;
    }
    if (step === "evidence_low") {
      for (let i = blocks.length - 1; i >= 0; i -= 1) {
        if (blocks[i].kind === "evidence" && blocks[i].class === "optional") {
          dropped.push({ step, id: blocks[i].id, tokens: blocks[i].tokens });
          blocks.splice(i, 1);
        }
      }
      return;
    }
    if (step === "evidence_beyond_8") {
      const ev = blocks
        .map((b, idx) => ({ b, idx }))
        .filter((x) => x.b.kind === "evidence")
        .sort((a, b) => (a.b.rank ?? 0) - (b.b.rank ?? 0)); // lowest rank first to drop
      while (blocks.filter((b) => b.kind === "evidence").length > 8 && ev.length) {
        const victim = ev.shift();
        const at = blocks.indexOf(victim.b);
        if (at >= 0) {
          dropped.push({ step, id: victim.b.id, tokens: victim.b.tokens });
          blocks.splice(at, 1);
        }
      }
      return;
    }
    if (step === "history_beyond_6") {
      const hist = blocks
        .map((b, idx) => ({ b, idx }))
        .filter((x) => x.b.kind === "history" && x.b.class === "elastic");
      // oldest first = lowest rank / earliest id
      hist.sort((a, b) => (a.b.rank ?? 0) - (b.b.rank ?? 0));
      while (blocks.filter((b) => b.kind === "history" && b.class === "elastic").length > 6) {
        const victim = hist.shift();
        if (!victim) break;
        const at = blocks.indexOf(victim.b);
        if (at >= 0) {
          dropped.push({ step, id: victim.b.id, tokens: victim.b.tokens });
          blocks.splice(at, 1);
        }
      }
      return;
    }
    if (step === "pinned_bodies") {
      for (const b of blocks) {
        if (b.kind === "pinned" && b.text.length > 80) {
          const before = b.tokens;
          b.text = b.text.slice(0, 60) + "…";
          b.tokens = countTokens(b.text);
          dropped.push({ step, id: b.id, tokens_saved: before - b.tokens });
        }
      }
      return;
    }
    if (step === "project_downgrade") {
      const b = blocks.find((x) => x.kind === "project_instructions");
      if (b) {
        const before = b.tokens;
        b.text = b.text.split(/\n/)[0].slice(0, 120);
        b.tokens = countTokens(b.text);
        dropped.push({ step, id: b.id, tokens_saved: before - b.tokens });
      }
    }
  }
}
