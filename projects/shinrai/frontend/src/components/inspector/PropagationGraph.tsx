"use client";

/* INSPECTOR:FILE — temporary developer surface. Remove with ops/remove-inspector.sh.
 *
 * The interactive failure-propagation graph (ADR-0009 §3).
 *
 * Laid out as ranked columns: conditions flow left to right in causal order,
 * exactly as the kernel ranked them. That ranking is what makes the graph acyclic,
 * so using it for layout means the picture cannot imply a causality the analysis
 * does not assert.
 *
 * Interaction is the point. Selecting a node dims everything not on its causal
 * path and reveals, for each surviving edge, WHY propagation occurred — the
 * mechanism, its evidence and its confidence. An arrow with no stated mechanism is
 * a correlation drawn as a cause, which is the failure this whole subsystem
 * replaces, so the mechanism is never behind a second click.
 *
 * Pure SVG, no layout library: the graph is at most a dozen nodes and a
 * dependency would be more code than the layout.
 */
import { useMemo, useState } from "react";

import type { PropagationEdge, PropagationGraph as Graph, PropagationNode } from "./reviewClient";
import styles from "./Inspector.module.css";

const NODE_W = 148;
const NODE_H = 46;
const GAP_X = 62;
const GAP_Y = 16;
const PAD = 12;

type Placed = PropagationNode & { x: number; y: number; column: number };

const SEVERITY_CLASS: Record<string, string> = {
    critical: styles.propCritical,
    major: styles.propMajor,
    advisory: styles.propAdvisory,
    info: styles.propInfo,
};

/** Column = longest distance from any source, so an effect is never drawn left of its cause. */
function columnsOf(graph: Graph): Map<string, number> {
    const incoming = new Map<string, PropagationEdge[]>();
    for (const e of graph.edges) {
        incoming.set(e.target, [...(incoming.get(e.target) ?? []), e]);
    }
    const depth = new Map<string, number>();
    // The kernel emits nodes in rank order and the graph is acyclic by
    // construction, so one forward pass is sufficient.
    for (const node of graph.nodes) {
        const parents = incoming.get(node.id) ?? [];
        const best = parents.reduce(
            (acc, e) => Math.max(acc, (depth.get(e.source) ?? 0) + 1),
            0,
        );
        depth.set(node.id, best);
    }
    return depth;
}

function layout(graph: Graph): { nodes: Placed[]; width: number; height: number } {
    const columns = columnsOf(graph);
    const buckets = new Map<number, PropagationNode[]>();
    for (const node of graph.nodes) {
        const c = columns.get(node.id) ?? 0;
        buckets.set(c, [...(buckets.get(c) ?? []), node]);
    }

    const nodes: Placed[] = [];
    let maxRows = 0;
    for (const [column, members] of [...buckets.entries()].sort((a, b) => a[0] - b[0])) {
        maxRows = Math.max(maxRows, members.length);
        members.forEach((node, row) => {
            nodes.push({
                ...node,
                column,
                x: PAD + column * (NODE_W + GAP_X),
                y: PAD + row * (NODE_H + GAP_Y),
            });
        });
    }
    const columnCount = buckets.size || 1;
    return {
        nodes,
        width: PAD * 2 + columnCount * NODE_W + (columnCount - 1) * GAP_X,
        height: PAD * 2 + maxRows * NODE_H + Math.max(0, maxRows - 1) * GAP_Y,
    };
}

/** Every node reachable from `id`, plus everything that reaches it. */
function causalPath(graph: Graph, id: string): Set<string> {
    const forward = new Set<string>([id]);
    let grew = true;
    while (grew) {
        grew = false;
        for (const e of graph.edges) {
            if (forward.has(e.source) && !forward.has(e.target)) {
                forward.add(e.target);
                grew = true;
            }
        }
    }
    const back = new Set<string>([id]);
    grew = true;
    while (grew) {
        grew = false;
        for (const e of graph.edges) {
            if (back.has(e.target) && !back.has(e.source)) {
                back.add(e.source);
                grew = true;
            }
        }
    }
    return new Set([...forward, ...back]);
}

function edgePath(from: Placed, to: Placed): string {
    const x1 = from.x + NODE_W;
    const y1 = from.y + NODE_H / 2;
    const x2 = to.x;
    const y2 = to.y + NODE_H / 2;
    const mid = x1 + (x2 - x1) / 2;
    return `M ${x1} ${y1} C ${mid} ${y1}, ${mid} ${y2}, ${x2} ${y2}`;
}

