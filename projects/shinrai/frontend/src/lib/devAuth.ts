export type CoreProduct = "corporate" | "education";

export interface DevOpsClaims {
    sub: string;
    scope: "shinrai:ops:corporate" | "shinrai:ops:education";
}

const DEV_TENANT_BY_PRODUCT: Record<CoreProduct, string> = {
    corporate: "tenant-corp-0001",
    education: "tenant-edu-0001",
};

export function isCoreProduct(value: unknown): value is CoreProduct {
    return value === "corporate" || value === "education";
}

export function devOpsClaims(tenantId: string, product: CoreProduct): DevOpsClaims | null {
    if (DEV_TENANT_BY_PRODUCT[product] !== tenantId) return null;
    return {
        sub: tenantId,
        scope: product === "corporate" ? "shinrai:ops:corporate" : "shinrai:ops:education",
    };
}
