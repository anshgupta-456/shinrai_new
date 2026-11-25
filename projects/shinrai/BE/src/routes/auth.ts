/**
 * routes/auth.ts — password login for the Core products.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * This is Phase A of GA auth: a real email+password gate. The moat, ns walls,
 * and every store remain unchanged — the only thing that changed is *how* a principal
 * proves they are allowed to act as a particular (tenant, product) pair.
 *
 * Sacred invariants preserved:
 * - Tenant (ns) always comes from the verified JWT (password `tid` or scoped ops `sub`),
 *   never from the request body after login.
 * - Product is still carried by the X-Shinrai-Product header on every call and
 *   validated the same way.
 * - Edu⟂Corp separation is structural in the Handle + user_tenants rows.
 * - Fail-closed on every bad credential, missing membership, or bad product.
 *
 * Flow:
 *   POST /auth/login  { email, password, product } → 200 { token, tenantId, product }
 *   POST /auth/signup → 410 fixed retirement response until invite/email verification exists
 *
 * The minted token is rich: { sub, tid, prd, role, exp, ... }
 * Rich tokens are version-bound and membership-checked. Separately scoped ops
 * tokens cannot call switch-product or represent a password-auth user.
 *
 * After GA OIDC/SAML the same shape JWT will be issued by the IdP adapter.
 */

import { Router, type Request, type Response } from "express";
import { getDb } from "../db/shinraiDb.ts";
import { currentProduct, InvalidProductError, isProduct, requireLicensed, type Product } from "../lib/product.ts";
import {
    mintAuthToken,
    requireAuth,
    respondProductError,
    tenantOf,
    verifyPasswordSessionToken,
} from "../middleware/auth.ts";

/**
 * Dependency-free fixed-window rate limiter for the credential endpoint.
 * On-prem single-node deployment → in-process Map is sufficient (no Redis).
 * Keyed by client IP; fail-open only on a missing IP (never blocks legit users),
 * fail-closed on the count. Protects the password-login endpoint from spray.
 */
const RL_WINDOW_MS = 60_000;
const RL_MAX = 10;
const rlHits = new Map<string, { count: number; resetAt: number }>();

/**
 * Login attempts per minute from one TCP peer, whatever headers it sends: SHINRAI_LOGIN_SOCKET_LIMIT, default 60. Read when used.
 * The per-client limit above keys on `cf-connecting-ip` / `x-forwarded-for`, which a direct caller can set to anything — a fresh fake
 * address per attempt made the 10-a-minute limit meaningless. The TCP peer cannot be faked, so it gets its own, higher ceiling
 * (behind a proxy every client shares the proxy's address, hence higher than 10).
 */
export function loginSocketLimit(env: NodeJS.ProcessEnv = process.env): number {
    const n = Math.floor(Number(env.SHINRAI_LOGIN_SOCKET_LIMIT));
    return Number.isFinite(n) && n > 0 ? n : 60;
}

function hitWindow(key: string, max: number, now: number): { over: boolean; retryAfterS: number } {
    const rec = rlHits.get(key);
    if (!rec || now > rec.resetAt) {
        rlHits.set(key, { count: 1, resetAt: now + RL_WINDOW_MS });
        if (rlHits.size > 10_000) {
            for (const [k, v] of rlHits) if (now > v.resetAt) rlHits.delete(k);
        }
        return { over: false, retryAfterS: 0 };
    }
    rec.count += 1;
    return rec.count > max ? { over: true, retryAfterS: Math.ceil((rec.resetAt - now) / 1000) } : { over: false, retryAfterS: 0 };
}

/** Test seam: forget every counted attempt. */
export function resetLoginRateLimits(): void {
    rlHits.clear();
    failedByAccount.clear();
    knownAddresses.clear();
}

/**
 * Failed logins per ACCOUNT: SHINRAI_LOGIN_ACCOUNT_FAILURES in SHINRAI_LOGIN_ACCOUNT_WINDOW_S, default 10 in 900 s. The limits above
 * key on the client, so a spray from many addresses at one mailbox is not slowed by them. Only FAILURES count and a success clears
 * the count, so a person with the right password is not locked out by their own typing, only by someone else's guessing.
 */
const failedByAccount = new Map<string, { count: number; resetAt: number }>();

export function accountFailureLimit(env: NodeJS.ProcessEnv = process.env): { max: number; windowMs: number } {
    const max = Math.floor(Number(env.SHINRAI_LOGIN_ACCOUNT_FAILURES));
    const win = Math.floor(Number(env.SHINRAI_LOGIN_ACCOUNT_WINDOW_S));
    return { max: Number.isFinite(max) && max > 0 ? max : 10, windowMs: (Number.isFinite(win) && win > 0 ? win : 900) * 1000 };
}

/** Seconds left on this account's lockout; 0 when it is not locked. */
function accountLockedFor(email: string, now: number): number {
    const rec = failedByAccount.get(email);
    if (!rec || now > rec.resetAt) return 0;
    return rec.count >= accountFailureLimit().max ? Math.ceil((rec.resetAt - now) / 1000) : 0;
}

