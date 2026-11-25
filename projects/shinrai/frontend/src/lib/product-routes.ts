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

export const CORP_ONLY_SEGMENTS = new Set(["calendar", "meetings", "projects"]);
export const EDU_ONLY_SEGMENTS = new Set(["grading", "exams"]);
export const FACTORY_ONLY_SEGMENTS = new Set(["cases", "drawings", "sketch", "quotes"]);

/** App route segment immediately after `/{product}/`. */
export function pathSegment(pathname: string): string | null {
    const parts = pathname.split("/").filter(Boolean);
    return parts[1] ?? null;
}

/** Which product owns an exclusive segment (`null` = shared or unknown). */
export function ownerProductForSegment(segment: string): Product | null {
    if (FACTORY_ONLY_SEGMENTS.has(segment)) return "factory";
    if (EDU_ONLY_SEGMENTS.has(segment)) return "education";
    // Email exists on both Corporate and Factory — not corp-exclusive for redirects.
    if (segment === "calendar" || segment === "meetings" || segment === "projects") return "corporate";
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

/**
 * Single-SKU bounce. Unset pin leaves the workstation switcher alone.
 * Foreign exclusive pages (calendar on an Education pin) land on the licensed home,
 * not on the unlicensed owner.
 */
export function pinnedShellRedirect(
    urlProduct: Product | null,
    pathname: string,
    pin: Product | null,
): { product: Product; segment: string } | null {
    if (pin === null) return null;
    const seg = pathSegment(pathname) ?? "home";
    const owner = ownerProductForSegment(seg);
    const segment = owner !== null && owner !== pin ? "home" : seg;
    if (!urlProduct || urlProduct !== pin) {
        return { product: pin, segment };
    }
    return null;
}
