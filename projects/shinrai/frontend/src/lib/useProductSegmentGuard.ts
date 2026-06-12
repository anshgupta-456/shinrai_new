"use client";

import { useEffect } from "react";
import { useParams, useRouter } from "next/navigation";
import type { Product } from "./i18n";
import { productPath, slugToProduct } from "./product-routes";

/** Block cross-SKU routes: corp-only pages under `/education/*` bounce home. */
export function useProductSegmentGuard(required: Product) {
    const params = useParams();
    const router = useRouter();

    useEffect(() => {
        const urlProduct = slugToProduct(String(params.product ?? ""));
        if (urlProduct && urlProduct !== required) {
            router.replace(productPath(urlProduct, "assistant"));
        }
    }, [params.product, required, router]);
}
