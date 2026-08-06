/**
 * localFirst/mirrors.ts — inbox/calendar read-plane store (catalog vs Core).
 */
import type { Product } from "../product.ts";
import { openNs } from "../nsDb.ts";
import { isLocalFirst } from "./config.ts";
import { openLocalChatStore, type LocalChatStore } from "./chats.ts";
import type { ShinraiHandle } from "../../types/shinraiDb.d.ts";

/** Inbox/calendar mirror handle for corporate/education local-first. */
export type MirrorStore = LocalChatStore | ShinraiHandle;

export function openMirrorStore(
    tenant: string,
    product: Product,
    env: NodeJS.ProcessEnv = process.env,
): MirrorStore {
    if (isLocalFirst(env) && product !== "factory") {
        return openLocalChatStore(tenant, product, env);
    }
    return openNs(tenant, product);
}
