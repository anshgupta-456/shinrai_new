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
import {
    currentProduct,
    InvalidProductError,
    LicenseConfigError,
    UnlicensedProductError,
    isProduct,
    type Product,
} from "../lib/product.ts";

/**
 * AuthedRequest — a Request narrowed for handlers mounted behind `requireAuth`.
 * The verified tenant lives on `res.locals.userId`; this alias documents the
 * contract for handlers that pull it. (Express types `res.locals` as `any`, so
 * we expose the narrowed shape via the typed `Locals` interface below.)
 */
export type AuthedRequest = Request;

/** The shape `res.locals` carries once `requireAuth` has run. */
export interface AuthedLocals {
    /** The verified principal. Password auth uses user id; scoped ops uses tenant id. */
    userId: string;
    /**
     * The namespace tenant id. Password auth uses `tid`; scoped ops uses `sub`.
     */
    tenantId: string;
}

export interface PasswordSessionClaims {
    sub: string;
    tid: string;
    prd: Product;
    role: "authenticated";
    email: string;
    auth_version: number;
    /** The account's display name, when it has a real one (the Home greeting uses it). Display only: never read for access. */
    name?: string;
}

export interface VerifiedPasswordSession extends PasswordSessionClaims {
    displayName: string;
}

export type OpsSessionScope =
    | "shinrai:ops:corporate"
    | "shinrai:ops:education"
    | "shinrai:ops:factory";

export interface OpsSessionClaims {
    sub: string;
    scope: OpsSessionScope;
}

// One scope per shipped SKU. A scope is exact and product-bound: it can never
// widen to another product and can never stand in for a password principal.
const OPS_SESSION_PRODUCTS: Record<OpsSessionScope, Product> = {
    "shinrai:ops:corporate": "corporate",
    "shinrai:ops:education": "education",
    "shinrai:ops:factory": "factory",
};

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

/** Map product-resolution failures to the HTTP status ADR-0005 names.
 *  400 malformed header · 403 unlicensed SKU · 500 license env typo.
 *  Returns true when the response was written so callers can stop. */
export function respondProductError(res: Response, err: unknown): boolean {
    if (err instanceof UnlicensedProductError) {
        res.status(403).json({ error: "unlicensed_product", message: err.message });
        return true;
    }
    if (err instanceof LicenseConfigError) {
        res.status(500).json({ error: "license_misconfigured", message: err.message });
        return true;
    }
    if (err instanceof InvalidProductError) {
        res.status(400).json({ error: "invalid_product", message: err.message });
        return true;
    }
    return false;
}

/** Read + validate the product header, mapping fail-closed errors to 4xx/5xx.
 *  A helper so every route reads the product the same way (default-DENY). */
