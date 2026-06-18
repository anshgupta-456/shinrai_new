"use client";

export interface CommandCenterItem {
    label: string;
    value: string;
    detail: string;
    state?: "ready" | "waiting" | "attention";
}

interface PageCommandCenterProps {
    title: string;
    items: CommandCenterItem[];
}

export function PageCommandCenter({ title, items }: PageCommandCenterProps) {
    return (
        <section aria-label={title} className="grid gap-2 md:grid-cols-3">
            {items.map((item) => (
                <article
                    key={item.label}
                    className="shinrai-card min-w-0 px-3.5 py-3"
                    data-state={item.state ?? "ready"}
                >
                    <div className="mb-2 flex items-center justify-between gap-3">
                        <h2 className="truncate text-xs font-medium uppercase tracking-wide text-[var(--color-muted)]">
                            {item.label}
                        </h2>
                        <span
                            className={`h-2 w-2 shrink-0 rounded-full ${
                                item.state === "attention"
                                    ? "bg-[var(--color-danger)]"
                                    : item.state === "waiting"
                                      ? "bg-[var(--color-gold)]"
                                      : "bg-[var(--accent)]"
                            }`}
                            aria-hidden="true"
                        />
                    </div>
                    <p className="truncate font-display text-lg font-semibold text-[var(--fg)]">
                        {item.value}
                    </p>
                    <p className="mt-1 line-clamp-2 text-sm leading-snug text-[var(--color-muted)]">
                        {item.detail}
                    </p>
                </article>
            ))}
        </section>
    );
}
