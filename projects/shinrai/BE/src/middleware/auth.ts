/**
 * auth.ts — the verified-principal gate (sacred invariants #5 fail-closed,
 * #3 tenant from the principal never a body).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * `requireAuth` verifies an HS256 (Supabase-style) JWT with the shared secret
 * from `SUPABASE_JWT_SECRET` and sets `res.locals.userId = payload.sub` — the
 * tenant identity. The tenant is ALWAYS taken from the cryptographically
 * verified principal, NEVER from a request body/query. Any failure (missing
 * header, malformed token, bad signature, expired, missing `sub`) returns 401
 * and stops the chain — fail-closed, never fail-open.
 */
import type { NextFunction, Request, Response } from "express";
import jwt, { type JwtPayload } from "jsonwebtoken";
import { getDb } from "../db/shinraiDb.ts";
import { currentProduct, InvalidProductError, type Product } from "../lib/product.ts";

/**
 * AuthedRequest — a Request narrowed for handlers mounted behind `requireAuth`.
 * The verified tenant lives on `res.locals.userId`; this alias documents the
 * contract for handlers that pull it. (Express types `res.locals` as `any`, so
 * we expose the narrowed shape via the typed `Locals` interface below.)
 */
export type AuthedRequest = Request;

/** The shape `res.locals` carries once `requireAuth` has run. */
export interface AuthedLocals {
    /**
     * The verified principal (JWT `sub`). For password auth this is the user id
     * (e.g. "demo-user-0001" or the email). For legacy dev-login tokens this may
     * still be the tenant id (compat path).
     */
    userId: string;
    /**
     * The namespace tenant id for this session (JWT `tid` when present, else falls
     * back to `sub` for old dev tokens). All stores open via this value.
     */
    tenantId: string;
}

/** Read the verified namespace tenant id (the value used for all Handle opens). */
export function tenantOf(res: Response): string {
    const loc = res.locals as Partial<AuthedLocals>;
    const tid = loc.tenantId || loc.userId;
    if (typeof tid !== "string" || tid.length === 0) {
        throw new Error("tenantOf called without requireAuth — no tenant id in locals");
    }
    return tid;
}

/** Read the verified principal (human user id) when you need the identity above ns. */
export function principalOf(res: Response): string {
    const uid = (res.locals as Partial<AuthedLocals>).userId;
    if (typeof uid !== "string" || uid.length === 0) {
        throw new Error("principalOf called without requireAuth — res.locals.userId is unset");
    }
    return uid;
}

/** Read + validate the product header, mapping the fail-closed error to a 400.
 *  A helper so every route reads the product the same way (default-DENY). */
export function productOf(req: Request, res: Response): Product | null {
    try {
        return currentProduct(req);
    } catch (err) {
        if (err instanceof InvalidProductError) {
            res.status(400).json({ error: "invalid_product", message: err.message });
            return null;
        }
        throw err;
    }
}

/** The JWT secret, read lazily so a missing secret fails closed at request time
 *  (and so tests/seeds that set it after import still work). */
function jwtSecret(): string {
    const secret = process.env.SUPABASE_JWT_SECRET;
    if (!secret || secret.length === 0) {
        throw new Error("SUPABASE_JWT_SECRET is not set — refusing to verify tokens");
    }
    if (secret.length < 32) {
        throw new Error("SUPABASE_JWT_SECRET must be at least 32 characters");
    }
    return secret;
}

/** Extract the bearer token from the Authorization header, or null. */
function bearer(req: Request): string | null {
    const header = req.headers["authorization"];
    if (typeof header !== "string") return null;
    const [scheme, token] = header.split(" ");
    if (scheme?.toLowerCase() !== "bearer" || !token) return null;
    return token.trim();
}

/**
 * requireAuth — verify the HS256 JWT, set principal + ns tenant, else 401.
 *
 * New shape (password auth): { sub: principal, tid: tenant, prd?: product, ... }
 * Legacy shape (dev-login): { sub: tenantId, ... } — we treat sub as both for compat.
 * The ns tenant (tid or sub) is what all data-plane Handles are opened with.
 * The principal is the human identity for per-user memory / audit.
 */
export function requireAuth(req: Request, res: Response, next: NextFunction): void {
    const token = bearer(req);
    if (!token) {
        res.status(401).json({ error: "unauthorized", message: "missing bearer token" });
        return;
    }
    let payload: JwtPayload;
    try {
        // Pin the algorithm — never accept "none" or an RS/ES token signed by a
        // key we don't control (the classic JWT alg-confusion footgun).
        const decoded = jwt.verify(token, jwtSecret(), { algorithms: ["HS256"] });
        if (typeof decoded !== "object" || decoded === null) {
            throw new Error("token payload is not an object");
        }
        payload = decoded as JwtPayload;
    } catch {
        // Any verification failure (signature, expiry, alg, malformed) → deny.
        res.status(401).json({ error: "unauthorized", message: "invalid or expired token" });
        return;
    }
    const sub = payload.sub;
    if (typeof sub !== "string" || sub.length === 0) {
        res.status(401).json({ error: "unauthorized", message: "token missing subject" });
        return;
    }
    // ── revocation: the token's auth_version must still be the principal's ─────────────
    //
    // Checked per request, against the row, because that is what makes a rotation
    // effective without a deny-list: bumping the counter retires every outstanding token
    // for that principal at once.
    //
    // Scoped to subjects that resolve to a real `users` row. A legacy dev token carries the
    // tenant id as `sub` and matches no principal, so it keeps working — that escape hatch
    // is gated by `SHINRAI_ALLOW_DEV_LOGIN` and documented above. A subject that IS a known
    // principal gets no such latitude: unversioned, stale and forged all fail closed.
    const principal = getDb().getUserById(sub);
    if (principal) {
        const claimed = payload.auth_version;
        if (
            principal.password_disabled ||
            typeof claimed !== "number" ||
            !Number.isInteger(claimed) ||
            claimed !== principal.auth_version
        ) {
            res.status(401).json({ error: "unauthorized", message: "invalid or expired token" });
            return;
        }
    }

    // tid takes precedence for the ns; fallback to sub keeps old dev tokens working.
    const tid = (typeof payload.tid === "string" && payload.tid.length > 0 ? payload.tid : sub) as string;
    const tokenProduct = payload.prd;
    if (typeof tokenProduct === "string" && tokenProduct.length > 0) {
        try {
            const requestedProduct = currentProduct(req);
            if (requestedProduct !== tokenProduct) {
                res.status(403).json({
                    error: "product_mismatch",
                    message: "token product does not match request product",
                });
                return;
            }
        } catch (err) {
            if (!(err instanceof InvalidProductError)) throw err;
            // productOf() maps the invalid/missing product header to a 400 after auth.
        }
    }
    (res.locals as AuthedLocals).userId = sub;
    (res.locals as AuthedLocals).tenantId = tid;
    next();
}

/** Mint a session JWT for either legacy (sub-only) or rich (sub+tid+prd) shapes. */
export function mintAuthToken(claims: Record<string, unknown>): string {
    const secret = jwtSecret();
    return jwt.sign(claims, secret, { algorithm: "HS256", expiresIn: "12h" });
}
