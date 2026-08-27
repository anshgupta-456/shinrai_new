/**
 * product.ts — the Edu⟂Corp separation discriminant (sacred invariant #3).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * A `Product` is the namespace that walls Corporate off from Education at EVERY
 * layer. It is derived ONLY from the `X-Shinrai-Product` request header via
 * `currentProduct()` — NEVER from a request body or query string (those are
 * attacker-controllable; the header is set by the trusted FE shell per-product).
 *
 * DEFAULT-DENY: anything that is not exactly "corporate", "education", or
 * "factory" fails closed. There is no implicit default product — a
 * missing/unknown header is an error, not a fallback to corporate.
 * Fail-closed, never fail-open (#5).
 *
 * SKU LICENSE (ADR-0005 / ARCHITECTURE-PRODUCT-SPLIT step 1): a second,
 * site-level pin. `SHINRAI_ALLOWED_PRODUCTS` is the licensed subset of the
 * three known SKUs. Unset or empty → all three (the workstation). Set to
 * `corporate` → an education header is 403 even though it is a real product.
 * That is the difference between "this name is not a product" (400) and
 * "this site is not licensed for that product" (403). A typo in the env is
 * `LicenseConfigError`, not a silent widen back to all three.
 */

/** The three product namespaces (Corporate · Education · FACTORY). */
export type Product = "corporate" | "education" | "factory";

/** The canonical HTTP header carrying the product namespace. Lowercased because
 *  Node's IncomingHttpHeaders keys are always lowercased. */
export const PRODUCT_HEADER = "x-shinrai-product";

/** Env pin written by SKU-pack `overlay.env`. Unset/empty = every known SKU. */
export const ALLOWED_PRODUCTS_ENV = "SHINRAI_ALLOWED_PRODUCTS";

/** The exhaustive allow-list. A Set for O(1) membership; the single source of
 *  truth both `isProduct` and `currentProduct` consult. */
const ALLOWED_PRODUCTS: ReadonlySet<string> = new Set<Product>(["corporate", "education", "factory"]);

/** Thrown when the product header is missing or not one of the known SKUs.
 *  Routes translate this to 400 (fail-closed). */
export class InvalidProductError extends Error {
    constructor(received: unknown) {
        super(`invalid or missing ${PRODUCT_HEADER} header: ${JSON.stringify(received)}`);
        this.name = "InvalidProductError";
    }
}

/** Thrown when the header names a real SKU this site is not licensed for.
 *  Routes translate this to 403. Distinct from InvalidProductError so a
 *  corporate-only appliance does not look like a malformed request. */
export class UnlicensedProductError extends Error {
    readonly product: Product;
    constructor(product: Product) {
        super(`product ${JSON.stringify(product)} is not licensed on this site`);
        this.name = "UnlicensedProductError";
        this.product = product;
    }
}

/** Thrown when `SHINRAI_ALLOWED_PRODUCTS` is set and contains a token that is
 *  not a known SKU. Fail-closed: a typo must not widen the license. */
export class LicenseConfigError extends Error {
    constructor(detail: string) {
        super(`${ALLOWED_PRODUCTS_ENV} is misconfigured: ${detail}`);
        this.name = "LicenseConfigError";
    }
}

/** Type-guard / narrowing predicate: is `v` one of the allowed products? */
export function isProduct(v: unknown): v is Product {
    return typeof v === "string" && ALLOWED_PRODUCTS.has(v);
}

/**
 * Licensed SKUs for this process. Unset, empty, or whitespace-only env → every
 * known product (dev workstation). A CSV of known names → that subset. Any
 * unknown token → LicenseConfigError (do not skip it, do not fail-open).
 */
export function licensedProducts(): ReadonlySet<Product> {
    const raw = process.env[ALLOWED_PRODUCTS_ENV];
    if (raw === undefined || raw.trim() === "") {
        return ALLOWED_PRODUCTS as ReadonlySet<Product>;
    }
    const tokens = raw.split(",").map((t) => t.trim()).filter((t) => t.length > 0);
    if (tokens.length === 0) {
        return ALLOWED_PRODUCTS as ReadonlySet<Product>;
    }
    const out = new Set<Product>();
    const unknown: string[] = [];
    for (const token of tokens) {
        if (isProduct(token)) out.add(token);
        else unknown.push(token);
    }
    if (unknown.length > 0) {
        throw new LicenseConfigError(`unknown SKU(s) ${JSON.stringify(unknown)}`);
    }
    return out;
}

/** Pin a resolved Product against the site license. Login's body.product path
 *  never hits the header, so it must call this too — otherwise a body-only
 *  login would mint a token for an unlicensed SKU. */
export function requireLicensed(product: Product): Product {
    if (!licensedProducts().has(product)) {
        throw new UnlicensedProductError(product);
    }
    return product;
}

/**
 * The minimal request shape we read — just the headers bag. Keeping this narrow
 * (rather than importing express.Request) means `currentProduct` is trivially
 * unit-testable and has zero express coupling.
 */
interface HasHeaders {
    headers: Record<string, string | string[] | undefined>;
}

/**
 * currentProduct — derive the product namespace from the trusted header ONLY.
 *
 * Reads `X-Shinrai-Product`, validates against the 3 allowed values, and THROWS
 * `InvalidProductError` on anything else (missing, empty, array, unknown value).
 * A known SKU that is not in `SHINRAI_ALLOWED_PRODUCTS` throws
 * `UnlicensedProductError` (403). NEVER reads `req.body` or `req.query`.
 */
export function currentProduct(req: HasHeaders): Product {
    const raw = req.headers[PRODUCT_HEADER];
    // An array (duplicate header) is ambiguous → deny. Only a single string is valid.
    const value = Array.isArray(raw) ? undefined : raw;
    if (!isProduct(value)) {
        throw new InvalidProductError(raw);
    }
    return requireLicensed(value);
}
