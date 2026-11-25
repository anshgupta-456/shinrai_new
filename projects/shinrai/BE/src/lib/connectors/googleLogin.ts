/**
 * googleLogin.ts — whether the stored Google login still works, for the Gmail and Calendar connector status.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * A stored account row is not a working login: Google revokes refresh tokens, and an app in "Testing" status gets
 * 7-day ones. The status used to say "connected" whenever the row existed, so the sources panels showed green dots for
 * a mailbox that had stopped syncing days before. The same check Settings makes (GET /agent/oauth/google/status) now
 * decides it: one token request, cached by the token provider for about an hour, and answered at once while a refused
 * login is in its back-off.
 */
import type { Product } from "../product.ts";
import { GoogleReauthRequiredError, getGoogleAccessToken } from "../google/client.ts";
import type { ConnectorCapability, ConnectorId, ConnectorStatus } from "./types.ts";

/** ok: Google accepted the login · expired: it refused it (reconnect) · unknown: it could not be asked (offline, 5xx). */
export type GoogleLogin = "ok" | "expired" | "unknown";

export async function googleLoginOf(
    tenant: string,
    product: Product,
    getToken: (tenant: string, product: Product) => Promise<unknown> = getGoogleAccessToken,
): Promise<GoogleLogin> {
    try {
        await getToken(tenant, product);
        return "ok";
    } catch (err) {
        return err instanceof GoogleReauthRequiredError ? "expired" : "unknown";
    }
}

/** The status of a connector that rides the stored Google login. */
export function googleConnectorStatus(
    c: { id: ConnectorId; name: string; capabilities: ConnectorCapability[] },
    account: { email: string; scopes: string },
    login: GoogleLogin,
): ConnectorStatus {
    const base = {
        id: c.id,
        name: c.name,
        connected: true,
        // Label only — the refresh token stays encrypted and never surfaces.
        account: account.email,
        permissions: account.scopes.split(" ").filter(Boolean),
        capabilities: [...c.capabilities],
    };
    if (login === "expired") {
        return {
            ...base,
            needs_reconnect: true,
            sync: { state: "error", last_sync: null, detail: "Google login expired or was revoked — reconnect Google in Settings" },
        };
    }
    if (login === "unknown") {
        return { ...base, sync: { state: "error", last_sync: null, detail: "Google could not be reached to check the login" } };
    }
    // No last-sync time is kept per connector; the date the account was connected is not one.
    return { ...base, sync: { state: "idle", last_sync: null } };
}