export function PropagationGraphView({ graph }: { graph: Graph }) {
    const [selected, setSelected] = useState<string | null>(null);
    const { nodes, width, height } = useMemo(() => layout(graph), [graph]);
    const byId = useMemo(() => new Map(nodes.map((n) => [n.id, n])), [nodes]);
    const path = useMemo(
        () => (selected ? causalPath(graph, selected) : null),
        [graph, selected],
    );

    if (!graph.nodes.length) {
        return (
            <p className={styles.panelBody}>
                <span className={styles.muted}>
                    No failure propagated in this run — no condition in the record explains a
                    downstream engineering failure.
                </span>
            </p>
        );
    }

    const visibleEdges = graph.edges.filter(
        (e) => !path || (path.has(e.source) && path.has(e.target)),
    );

    return (
        <div className={styles.panelBody}>
            <div className={styles.propChain}>
                {graph.primary_chain.map((id, i) => (
                    <span key={id} className={styles.propChainStep}>
                        {byId.get(id)?.label_en ?? id}
                        {i < graph.primary_chain.length - 1 && (
                            <span className={styles.propChainArrow}>↓</span>
                        )}
                    </span>
                ))}
            </div>

            <div className={styles.propScroll}>
                <svg
                    width={width}
                    height={height}
                    viewBox={`0 0 ${width} ${height}`}
                    role="img"
                    aria-label="Failure propagation graph"
                    className={styles.propSvg}
                >
                    <defs>
                        <marker
                            id="prop-arrow" viewBox="0 0 8 8" refX="7" refY="4"
                            markerWidth="7" markerHeight="7" orient="auto-start-reverse"
                        >
                            <path d="M 0 0 L 8 4 L 0 8 z" fill="currentColor" />
                        </marker>
                    </defs>

                    {graph.edges.map((edge) => {
                        const from = byId.get(edge.source);
                        const to = byId.get(edge.target);
                        if (!from || !to) return null;
                        const dimmed = !visibleEdges.includes(edge);
                        return (
                            <path
                                key={`${edge.source}->${edge.target}`}
                                d={edgePath(from, to)}
                                className={`${styles.propEdge} ${dimmed ? styles.propDim : ""}`}
                                markerEnd="url(#prop-arrow)"
                                strokeWidth={0.8 + edge.confidence * 1.8}
                            >
                                <title>{`${edge.mechanism_en} (confidence ${edge.confidence.toFixed(2)})`}</title>
                            </path>
                        );
                    })}

                    {nodes.map((node) => {
                        const dimmed = path !== null && !path.has(node.id);
                        const active = selected === node.id;
                        return (
                            <g
                                key={node.id}
                                transform={`translate(${node.x} ${node.y})`}
                                className={`${styles.propNode} ${SEVERITY_CLASS[node.severity] ?? ""} ${dimmed ? styles.propDim : ""} ${active ? styles.propActive : ""}`}
                                onClick={() => setSelected(active ? null : node.id)}
                                role="button"
                                tabIndex={0}
                                onKeyDown={(e) => {
                                    if (e.key === "Enter" || e.key === " ") {
                                        e.preventDefault();
                                        setSelected(active ? null : node.id);
                                    }
                                }}
                            >
                                <rect width={NODE_W} height={NODE_H} rx={6} />
                                <text x={8} y={18} className={styles.propLabel}>
                                    {node.label_en}
                                </text>
                                <text x={8} y={34} className={styles.propMeta}>
                                    {node.is_source ? "origin · " : ""}
                                    {(node.confidence * 100).toFixed(0)}%
                                    {node.owner ? ` · ${node.owner.replace(/_/gu, " ")}` : ""}
                                </text>
                            </g>
                        );
                    })}
                </svg>
            </div>

            <p className={styles.note}>
                {selected
                    ? "Showing the causal path through the selected condition. Select it again to see the whole graph."
                    : "Select a condition to isolate its causal path. Line weight is the confidence that propagation occurred."}
            </p>

            <div className={styles.propMechanisms}>
                {visibleEdges.map((edge) => (
                    <div key={`${edge.source}->${edge.target}`} className={styles.propMechanism}>
                        <div className={styles.propMechanismHead}>
                            <span className={styles.mono}>
                                {byId.get(edge.source)?.label_en ?? edge.source}
                                {" → "}
                                {byId.get(edge.target)?.label_en ?? edge.target}
                            </span>
                            <span className={styles.propConfidence}>
                                {(edge.confidence * 100).toFixed(0)}%
                            </span>
                        </div>
                        <p className={styles.propMechanismText}>{edge.mechanism_en}</p>
                        {edge.evidence.length > 0 && (
                            <div className={styles.chips}>
                                {edge.evidence.slice(0, 4).map((ref, i) => (
                                    <span key={`${ref.kind}-${ref.ref}-${i}`} className={styles.chip}>
                                        {ref.ref}
                                        {ref.detail_en && <span className={styles.chipFrom}>{ref.detail_en}</span>}
                                    </span>
                                ))}
                            </div>
                        )}
                    </div>
                ))}
            </div>
        </div>
    );
}
