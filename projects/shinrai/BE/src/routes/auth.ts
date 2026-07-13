/**
 * routes/auth.ts — password login / signup for the default demo landing.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * This is Phase A of GA auth: a real email+password gate that replaces the
 * tenant-only dev login for public/demo use. The moat, ns walls, and every
 * store remain unchanged — the only thing that changed is *how* a principal
 * proves they are allowed to act as a particular (tenant, product) pair.
 *
 * Sacred invariants preserved:
 * - Tenant (ns) always comes from the verified JWT (tid claim or legacy sub),
 *   never from the request body after login.
 * - Product is still carried by the X-Shinrai-Product header on every call and
 *   validated the same way.
 * - Edu⟂Corp separation is structural in the Handle + user_tenants rows.
 * - Fail-closed on every bad credential, missing membership, or bad product.
 *
 * Flow:
 *   POST /auth/login  { email, password, product } → 200 { token, tenantId, product }
 *   POST /auth/signup { email, password, product, displayName? } → same as login (creates + grants)
 *
 * The minted token is rich: { sub, tid, prd, role, exp, ... }
 * Legacy dev-login tokens (sub=tenant only) continue to work for ops.
 *
 * After GA OIDC/SAML the same shape JWT will be issued by the IdP adapter.
 */

import { Router, type Request, type Response } from "express";
import bcrypt from "bcryptjs";
import jwt, { type JwtPayload } from "jsonwebtoken";
import DatabaseMod from "better-sqlite3";
import { getDb } from "../db/shinraiDb.ts";
import { currentProduct, InvalidProductError, isProduct, type Product } from "../lib/product.ts";
import { perUserTenant } from "../lib/tenancy.ts";
import { mintAuthToken } from "../middleware/auth.ts";

const DatabaseCtor: any = DatabaseMod;

function jwtSecret(): string {
    const secret = process.env.SUPABASE_JWT_SECRET;
    if (!secret || secret.length < 32) {
        throw new Error("SUPABASE_JWT_SECRET is not set");
    }
    return secret;
}

function bearerIdentity(req: Request): { userId: string; email: string } | null {
    const raw = req.headers.authorization;
    if (!raw?.startsWith("Bearer ")) return null;
    try {
        const payload = jwt.verify(raw.slice(7), jwtSecret(), { algorithms: ["HS256"] }) as JwtPayload;
        if (typeof payload.sub !== "string" || payload.sub.length === 0) return null;
        // Rich Core tokens carry `prd`; legacy tokens intentionally do not.
        // A present claim is an authorization boundary, not advisory metadata.
        if (Object.prototype.hasOwnProperty.call(payload, "prd") && !isProduct((payload as Record<string, unknown>).prd)) {
            return null;
        }
        const email =
            typeof payload.email === "string" && payload.email.length > 0 ? payload.email : payload.sub;
        return { userId: payload.sub, email };
    } catch {
        return null;
    }
}

/**
 * Dependency-free fixed-window rate limiter for the credential endpoints.
 * On-prem single-node deployment → in-process Map is sufficient (no Redis).
 * Keyed by client IP; fail-open only on a missing IP (never blocks legit users),
 * fail-closed on the count. Protects against password-spray / signup-flood.
 */
const RL_WINDOW_MS = 60_000;
const RL_MAX = 10;
const rlHits = new Map<string, { count: number; resetAt: number }>();

function rateLimited(req: Request, res: Response): boolean {
    // Behind cloudflared → core-fe → core-be, so the socket peer is the internal
    // proxy for everyone. Prefer the real client IP the tunnel forwards.
    const cf = req.header("cf-connecting-ip");
    const fwd = req.header("x-forwarded-for")?.split(",")[0]?.trim();
    const ip = (cf || fwd || req.ip || req.socket.remoteAddress || "unknown").toString();
    const now = Date.now();
    const rec = rlHits.get(ip);
    if (!rec || now > rec.resetAt) {
        rlHits.set(ip, { count: 1, resetAt: now + RL_WINDOW_MS });
        if (rlHits.size > 10_000) {
            for (const [k, v] of rlHits) if (now > v.resetAt) rlHits.delete(k);
        }
        return false;
    }
    rec.count += 1;
    if (rec.count > RL_MAX) {
        res.setHeader("Retry-After", String(Math.ceil((rec.resetAt - now) / 1000)));
        res.status(429).json({ error: "rate_limited", message: "too many attempts, try again shortly" });
        return true;
    }
    return false;
}

