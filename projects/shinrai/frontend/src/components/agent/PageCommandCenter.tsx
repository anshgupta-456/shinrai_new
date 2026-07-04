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
        <section aria-label={title} className="page-command-center">
            {items.map((item) => (
                <article
                    key={item.label}
                    className="page-command-card shinrai-card shinrai-card-interactive"
                    data-state={item.state ?? "ready"}
                >
                    <div className="page-command-card-head">
                        <h2 className="page-command-card-label">{item.label}</h2>
                        <span className="page-command-card-dot" aria-hidden="true" />
                    </div>
                    <p className="page-command-card-value">{item.value}</p>
                    <p className="page-command-card-detail">{item.detail}</p>
                </article>
            ))}
        </section>
    );
}