function noteAccountFailure(email: string, now: number): void {
    const rec = failedByAccount.get(email);
    if (!rec || now > rec.resetAt) {
        failedByAccount.set(email, { count: 1, resetAt: now + accountFailureLimit().windowMs });
        if (failedByAccount.size > 10_000) {
            for (const [k, v] of failedByAccount) if (now > v.resetAt) failedByAccount.delete(k);
        }
    } else {
        rec.count += 1;
    }
}

function clientIpOf(req: Request): string {
    const cf = req.header("cf-connecting-ip");
    const fwd = req.header("x-forwarded-for")?.split(",")[0]?.trim();
    return (cf || fwd || req.ip || req.socket.remoteAddress || "unknown").toString();
}

/**
 * Addresses an account has signed in from successfully (the last few). A locked account still lets these through to the password
 * check, so someone who only knows an email cannot lock the owner out of their usual place; a guesser from anywhere else stays locked.
 */
const knownAddresses = new Map<string, string[]>();
const KNOWN_ADDRESSES_MAX = 5;

function noteKnownAddress(email: string, ip: string): void {
    const list = (knownAddresses.get(email) ?? []).filter((a) => a !== ip);
    list.push(ip);
    knownAddresses.set(email, list.slice(-KNOWN_ADDRESSES_MAX));
    if (knownAddresses.size > 10_000) knownAddresses.delete(knownAddresses.keys().next().value as string);
}

function rateLimited(req: Request, res: Response): boolean {
    const ip = clientIpOf(req);
    const peer = `socket:${req.socket.remoteAddress ?? "unknown"}`;
    const now = Date.now();
    const byClient = hitWindow(ip, RL_MAX, now);
    const byPeer = hitWindow(peer, loginSocketLimit(), now);
    if (byClient.over || byPeer.over) {
        res.setHeader("Retry-After", String(Math.max(byClient.retryAfterS, byPeer.retryAfterS)));
        res.status(429).json({ error: "rate_limited", message: "too many attempts, try again shortly" });
        return true;
    }
    return false;
}

const SIGNUP_RETIRED_RESPONSE = Object.freeze({
    error: "signup_unavailable",
    message: "public account creation is unavailable",
});

function requestedProduct(req: Request, bodyProduct: unknown): Product {
    const bodySupplied = bodyProduct !== undefined;
    const headerSupplied = Object.prototype.hasOwnProperty.call(req.headers, "x-shinrai-product");

    if (bodySupplied && !isProduct(bodyProduct)) {
        throw new InvalidProductError(bodyProduct);
    }
    if (headerSupplied) {
        const headerProduct = currentProduct(req);
        if (bodySupplied && headerProduct !== bodyProduct) {
            throw new InvalidProductError({ body: bodyProduct, header: req.headers["x-shinrai-product"] });
        }
        return headerProduct;
    }
    if (bodySupplied) return requireLicensed(bodyProduct);
    return currentProduct(req);
}

/** A display name worth greeting by: set, not merely the email, and short enough to be a name. Empty otherwise. */
export function realDisplayName(displayName: string | null | undefined, email: string): string {
    const n = (displayName ?? "").trim();
    if (n === "" || n.toLowerCase() === email.trim().toLowerCase() || n.length > 80) return "";
    return n;
}

