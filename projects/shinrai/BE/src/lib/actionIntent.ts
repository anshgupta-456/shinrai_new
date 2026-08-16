/**

 * actionIntent.ts — B6 ActionIntent mint (Core first-sign OR desktop-owned).

 *

 * Appliance / transitional local-first: Core signs with SHINRAI_MOAT_SECRET.

 * Desktop sole-signer: set SHINRAI_MOAT_MINT_EXTERNAL=1 and register a handler

 * (Electron main / keyBroker). Core then refuses signActionIntent; only the

 * handler may mint. Landing still verifies (never re-signs).

 */

import type { ApprovalActionKind } from "../../../moat/hmac/agentApprovals.types.ts";

import type { Product } from "./product.ts";

import {

    APPROVAL_ACTION_KINDS,

    moatSecret,

    signApprovalToken,

    verifyApprovalToken,

} from "./moat.ts";



const DRAFT_TOKEN_MAX_BYTES = 8192;

const DRAFT_TEXT_MAX = 4000;



/** When "1", Core must not first-sign — desktop handler owns mint. */

export const MOAT_MINT_EXTERNAL_ENV = "SHINRAI_MOAT_MINT_EXTERNAL";



export interface SignedDraft {

    draft_id: string;

    action_kind: ApprovalActionKind;

    title: string;

    summary: string;

    token: string;

    expires_at: string;

}



export type MoatMintHandler = (

    raw: unknown,

    tenant: string,

    product: Product,

) => SignedDraft | null;



let externalHandler: MoatMintHandler | null = null;



export function isExternalMoatMint(env: NodeJS.ProcessEnv = process.env): boolean {

    return env[MOAT_MINT_EXTERNAL_ENV] === "1";

}



/** Electron main / harness registers the desktop mint implementation. */

export function setMoatMintHandler(handler: MoatMintHandler | null): void {

    externalHandler = handler;

}



export function getMoatMintHandler(): MoatMintHandler | null {

    return externalHandler;

}



/** Build a mint handler that signs with an explicit secret (desktop HKDF material). */

export function createMintHandlerWithSecret(secret: string): MoatMintHandler {

    if (!secret || secret.length < 32) {

        throw new Error("mint handler secret must be >= 32 characters");

    }

    return (raw, tenant, product) => signActionIntentWithSecret(raw, tenant, product, secret);

}



/**

 * Route unsigned ActionIntent → desktop handler or Core first-sign.

 * Prefer this from agentRuntime.

 */

export function mintActionIntent(

    raw: unknown,

    tenant: string,

    product: Product,

): SignedDraft | null {

    if (isExternalMoatMint()) {

        const h = externalHandler;

        if (!h) return null;

        return h(raw, tenant, product);

    }

    return signActionIntent(raw, tenant, product);

}



/**

 * Core first-sign. Returns null when SHINRAI_MOAT_MINT_EXTERNAL=1 (desktop owns mint).

 */

export function signActionIntent(

    raw: unknown,

    tenant: string,

    product: Product,

): SignedDraft | null {

    if (isExternalMoatMint()) return null;

    const secret = moatSecret();

    if (secret === null) return null;

    return signActionIntentWithSecret(raw, tenant, product, secret);

}



/**

 * Validate unsigned ActionIntent and sign with the given secret.

 * Used by Core and by desktop mint handlers (explicit secret, never re-read env).

 */

export function signActionIntentWithSecret(

    raw: unknown,

    tenant: string,

    product: Product,

    secret: string,

): SignedDraft | null {

    if (typeof raw !== "object" || raw === null) return null;

    const d = raw as Record<string, unknown>;

    if (d["__shinrai_action_intent__"] !== true) return null;

    if ("token" in d && d.token != null && d.token !== "") return null;



    const {

        draft_id,

        action_kind,

        title,

        summary,

        expires_at,

        tenant_id,

        nonce,

        body,

    } = d;

    if (typeof draft_id !== "string" || !/^draft_[0-9a-f]{32}$/.test(draft_id)) return null;

    if (

        typeof action_kind !== "string" ||

        !(APPROVAL_ACTION_KINDS as readonly string[]).includes(action_kind)

    ) {

        return null;

    }

    if (typeof tenant_id !== "string" || tenant_id !== tenant) return null;

    if (d.product !== product) return null;

    if (typeof title !== "string" || typeof summary !== "string") return null;

    if (typeof expires_at !== "string" || expires_at.length > 64) return null;

    if (typeof nonce !== "string" || nonce.length < 16 || nonce.length > 128) return null;

    if (typeof body !== "string" || body.length > 100_000) return null;

    if (!secret || secret.length < 32) return null;



    const payload: Record<string, unknown> = {

        action_kind,

        tenant_id,

        product,

        draft_id,

        nonce,

        expires_at,

        title: title.slice(0, 300),

        summary: summary.slice(0, 2000),

        body,

    };

    const token = signApprovalToken(payload, secret);

    if (!verifyApprovalToken(token, secret).ok) return null;

    if (token.length > DRAFT_TOKEN_MAX_BYTES) return null;



    return {

        draft_id,

        action_kind: action_kind as ApprovalActionKind,

        title: title.slice(0, DRAFT_TEXT_MAX),

        summary: summary.slice(0, DRAFT_TEXT_MAX),

        token,

        expires_at,

    };

}


