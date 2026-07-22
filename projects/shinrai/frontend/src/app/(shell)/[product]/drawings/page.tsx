"use client";

import { useEffect } from "react";
import { useRouter } from "next/navigation";
import { useApp } from "@/lib/app-context";
import { productPath } from "@/lib/product-routes";

/** Legacy route — RFQ hub moved to /factory/cases */
export default function DrawingsRedirectPage() {
    const router = useRouter();
    const { product } = useApp();

    useEffect(() => {
        if (product === "factory") {
            router.replace(productPath("factory", "cases"));
        }
    }, [product, router]);

    return null;
}
