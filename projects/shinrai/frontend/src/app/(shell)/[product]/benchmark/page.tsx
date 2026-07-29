"use client";

/* INSPECTOR:FILE — temporary developer surface. Remove with ops/remove-inspector.sh.
 *
 * Phase 3 Benchmark Workspace — the engineering dashboard for the corpus.
 * Same strangler flag as the Inspector: NEXT_PUBLIC_SHINRAI_FACTORY_INSPECTOR.
 */
import Link from "next/link";
import { useMemo } from "react";

import { BenchmarkWorkspace } from "@/components/inspector/BenchmarkWorkspace";
import styles from "@/components/inspector/Inspector.module.css";
import { useApp } from "@/lib/app-context";
import { productPath } from "@/lib/product-routes";

function inspectorEnabled(): boolean {
    return process.env.NEXT_PUBLIC_SHINRAI_FACTORY_INSPECTOR === "1";
}

export default function FactoryBenchmarkPage() {
    const { session, product } = useApp();
    const opts = useMemo(
        () => (session ? { token: session.token, product } : null),
        [session, product],
    );

    if (!inspectorEnabled()) {
        return (
            <div className={styles.page}>
                <div className={styles.card}>
                    <p className={styles.empty}>The Benchmark Workspace is disabled.</p>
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
            <BenchmarkWorkspace opts={opts} product={product} />
        </div>
    );
}
