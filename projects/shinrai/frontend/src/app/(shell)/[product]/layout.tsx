"use client";

import { useApp } from "@/lib/app-context";
import { switchProduct } from "@/lib/coreClient";
import { productPath, slugToProduct } from "@/lib/product-routes";
import { useParams, useRouter } from "next/navigation";
import { useEffect } from "react";

/** URL is the product SKU boundary: `/corporate/*` vs `/education/*`. */
export default function ProductLayout({ children }: { children: React.ReactNode }) {
    const params = useParams();
    const router = useRouter();
    const { session, setSession } = useApp();
    const urlProduct = slugToProduct(String(params.product ?? ""));

    useEffect(() => {
        let cancelled = false;
        if (!urlProduct) {
            router.replace(productPath("corporate", "assistant"));
            return () => {
                cancelled = true;
            };
        }
        if (session && (session.product !== urlProduct || jwtProduct(session.token) !== urlProduct)) {
            void switchProduct(session.token, urlProduct)
                .then((next) => {
                    if (cancelled) return;
                    setSession({
                        ...session,
                        token: next.token,
                        tenantId: next.tenantId,
                        product: next.product,
                    });
                })
                .catch(() => {
                    if (!cancelled) setSession(null);
                });
        }
        return () => {
            cancelled = true;
        };
    }, [urlProduct, session, setSession, router]);

    if (!urlProduct) return null;
    return children;
}

function jwtProduct(token: string): string | null {
    try {
        const [, payload] = token.split(".");
        if (!payload) return null;
        const json = JSON.parse(atob(payload.replace(/-/g, "+").replace(/_/g, "/"))) as { prd?: unknown };
        return typeof json.prd === "string" ? json.prd : null;
    } catch {
        return null;
    }
}
