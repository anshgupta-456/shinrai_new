"use client";

/* INSPECTOR:FILE — temporary developer surface. Remove with ops/remove-inspector.sh.
 *
 * Pipeline orchestration inspector. Answers "which thing in the pipeline is
 * inputting what, and where is it weak" from the Engineering Trace alone.
 *
 * Gated behind NEXT_PUBLIC_SHINRAI_FACTORY_INSPECTOR, default OFF, so this
 * surface is absent from any build that does not deliberately opt in — the same
 * strangler pattern as the HITL and Trace layers. Removal is `ops/remove-inspector.sh`.
 */
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useEffect, useMemo, useState } from "react";

import { PipelineFlow } from "@/components/inspector/PipelineFlow";
import styles from "@/components/inspector/Inspector.module.css";
import { useApp } from "@/lib/app-context";
import { productPath } from "@/lib/product-routes";

function inspectorEnabled(): boolean {
    return process.env.NEXT_PUBLIC_SHINRAI_FACTORY_INSPECTOR === "1";
}

export default function FactoryInspectorPage() {
    const { session, product } = useApp();
    const searchParams = useSearchParams();
    const [jobId, setJobId] = useState("");
    const [submitted, setSubmitted] = useState("");

    const opts = useMemo(
        () => (session ? { token: session.token, product } : null),
        [session, product],
    );

    // Deep-linkable: /factory/inspector?job=<id> is what makes a finding pasteable.
    // Falls back to the last job the sketch page ran, so the common path is zero-typing.
    useEffect(() => {
        const fromUrl = searchParams.get("job");
        const saved = typeof window === "undefined"
            ? null
            : window.localStorage.getItem("shinrai.factory.last_job");
        const initial = fromUrl || saved || "";
        if (initial) {
            setJobId(initial);
            setSubmitted(initial);
        }
    }, [searchParams]);

    if (!inspectorEnabled()) {
        return (
            <div className={styles.page}>
                <div className={styles.card}>
                    <p className={styles.empty}>The Pipeline Inspector is disabled.</p>
                    <p className={styles.hint}>NEXT_PUBLIC_SHINRAI_FACTORY_INSPECTOR=1</p>
                </div>
            </div>
        );
    }

    return (
        <div className={styles.page}>
            <Link className={styles.back} href={productPath(product, "sketch")}>
                ← Back to Sketch
            </Link>

            <section className={styles.card}>
                <form
                    className={styles.jobBar}
                    onSubmit={(e) => {
                        e.preventDefault();
                        setSubmitted(jobId.trim());
                    }}
                >
                    <input
                        className={styles.jobInput}
                        value={jobId}
                        onChange={(e) => setJobId(e.target.value)}
                        placeholder="job id (32 hex chars)"
                        spellCheck={false}
                        aria-label="Job id"
                    />
                    <button className={styles.button} type="submit" disabled={!opts || !jobId.trim()}>
                        Inspect
                    </button>
                </form>
            </section>

            <PipelineFlow opts={opts} jobId={submitted} />
        </div>
    );
}
