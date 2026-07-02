"use client";

import { useParams } from "next/navigation";
import type { Product } from "./i18n";
import { slugToProduct } from "./product-routes";

/** Returns true when the URL product does not match the required SKU.
 *  Pages should render an "unavailable" state instead of their normal content. */
export function useProductSegmentGuard(required: Product | readonly Product[]): boolean {
    const params = useParams();
    const urlProduct = slugToProduct(String(params.product ?? ""));
    if (!urlProduct) return false;
    const allowed = Array.isArray(required) ? required : [required];
    return !allowed.includes(urlProduct);
}
