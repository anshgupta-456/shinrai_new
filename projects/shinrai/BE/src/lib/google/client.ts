/**
 * client.ts — resolve access tokens for a tenant/product Google account.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 */
import type { Product } from "../product.ts";
import { getDb } from "../../db/shinraiDb.ts";
import { openCredentialStore } from "../localFirst/index.ts";
import { decryptSecret } from "./tokenStore.ts";
import { refreshAccessToken } from "./oauth.ts";

export class GoogleNotConnectedError extends Error {
    constructor() {
        super("Google account not connected for this tenant");
        this.name = "GoogleNotConnectedError";
    }
}

export async function getGoogleAccessToken(
    tenantId: string,
    product: Product,
): Promise<{ accessToken: string; email: string }> {
    const handle = openCredentialStore(tenantId, product);
    const account = handle.getGoogleAccount();
    if (!account) throw new GoogleNotConnectedError();
    const refresh = decryptSecret(account.encrypted_refresh);
    const tokens = await refreshAccessToken(refresh);
    return { accessToken: tokens.access_token, email: account.email };
}