export function productOf(req: Request, res: Response): Product | null {
    try {
        return currentProduct(req);
    } catch (err) {
        if (respondProductError(res, err)) return null;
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

function verifiedPayload(token: string): JwtPayload | null {
    try {
        const decoded = jwt.verify(token, jwtSecret(), { algorithms: ["HS256"] });
        return typeof decoded === "object" && decoded !== null ? decoded as JwtPayload : null;
    } catch {
        return null;
    }
}

function passwordSession(payload: JwtPayload): VerifiedPasswordSession | null {
    const sub = payload.sub;
    const tid = payload.tid;
    const prd = payload.prd;
    const email = payload.email;
    const authVersion = payload.auth_version;
    if (
        typeof sub !== "string" || sub.length === 0 ||
        typeof tid !== "string" || tid.length === 0 ||
        !isProduct(prd) ||
        payload.role !== "authenticated" ||
        typeof email !== "string" || email.length === 0 ||
        !Number.isSafeInteger(authVersion) || Number(authVersion) < 1
    ) {
        return null;
    }

    try {
        const db = getDb();
        const user = db.getUserById(sub);
        if (
            !user ||
            user.password_disabled !== 0 ||
            user.email !== email ||
            user.auth_version !== authVersion ||
            !db.getUserMembership(sub, tid, prd)
        ) {
            return null;
        }
        return {
            sub,
            tid,
            prd,
            role: "authenticated",
            email,
            auth_version: authVersion,
            displayName: user.display_name || user.email,
        };
    } catch {
        return null;
    }
}

function opsSession(payload: JwtPayload): { sub: string; product: Product } | null {
    if (
        typeof payload.sub !== "string" ||
        payload.sub.trim().length === 0 ||
        typeof payload.scope !== "string" ||
        Object.prototype.hasOwnProperty.call(payload, "tid") ||
        Object.prototype.hasOwnProperty.call(payload, "prd") ||
        Object.prototype.hasOwnProperty.call(payload, "email") ||
        Object.prototype.hasOwnProperty.call(payload, "role") ||
        Object.prototype.hasOwnProperty.call(payload, "auth_version")
    ) {
        return null;
    }
    const product = OPS_SESSION_PRODUCTS[payload.scope as OpsSessionScope];
    return product ? { sub: payload.sub, product } : null;
}

/** Verify a password-auth token against the current durable user version and membership. */
export function verifyPasswordSessionToken(token: string): VerifiedPasswordSession | null {
    const payload = verifiedPayload(token);
    return payload ? passwordSession(payload) : null;
}

/**
 * requireAuth — verify the HS256 JWT, set principal + ns tenant, else 401.
 *
 * Password shape: { sub, tid, prd, role, email, auth_version } and every claim
 * is checked against the current user plus exact membership. The only compat
 * shape is an explicitly product-scoped ops token with identity in `sub` and no
 * rich claims. Unscoped or unversioned historical tokens are denied.
 * The principal is the human identity for per-user memory / audit.
 */
export function requireAuth(req: Request, res: Response, next: NextFunction): void {
    const token = bearer(req);
    if (!token) {
        res.status(401).json({ error: "unauthorized", message: "missing bearer token" });
        return;
    }
    const payload = verifiedPayload(token);
    if (!payload) {
        // Any verification failure (signature, expiry, alg, malformed) → deny.
        res.status(401).json({ error: "unauthorized", message: "invalid or expired token" });
        return;
    }
    const sub = payload.sub;
    if (typeof sub !== "string" || sub.trim().length === 0) {
        res.status(401).json({ error: "unauthorized", message: "token missing subject" });
        return;
    }
    const ops = opsSession(payload);
    const session = ops ? null : passwordSession(payload);
    if (!ops && !session) {
        const message = Object.prototype.hasOwnProperty.call(payload, "prd") && !isProduct(payload.prd)
            ? "token has an invalid product claim"
            : "token session is stale or invalid";
        res.status(401).json({ error: "unauthorized", message });
        return;
    }
    const tid = session?.tid ?? ops?.sub ?? sub;
    const tokenProduct = session?.prd ?? ops?.product;
    if (tokenProduct) {
        let requestedProduct: Product;
        try {
            requestedProduct = currentProduct(req);
        } catch (err) {
            if (respondProductError(res, err)) return;
            throw err;
        }
        if (requestedProduct !== tokenProduct) {
            res.status(403).json({
                error: "product_mismatch",
                message: "token product does not match request product",
            });
            return;
        }
    }
    (res.locals as AuthedLocals).userId = sub;
    (res.locals as AuthedLocals).tenantId = tid;
    next();
}

/** Mint a version-bound password token or an exact product-scoped ops token. */
export function mintAuthToken(claims: PasswordSessionClaims | OpsSessionClaims): string {
    const isPasswordClaims =
        typeof (claims as PasswordSessionClaims).tid === "string" &&
        isProduct((claims as PasswordSessionClaims).prd) &&
        (claims as PasswordSessionClaims).role === "authenticated" &&
        typeof (claims as PasswordSessionClaims).email === "string" &&
        Number.isSafeInteger((claims as PasswordSessionClaims).auth_version) &&
        (claims as PasswordSessionClaims).auth_version >= 1;
    const isOpsClaims =
        typeof claims.sub === "string" && claims.sub.trim().length > 0 &&
        Object.prototype.hasOwnProperty.call(OPS_SESSION_PRODUCTS, (claims as OpsSessionClaims).scope);
    if (!isPasswordClaims && !isOpsClaims) {
        throw new Error("refusing to mint an unversioned or unscoped auth token");
    }
    const secret = jwtSecret();
    return jwt.sign(claims, secret, { algorithm: "HS256", expiresIn: "12h" });
}

// ── the meeting-recorder token (the browser extension) ───────────────────────────────────────────────────────────────
// The extension records a Google Meet on the person's own computer and uploads the audio. It is given a token that can do
// that and NOTHING else: its role is "recorder", so `requireAuth` above refuses it everywhere (a password session needs
// role "authenticated", an ops token carries no `tid`), and only `requireRecorder` accepts it. It is bound to the same
// durable user version and membership as a password session, so changing the password or disabling the user ends it.

const RECORDER_PURPOSE = "meet-recorder";
const RECORDER_TTL = "30d";

/** Mint a recorder token from a verified password session. Corporate only: the recorder is a Corporate feature. */
export function mintRecorderToken(session: VerifiedPasswordSession): string {
    if (session.prd !== "corporate") throw new Error("the meeting recorder is a Corporate feature");
    return jwt.sign(
        {
            sub: session.sub,
            tid: session.tid,
            prd: session.prd,
            email: session.email,
            auth_version: session.auth_version,
            role: "recorder",
            purpose: RECORDER_PURPOSE,
        },
        jwtSecret(),
        { algorithm: "HS256", expiresIn: RECORDER_TTL },
    );
}

/** Verify a recorder token against the current user version and membership; null when it is anything else. */
export function verifyRecorderToken(token: string): VerifiedPasswordSession | null {
    const payload = verifiedPayload(token);
    if (!payload || payload.role !== "recorder" || payload.purpose !== RECORDER_PURPOSE) return null;
    // Same durable checks as a password session: reuse them with the role it expects.
    return passwordSession({ ...payload, role: "authenticated" });
}

/** Accept ONLY a recorder token (never a normal session); sets the same locals as requireAuth. */
export function requireRecorder(req: Request, res: Response, next: NextFunction): void {
    const token = bearer(req);
    const session = token ? verifyRecorderToken(token) : null;
    if (!session) {
        res.status(401).json({ error: "unauthorized", message: "a valid recorder token is required" });
        return;
    }
    (res.locals as AuthedLocals).userId = session.sub;
    (res.locals as AuthedLocals).tenantId = session.tid;
    (res.locals as { recorderProduct?: Product }).recorderProduct = session.prd;
    (res.locals as { recorderEmail?: string }).recorderEmail = session.email;
    next();
}

/** The verified password session behind a bearer token (for the route that exchanges it for a recorder token). */
export function sessionOfRequest(req: Request): VerifiedPasswordSession | null {
    const token = bearer(req);
    return token ? verifyPasswordSessionToken(token) : null;
}
