"use client";

export type WorkflowRailStep = {
    label: string;
    detail: string;
    state?: "ready" | "waiting" | "attention";
};

export function WorkflowRail({
    title,
    steps,
}: {
    title: string;
    steps: WorkflowRailStep[];
}) {
    return (
        <section aria-label={title} className="shinrai-card px-4 py-3">
            <h2 className="mb-3 text-xs font-medium uppercase tracking-wide text-[var(--color-muted)]">
                {title}
            </h2>
            <ol className="grid gap-2 md:grid-cols-3 xl:grid-cols-5">
                {steps.map((step, i) => (
                    <li key={`${step.label}-${i}`} className="min-w-0 rounded-md border border-[var(--line)] bg-[var(--surface)] p-3">
                        <div className="mb-2 flex items-center gap-2">
                            <span
                                className={`flex h-5 w-5 shrink-0 items-center justify-center rounded-full text-[11px] font-semibold ${
                                    step.state === "attention"
                                        ? "bg-[var(--color-danger)] text-white"
                                        : step.state === "waiting"
                                          ? "bg-[var(--color-gold)] text-[var(--ink)]"
                                          : "bg-[var(--accent)] text-white"
                                }`}
                            >
                                {i + 1}
                            </span>
                            <p className="truncate text-sm font-medium text-[var(--fg)]">{step.label}</p>
                        </div>
                        <p className="line-clamp-2 text-xs leading-snug text-[var(--color-muted)]">
                            {step.detail}
                        </p>
                    </li>
                ))}
            </ol>
        </section>
    );
}
