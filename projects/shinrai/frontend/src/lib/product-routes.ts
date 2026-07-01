import type { Product } from "./i18n";

export const PRODUCT_SLUGS = ["corporate", "education", "factory"] as const;
export type ProductSlug = (typeof PRODUCT_SLUGS)[number];

export function productToSlug(product: Product): ProductSlug {
    if (product === "education") return "education";
    if (product === "factory") return "factory";
    return "corporate";
}

export function slugToProduct(slug: string): Product | null {
    if (slug === "corporate") return "corporate";
    if (slug === "education") return "education";
    if (slug === "factory") return "factory";
    return null;
}

export function productBase(product: Product): string {
    return `/${productToSlug(product)}`;
}

/** Build a product-scoped app path: `/corporate/email`, `/factory/sketch`, … */
export function productPath(product: Product, segment: string): string {
    const seg = segment.replace(/^\//, "");
    return `${productBase(product)}/${seg}`;
}

export function parseProductFromPath(pathname: string): Product | null {
    const m = pathname.match(/^\/(corporate|education|factory)(\/|$)/);
    return m ? slugToProduct(m[1]) : null;
}

export const CORP_ONLY_SEGMENTS = new Set(["email", "calendar", "meetings", "drawings", "quotes"]);
export const EDU_ONLY_SEGMENTS = new Set(["grading", "exams"]);
export const FACTORY_ONLY_SEGMENTS = new Set(["sketch"]);
