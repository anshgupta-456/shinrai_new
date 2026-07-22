import { isProduct, type Product } from "./i18n";

export const PRODUCT_SLUGS = ["corporate", "education", "factory"] as const;
export type ProductSlug = (typeof PRODUCT_SLUGS)[number];

export function productToSlug(product: Product): ProductSlug {
    if (!isProduct(product)) {
        throw new TypeError("Invalid Core product");
    }
    return product;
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

/** Build a product-scoped Core app path. */
export function productPath(product: Product, segment: string): string {
    const seg = segment.replace(/^\//, "");
    return `${productBase(product)}/${seg}`;
}

export function parseProductFromPath(pathname: string): Product | null {
    const m = pathname.match(/^\/(corporate|education|factory)(\/|$)/);
    return m ? slugToProduct(m[1]) : null;
}

export const CORP_ONLY_SEGMENTS = new Set(["calendar", "meetings"]);
export const EDU_ONLY_SEGMENTS = new Set(["grading", "exams"]);
export const FACTORY_ONLY_SEGMENTS = new Set(["cases", "sketch", "quotes"]);

/** App route segment immediately after `/{product}/`. */
export function pathSegment(pathname: string): string | null {
    const parts = pathname.split("/").filter(Boolean);
    return parts[1] ?? null;
}

/** Which product owns an exclusive segment (`null` = shared or unknown). */
export function ownerProductForSegment(segment: string): Product | null {
    if (EDU_ONLY_SEGMENTS.has(segment)) return "education";
    if (CORP_ONLY_SEGMENTS.has(segment)) return "corporate";
    if (FACTORY_ONLY_SEGMENTS.has(segment)) return "factory";
    return null;
}

/** When the URL product and segment disagree, return the product that should serve it. */
export function redirectProductForPath(product: Product, pathname: string): Product | null {
    const seg = pathSegment(pathname);
    if (!seg) return null;
    const owner = ownerProductForSegment(seg);
    if (owner === null || owner === product) return null;
    return owner;
}
