/**
 * product.ts — the Edu⟂Corp separation discriminant (sacred invariant #3).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * A `Product` is the namespace that walls Corporate off from Education at EVERY
 * layer. It is derived ONLY from the `X-Shinrai-Product` request header via
 * `currentProduct()` — NEVER from a request body or query string (those are
 * attacker-controllable; the header is set by the trusted FE shell per-product).
 *
 * DEFAULT-DENY: anything that is not exactly "corporate" or "education" fails
 * closed. There is no implicit default product — a missing/unknown header is an
 * error, not a fallback to corporate. Fail-closed, never fail-open (#5).
 */

/** The three product namespaces (Corporate · Education · FACTORY). */
export type Product = "corporate" | "education" | "factory";

/** The canonical HTTP header carrying the product namespace. Lowercased because
 *  Node's IncomingHttpHeaders keys are always lowercased. */
export const PRODUCT_HEADER = "x-shinrai-product";

/** The exhaustive allow-list. A Set for O(1) membership; the single source of
 *  truth both `isProduct` and `currentProduct` consult. */
const ALLOWED_PRODUCTS: ReadonlySet<string> = new Set<Product>(["corporate", "education", "factory"]);

/** Thrown when the product header is missing or not one of the two allowed
 *  values. Routes translate this to a 4xx (fail-closed). */
export class InvalidProductError extends Error {
    constructor(received: unknown) {
        super(`invalid or missing ${PRODUCT_HEADER} header: ${JSON.stringify(received)}`);
        this.name = "InvalidProductError";
    }
}

/** Type-guard / narrowing predicate: is `v` one of the allowed products? */
export function isProduct(v: unknown): v is Product {
    return typeof v === "string" && ALLOWED_PRODUCTS.has(v);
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
 * This is the fail-closed sentinel: a caller can never proceed with an
 * unvalidated namespace. NEVER reads `req.body` or `req.query`.
 */
export function currentProduct(req: HasHeaders): Product {
    const raw = req.headers[PRODUCT_HEADER];
    // An array (duplicate header) is ambiguous → deny. Only a single string is valid.
    const value = Array.isArray(raw) ? undefined : raw;
    if (!isProduct(value)) {
        throw new InvalidProductError(raw);
    }
    return value;
}
