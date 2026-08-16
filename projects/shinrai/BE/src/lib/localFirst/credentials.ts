/**
 * localFirst/credentials.ts — open credential vault store (catalog vs Core).
 * Google / IMAP / GitHub encrypted secrets live under SHINRAI_DATA_ROOT when local-first.
 */
import type { Product } from "../product.ts";
import { openNs } from "../nsDb.ts";
import { isLocalFirst } from "./config.ts";
import { openLocalChatStore, type LocalChatStore } from "./chats.ts";
import type { ShinraiHandle } from "../../types/shinraiDb.d.ts";

/** Vault + approvals-capable handle for corporate/education local-first. */
export type CredentialStore = LocalChatStore | ShinraiHandle;

export function openCredentialStore(
    tenant: string,
    product: Product,
    env: NodeJS.ProcessEnv = process.env,
): CredentialStore {
    if (isLocalFirst(env) && product !== "factory") {
        return openLocalChatStore(tenant, product, env);
    }
    return openNs(tenant, product);
}