const DEMO_EMAIL = "user@shinrai.shristyverse.com";
const SIGNUP_ACCOUNT_EXISTS_MESSAGE = "account already exists; use login";

function rejectExistingSignup(res: Response): void {
    res.status(409).json({ error: "account_exists", message: SIGNUP_ACCOUNT_EXISTS_MESSAGE });
}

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
    if (bodySupplied) return bodyProduct;
    return currentProduct(req);
}

export function authRouter(): Router {
    const router = Router();
    const signupDisabled = process.env.SHINRAI_DISABLE_SIGNUP === "1";
    const demoOnlyAuth = process.env.SHINRAI_DEMO_ONLY_AUTH === "1";

    /** Validate the product header/body choice and map to the canonical demo tenant. */
    function resolveMembership(email: string, product: Product): { userId: string; tenantId: string; product: Product } | null {
        const h = getDb();
        const user = h.getUserByEmail(email);
        if (!user) return null;
        const memberships = h.listUserMemberships(user.user_id);
        const match = memberships.find((m) => m.product === product);
        if (!match) return null;
        return { userId: user.user_id, tenantId: match.tenant_id, product };
    }

    // POST /auth/login — the primary path for the new landing page.
    router.post("/login", (req, res) => {
        if (rateLimited(req, res)) return;
        const body = (req.body || {}) as { email?: string; password?: string; product?: string };
        let product: Product;
        try {
            product = requestedProduct(req, body.product);
        } catch (e) {
            if (e instanceof InvalidProductError) {
                res.status(400).json({ error: "invalid_product", message: e.message });
                return;
            }
            throw e;
        }
        const email = (body.email || "").trim().toLowerCase();
        const password = body.password || "";
        if (!email || !password) {
            res.status(400).json({ error: "bad_request", message: "email and password required" });
            return;
        }
        if (demoOnlyAuth && email !== DEMO_EMAIL) {
            res.status(401).json({ error: "invalid_credentials" });
            return;
        }

        const db = getDb();
        const user = db.verifyUserPassword(email, password);
        if (!user) {
            // Generic message — never distinguish "unknown user" from "wrong password".
            res.status(401).json({ error: "invalid_credentials" });
            return;
        }

        const mem = resolveMembership(email, product);
        if (!mem) {
            res.status(403).json({ error: "no_membership", message: "user has no access to the requested product" });
            return;
        }

        const token = mintAuthToken({
            sub: mem.userId,
            tid: mem.tenantId,
            prd: mem.product,
            role: "authenticated",
            email: user.email,
        });

        res.setHeader("Cache-Control", "no-store");
        res.json({
            ok: true,
            token,
            tenantId: mem.tenantId,
            product: mem.product,
            displayName: user.display_name || user.email,
        });
    });

    // POST /auth/signup — demo self-serve. Creates the user if unknown and grants
    // membership only to the chosen Core product. Existing accounts must use login.
    // In real GA this will be invite + IdP; here it lets visitors use their own
    // email+pass against the shared demo workspace.
    router.post("/signup", (req, res) => {
        res.setHeader("Cache-Control", "no-store");
        if (rateLimited(req, res)) return;
        const body = (req.body || {}) as { email?: string; password?: string; product?: string; displayName?: string };
        let product: Product;
        try {
            product = requestedProduct(req, body.product);
        } catch (e) {
            if (e instanceof InvalidProductError) {
                res.status(400).json({ error: "invalid_product", message: e.message });
                return;
            }
            throw e;
        }
        if (signupDisabled) {
            res.setHeader("Cache-Control", "no-store");
            res.status(403).json({ error: "signup_disabled", message: "signup is disabled for this deployment" });
            return;
        }

        const email = (body.email || "").trim().toLowerCase();
        const password = body.password || "";
        if (!email || !password || password.length < 6) {
            res.status(400).json({ error: "bad_request", message: "valid email and password (>=6 chars) required" });
            return;
        }

        const db = getDb();
        let user = db.getUserByEmail(email);
        if (user) {
            // Signup is account creation, never a password-based login or
            // product-switch shortcut for an existing principal.
            rejectExistingSignup(res);
            return;
        }

        const now = new Date().toISOString();
        let createdUser = false;

        if (!user) {
            // New principal. For the demo we accept any email; the workspace data is the seeded demo set.
            // In production tenants this would be replaced by IdP provisioning.
            const userId = email; // stable, unique, human-readable for demo
            const hash = bcrypt.hashSync(password, 10);
            // Direct write to the global users table using a throwaway connection to the same SQLite file.
            // This is the only write path for user creation in Phase A; the façade stays minimal.
            const path = process.env.SHINRAI_DB_PATH || "./.dev-data/shinrai.db";
            const raw = new DatabaseCtor(path);
            try {
                const result = raw.prepare(
                    `INSERT OR IGNORE INTO users (user_id, email, password_hash, display_name, created_at)
                     VALUES (?, ?, ?, ?, ?)`,
                ).run(userId, email, hash, body.displayName || email.split("@")[0], now);
                createdUser = result.changes === 1;
            } finally {
                raw.close();
            }
            user = db.getUserByEmail(email);
        }

        if (!user) {
            res.status(500).json({ error: "internal_error" });
            return;
        }
        if (!createdUser) {
            // Another request won the insert race. Treat this request as an
            // existing-account signup and never grant its requested product.
            rejectExistingSignup(res);
            return;
        }

        // Grant membership ONLY to the product the user signed up for — never
        // both. A single principal holding corporate AND education membership
        // weakens Edu⟂Corp separation (sacred invariant #3).
        //
        // SECURITY: each principal gets its OWN per-user tenant (NOT the shared
        // demo tenant) so its connected Google mailbox/calendar is private to it
        // and never visible to another login. resolveMembership() resolves this
        // tenant for subsequent logins automatically (it reads the user's real
        // memberships).
        const tenantId = perUserTenant(email, product);
        db.addUserMembership(user.user_id, tenantId, product);

        // Auto-login on successful signup (the common happy path for a demo landing).
        const mem = resolveMembership(email, product);
        if (!mem) {
            res.status(403).json({ error: "no_membership_after_signup" });
            return;
        }

        const token = mintAuthToken({
            sub: mem.userId,
            tid: mem.tenantId,
            prd: mem.product,
            role: "authenticated",
            email,
        });

        res.json({
            ok: true,
            token,
            tenantId: mem.tenantId,
            product: mem.product,
            displayName: user.display_name || email,
            created: true,
        });
    });

    // POST /auth/switch-product — mint a fresh JWT for another Core product SKU.
    router.post("/switch-product", (req, res) => {
        const identity = bearerIdentity(req);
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
        const user = db.getUserByEmail(identity.email) ?? db.getUserByEmail(identity.userId);
        if (!user) {
            res.status(403).json({ error: "no_user" });
            return;
        }
        const tenantId = perUserTenant(user.email, product);
        db.addUserMembership(user.user_id, tenantId, product);
        const token = mintAuthToken({
            sub: user.user_id,
            tid: tenantId,
            prd: product,
            role: "authenticated",
            email: user.email,
        });
        res.setHeader("Cache-Control", "no-store");
        res.json({
            ok: true,
            token,
            tenantId,
            product,
        });
    });

    return router;
}
