"use client";

import type { FactoryToleranceRow } from "@/lib/coreClient";

type Props = {
    rows: FactoryToleranceRow[];
    labels: {
        title: string;
        requested: string;
        resolved: string;
        ok: string;
        fail: string;
    };
};

export function FactoryToleranceTable({ rows, labels }: Props) {
    if (!rows.length) return null;

    return (
        <div className="factory-tolerance">
            <h4 className="factory-tolerance-title">{labels.title}</h4>
            <table className="factory-tolerance-table">
                <thead>
                    <tr>
                        <th scope="col">ID</th>
                        <th scope="col">{labels.requested}</th>
                        <th scope="col">{labels.resolved}</th>
                        <th scope="col" />
                    </tr>
                </thead>
                <tbody>
                    {rows.map((row) => (
                        <tr key={row.id} className={row.ok ? "factory-tolerance-ok" : "factory-tolerance-fail"}>
                            <td>{row.id}</td>
                            <td>{row.requested}</td>
                            <td>{row.resolved ?? "—"}</td>
                            <td>{row.ok ? labels.ok : labels.fail}</td>
                        </tr>
                    ))}
                </tbody>
            </table>
        </div>
    );
}
