/**
 * mailProviders.ts — provider-agnostic mail connection model (Corporate inbox).
 * Gmail/Google Workspace is the first adapter; IMAP is second. UI reads this layer
 * only — never provider-specific inbox chrome.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 */
import {
    getGoogleStatus,
    getImapStatus,
    type ApiOptions,
} from "@/lib/coreClient";

/** Known mail backends — extend without redesigning inbox UI. */
export type MailProviderId =
    | "google_workspace"
    | "imap"
    | "microsoft_365"
    | "exchange";

export interface MailProviderStatus {
    connected: boolean;
    providerId: MailProviderId | null;
    /** Primary mailbox identity (email address). */
    accountLabel: string | null;
}

export async function fetchMailProviderStatus(opts: ApiOptions): Promise<MailProviderStatus> {
    const [google, imap] = await Promise.all([
        getGoogleStatus(opts).catch(() => ({ connected: false as const })),
        getImapStatus(opts).catch(() => ({ connected: false as const })),
    ]);

    if (google.connected) {
        return {
            connected: true,
            providerId: "google_workspace",
            accountLabel: google.email ?? null,
        };
    }
    if (imap.connected) {
        return {
            connected: true,
            providerId: "imap",
            accountLabel: imap.address ?? null,
        };
    }
    return { connected: false, providerId: null, accountLabel: null };
}

export function mailProviderLabel(
    providerId: MailProviderId | null,
    messages: {
        mailProviderGoogleWorkspace: string;
        mailProviderImap: string;
        mailProviderMicrosoft365: string;
        mailProviderExchange: string;
    },
): string {
    switch (providerId) {
        case "google_workspace":
            return messages.mailProviderGoogleWorkspace;
        case "imap":
            return messages.mailProviderImap;
        case "microsoft_365":
            return messages.mailProviderMicrosoft365;
        case "exchange":
            return messages.mailProviderExchange;
        default:
            return messages.mailProviderGoogleWorkspace;
    }
}
