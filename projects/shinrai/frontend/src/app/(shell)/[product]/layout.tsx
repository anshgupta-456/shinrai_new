"use client";

import { useApp } from "@/lib/app-context";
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
        if (!urlProduct) {
            router.replace(productPath("corporate", "assistant"));
            return;
        }
        if (session && session.product !== urlProduct) {
            setSession({ ...session, product: urlProduct });
        }
    }, [urlProduct, session, setSession, router]);

    if (!urlProduct) return null;
    return children;
}
