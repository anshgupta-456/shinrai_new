/** Sketch copilot — page-scoped job context bus (Sketch page ↔ Control page ↔ Assistant dock). */

export type SketchProvenanceNote = {
    at: string;
    kind: "source_correction" | "operator_addition";
    field: string;
    from: unknown;
    to: unknown;
    instruction: string;
    confirmed: boolean;
};

export type SketchCopilotContext = {
    jobId: string;
    status: string;
    sourceName: string | null;
    specLine: string;
    provenance: SketchProvenanceNote[];
};

export const SKETCH_CONTEXT_EVENT = "shinrai:sketch-context";
export const SKETCH_JOB_UPDATED_EVENT = "shinrai:sketch-job-updated";

let currentContext: SketchCopilotContext | null = null;

export function getSketchCopilotContext(): SketchCopilotContext | null {
    return currentContext;
}

export function publishSketchCopilotContext(ctx: SketchCopilotContext | null): void {
    currentContext = ctx;
    if (typeof window !== "undefined") {
        window.dispatchEvent(new CustomEvent(SKETCH_CONTEXT_EVENT, { detail: ctx }));
    }
}

export function notifySketchJobUpdated(): void {
    if (typeof window !== "undefined") {
        window.dispatchEvent(new CustomEvent(SKETCH_JOB_UPDATED_EVENT));
    }
}

export function buildSketchDockContext(ctx: SketchCopilotContext): string {
    const prov =
        ctx.provenance.length > 0
            ? ctx.provenance
                  .slice(-3)
                  .map((p) => `${p.kind}: ${p.field} ${p.from}→${p.to}`)
                  .join("; ")
            : "none";
    return [
        `Sketch CAD job: ${ctx.jobId} (${ctx.status})`,
        ctx.sourceName ? `Source: ${ctx.sourceName}` : "Source: (upload or sample)",
        ctx.specLine ? `Spec: ${ctx.specLine.slice(0, 400)}` : "",
        `Provenance notes: ${prov}`,
        "Use instruct for dimension changes; confirm additions not on the drawing.",
    ]
        .filter(Boolean)
        .join("\n");
}
