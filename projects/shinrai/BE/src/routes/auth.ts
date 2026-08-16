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
import jwt, { type JwtPayload } from "jsonwebtoken";
import { getDb } from "../db/shinraiDb.ts";
import { PRODUCT_HEADER, type Product } from "../lib/product.ts";
import type { UserRow } from "../types/shinraiDb.d.ts";
import { mintAuthToken } from "../middleware/auth.ts";

function jwtSecret(): string {
    const secret = process.env.SUPABASE_JWT_SECRET;
    if (!secret || secret.length < 32) {
        throw new Error("SUPABASE_JWT_SECRET is not set");
    }
    return secret;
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

const LOGIN_PRODUCTS = new Set<Product>(["corporate", "education", "factory"]);

/**
 * The products a password session may be minted for.
 *
 * Factory is one of them — a founder ruling, reversing the earlier position that it was
 * "retired" as a login product. The in-app Factory cockpit (`/factory/cases`, `/sketch`,
 * `/quotes`) authorises on `X-Shinrai-Product: factory`, which `requireAuth` will only
 * accept against a token carrying `prd: "factory"`, so refusing the product here left that
 * whole surface unreachable by any password login.
 *
 * `/auth/factory/session` is unaffected and still accepts any active session: it answers a
 * different question — "is an operator present" — for the standalone Open Design app, which
 * is a separate deployment from the cockpit.
 *
 * Membership is still required. Naming a valid product does not grant access to it; it only
 * makes the product askable, and the membership lookup below decides.
 */
function loginProduct(value: unknown): Product | null {
    return typeof value === "string" && LOGIN_PRODUCTS.has(value as Product)
        ? (value as Product)
        : null;
}

/** A verified password session: a principal, at its current version, bound to a product. */
interface PasswordSession {
    user: UserRow;
    product: Product;
    tenantId: string;
}

type SessionFailure = "unauthorized" | "not_a_password_session";

function verifyPasswordSession(req: Request): PasswordSession | SessionFailure {
    const raw = req.headers.authorization;
    if (!raw?.startsWith("Bearer ")) return "unauthorized";
    let payload: JwtPayload;
    try {
        const decoded = jwt.verify(raw.slice(7), jwtSecret(), { algorithms: ["HS256"] });
        if (typeof decoded !== "object" || decoded === null) return "unauthorized";
        payload = decoded as JwtPayload;
    } catch {
        return "unauthorized";
    }
    const sub = payload.sub;
    if (typeof sub !== "string" || sub.length === 0) return "unauthorized";

    const user = getDb().getUserById(sub);
    // A subject naming no principal is a forgery, or a pre-boundary token whose account is
    // gone. Either way there is nothing to check a version against.
    if (!user || user.password_disabled) return "unauthorized";

    // Distinguished from "unauthorized" on purpose: the subject IS a real principal, the
    // token simply is not a full password session (a scope-only ops token, say). The caller
    // decides whether that is a 401 or a 403 — `/auth/session` owes the operator a more
    // specific answer than "who are you".
    const product = loginProduct(payload.prd);
    const tenantId = payload.tid;
    const version = payload.auth_version;
    if (product === null || typeof tenantId !== "string" || tenantId.length === 0) {
        return "not_a_password_session";
    }
    // Unversioned, stale and forged all land here. Re-read per request, so a rotation
    // revokes every outstanding token without a deny-list to maintain.
    if (typeof version !== "number" || !Number.isInteger(version) || version !== user.auth_version) {
        return "unauthorized";
    }
    return { user, product, tenantId };
}

export function authRouter(): Router {
    const router = Router();

    // Every response below is `no-store`, set once here rather than per branch. An auth
    // reply a proxy may cache is a session handed to the next caller, and the failure paths
    // are the easiest ones to forget — which is why this is middleware and not a line in
    // each handler.
    router.use((_req, res, next) => {
        res.setHeader("Cache-Control", "no-store");
        next();
    });

    // POST /auth/login — the only way to obtain a password session.
    router.post("/login", (req, res) => {
        if (rateLimited(req, res)) return;
        const body = (req.body || {}) as { email?: string; password?: string; product?: string };
        const email = (body.email || "").trim().toLowerCase();
        const password = body.password || "";
        if (!email || !password) {
            res.status(400).json({ error: "bad_request", message: "email and password required" });
            return;
        }

        // Product is validated BEFORE credentials are touched, so a request naming a retired
        // or invented product is refused without revealing whether the password was right —
        // and without reaching the membership table at all.
        const product = loginProduct(body.product);
        if (product === null) {
            res.status(400).json({ error: "invalid_product" });
            return;
        }
        // When the header is present it must agree. A duplicate header arrives as an array
        // and fails the same closed test, so ambiguity is a refusal rather than a pick-one.
        const header = req.headers[PRODUCT_HEADER];
        if (header !== undefined && loginProduct(Array.isArray(header) ? undefined : header) !== product) {
            res.status(400).json({ error: "invalid_product" });
            return;
        }

        const db = getDb();
        const user = db.verifyUserPassword(email, password);
        if (!user) {
            // Generic — never distinguish unknown user from wrong password from retired.
            res.status(401).json({ error: "invalid_credentials" });
            return;
        }

        const membership = db.listUserMemberships(user.user_id).find((m) => m.product === product);
        if (!membership) {
            res.status(403).json({ error: "no_membership" });
            return;
        }

        res.json({
            ok: true,
            token: mintAuthToken({
                sub: user.user_id,
                tid: membership.tenant_id,
                prd: product,
                role: "authenticated",
                email: user.email,
                auth_version: user.auth_version,
            }),
            tenantId: membership.tenant_id,
            product,
            displayName: user.display_name || user.email,
        });
    });

    // POST /auth/signup — retired.
    //
    // A fixed 410 with no branch on whether the address exists, whether the password is
    // right, or which product was asked for: any variation would turn the retired endpoint
    // into an account oracle. Nothing is written on any path.
    router.post("/signup", (_req, res) => {
        res.status(410).json({
            error: "signup_unavailable",
            message: "public account creation is unavailable",
        });
    });

    // POST /auth/switch-product — re-bind an existing session to the caller's other product.
    //
    // Mints only. It never grants a membership: switching is *bounded by* what the principal
    // already has, and a switch that provisioned its own access would make the membership
    // table decorative.
    router.post("/switch-product", (req, res) => {
        const session = verifyPasswordSession(req);
        if (typeof session === "string") {
            res.status(401).json({ error: "unauthorized" });
            return;
        }
        const body = (req.body || {}) as { product?: string };
        const target = loginProduct(body.product);
        if (target === null) {
            res.status(400).json({ error: "invalid_product" });
            return;
        }
        const membership = getDb()
            .listUserMemberships(session.user.user_id)
            .find((m) => m.product === target);
        if (!membership) {
            // Generic: "you may not", without confirming the product exists for anyone else.
            res.status(403).json({ error: "no_access" });
            return;
        }
        res.json({
            ok: true,
            token: mintAuthToken({
                sub: session.user.user_id,
                tid: membership.tenant_id,
                prd: target,
                role: "authenticated",
                email: session.user.email,
                auth_version: session.user.auth_version,
            }),
            tenantId: membership.tenant_id,
            product: target,
        });
    });

    // GET /auth/session — what the server believes about this session, and nothing more.
    //
    // Returns only server-verified facts. The tenant and product come from a token whose
    // version was re-checked against the row on this request, so a client cannot assert its
    // own binding by editing a claim.
    router.get("/session", (req, res) => {
        const session = verifyPasswordSession(req);
        if (session === "unauthorized") {
            res.status(401).json({ error: "unauthorized" });
            return;
        }
        const operator = getDb().getActiveOperator();
        if (
            session === "not_a_password_session" ||
            !operator ||
            session.user.user_id !== operator.user_id
        ) {
            // A real principal that is not the active operator, or an ops-scoped token that
            // is not a password session at all. Distinct from 401 because the caller IS
            // authenticated — they are simply not who this endpoint answers to.
            res.status(403).json({ error: "operator_session_required" });
            return;
        }
        const header = req.headers[PRODUCT_HEADER];
        const requested = loginProduct(Array.isArray(header) ? undefined : header);
        if (requested !== session.product) {
            res.status(403).json({ error: "product_mismatch" });
            return;
        }
        res.json({
            ok: true,
            principalId: session.user.user_id,
            operatorEmail: session.user.email,
            tenantId: session.tenantId,
            product: session.product,
        });
    });

    // GET /auth/factory/session — Factory's proof that a Core operator is present.
    //
    // Either Core product qualifies, because Factory is a separate plane rather than a third
    // membership: what it needs to know is "is the operator logged in right now", and both
    // Core sessions answer that. It takes no product header for the same reason.
    router.get("/factory/session", (req, res) => {
        const session = verifyPasswordSession(req);
        const operator = getDb().getActiveOperator();
        if (typeof session === "string" || !operator || session.user.user_id !== operator.user_id) {
            res.status(401).json({ error: "factory_operator_session_required" });
            return;
        }
        res.json({
            ok: true,
            principalId: session.user.user_id,
            operatorEmail: session.user.email,
            product: session.product,
        });
    });

    return router;
}