export function authRouter(): Router {
    const router = Router();

    /** Resolve the requested product to an existing membership. */
    function resolveMembership(email: string, product: Product): { userId: string; tenantId: string; product: Product } | null {
        const h = getDb();
        const user = h.getUserByEmail(email);
        if (!user) return null;
        const memberships = h.listUserMemberships(user.user_id);
        const match = memberships.find((m) => m.product === product);
        if (!match) return null;
        return { userId: user.user_id, tenantId: match.tenant_id, product };
    }

    // GET /auth/session — authoritative binding for protected operator-token
    // files. General route auth runs first for product separation, then this
    // endpoint additionally requires the current password-auth operator. A
    // product-scoped ops token can never represent this human principal.
    router.get(
        "/session",
        (_req, res, next) => {
            res.setHeader("Cache-Control", "no-store");
            next();
        },
        requireAuth,
        (req, res) => {
            const raw = req.headers.authorization;
            const identity = raw?.startsWith("Bearer ") ? verifyPasswordSessionToken(raw.slice(7)) : null;
            const activeOperator = getDb().getActiveOperator();
            if (
                !identity ||
                !activeOperator ||
                identity.sub !== activeOperator.user_id ||
                identity.email !== activeOperator.email
            ) {
                res.status(403).json({
                    error: "operator_session_required",
                    message: "the current password-auth operator session is required",
                });
                return;
            }
            res.json({
                ok: true,
                principalId: identity.sub,
                operatorEmail: identity.email,
                tenantId: tenantOf(res),
                product: currentProduct(req),
            });
        },
    );

    // GET /auth/factory/session — a narrow bridge for the standalone Factory
    // gateway. Factory intentionally has no Core product namespace or data
    // plane, so this validates the rich password session directly instead of
    // accepting a caller-controlled product header. Only the active operator
    // may cross this boundary; scoped ops tokens are rejected by the password
    // session verifier.
    router.get("/factory/session", (req, res) => {
        res.setHeader("Cache-Control", "no-store");
        const raw = req.headers.authorization;
        const identity = raw?.startsWith("Bearer ") ? verifyPasswordSessionToken(raw.slice(7)) : null;
        const activeOperator = getDb().getActiveOperator();
        if (
            !identity ||
            !activeOperator ||
            identity.sub !== activeOperator.user_id ||
            identity.email !== activeOperator.email
        ) {
            res.status(401).json({ error: "factory_operator_session_required" });
            return;
        }
        res.json({
            ok: true,
            principalId: identity.sub,
            operatorEmail: identity.email,
        });
    });

    // POST /auth/login — the primary path for the new landing page.
    router.post("/login", (req, res) => {
        res.setHeader("Cache-Control", "no-store");
        if (rateLimited(req, res)) return;
        const body = (req.body || {}) as { email?: string; password?: string; product?: string };
        let product: Product;
        try {
            product = requestedProduct(req, body.product);
        } catch (e) {
            if (respondProductError(res, e)) return;
            throw e;
        }
        // A non-string email/password (an object, an array) must be a plain 400, never a thrown 500.
        const email = (typeof body.email === "string" ? body.email : "").trim().toLowerCase();
        const password = typeof body.password === "string" ? body.password : "";
        if (!email || !password) {
            res.status(400).json({ error: "bad_request", message: "email and password required" });
            return;
        }
        // bcrypt reads at most 72 bytes; an enormous "password" is only a way to burn CPU.
        if (email.length > 254 || password.length > 1024) {
            res.status(400).json({ error: "bad_request", message: "email or password too long" });
            return;
        }
        const now = Date.now();
        const lockedFor = accountLockedFor(email, now);
        if (lockedFor > 0 && !(knownAddresses.get(email) ?? []).includes(clientIpOf(req))) {
            res.setHeader("Retry-After", String(lockedFor));
            res.status(429).json({ error: "rate_limited", message: "too many failed attempts, try again later" });
            return;
        }
        const db = getDb();
        const user = db.verifyUserPassword(email, password);
        if (!user) {
            noteAccountFailure(email, now);
            // Generic — never distinguish unknown user from wrong password from retired.
            res.status(401).json({ error: "invalid_credentials" });
            return;
        }

        failedByAccount.delete(email);
        noteKnownAddress(email, clientIpOf(req));
        const membership = db.listUserMemberships(user.user_id).find((m) => m.product === product);
        if (!membership) {
            res.status(403).json({ error: "no_membership" });
            return;
        }

        // The session is bound to the principal's CURRENT auth_version, so rotating
        // the operator password (or disabling the principal) retires this token.
        const token = mintAuthToken({
            sub: user.user_id,
            tid: membership.tenant_id,
            prd: product,
            role: "authenticated",
            email: user.email,
            auth_version: user.auth_version,
            ...(realDisplayName(user.display_name, user.email) ? { name: realDisplayName(user.display_name, user.email) } : {}),
        });

        res.json({
            ok: true,
            token,
            tenantId: membership.tenant_id,
            product,
            displayName: user.display_name || user.email,
        });
    });

    // Public self-signup is retired until an invite or verified-email flow exists.
    // Keep this response constant so the endpoint cannot become an account oracle.
    router.post("/signup", (_req, res) => {
        res.setHeader("Cache-Control", "no-store");
        res.status(410).json(SIGNUP_RETIRED_RESPONSE);
    });

    // POST /auth/switch-product — mint a fresh JWT for another Core product SKU.
    router.post("/switch-product", (req, res) => {
        res.setHeader("Cache-Control", "no-store");
        const raw = req.headers.authorization;
        const identity = raw?.startsWith("Bearer ") ? verifyPasswordSessionToken(raw.slice(7)) : null;
        if (!identity) {
            res.status(401).json({ error: "unauthorized" });
            return;
        }
        const body = (req.body || {}) as { product?: string };
        if (!isProduct(body.product)) {
            res.status(400).json({ error: "invalid_product" });
            return;
        }
        const product = body.product;
        const db = getDb();
        const membership = db.listUserMemberships(identity.sub).find((candidate) => candidate.product === product);
        if (!membership) {
            res.status(403).json({ error: "no_access" });
            return;
        }
        const token = mintAuthToken({
            sub: identity.sub,
            tid: membership.tenant_id,
            prd: product,
            role: "authenticated",
            email: identity.email,
            auth_version: identity.auth_version,
            ...(realDisplayName(identity.displayName, identity.email) ? { name: realDisplayName(identity.displayName, identity.email) } : {}),
        });
        res.json({
            ok: true,
            token,
            tenantId: membership.tenant_id,
            product,
        });
    });

    return router;
}
