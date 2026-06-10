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
    /** The verified tenant id (JWT `sub`). Present iff requireAuth passed. */
    userId: string;
}

/** Read the verified tenant from a Response set up by requireAuth. Throws if the
 *  route was wired without requireAuth (programmer error — fail loud, not leak). */
export function tenantOf(res: Response): string {
    const userId = (res.locals as Partial<AuthedLocals>).userId;
    if (typeof userId !== "string" || userId.length === 0) {
        throw new Error("tenantOf called without requireAuth — res.locals.userId is unset");
    }
    return userId;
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
 * requireAuth — verify the HS256 JWT, set `res.locals.userId`, else 401.
 *
 * Fail-closed at every branch: no Authorization header, wrong scheme, bad
 * signature, wrong alg, expired, or a token without a string `sub` all → 401
 * with no leak of which check failed. On success the handler can trust
 * `res.locals.userId` as the verified tenant.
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
    (res.locals as AuthedLocals).userId = sub;
    next();
}
