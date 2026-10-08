/**
 * mailbox.ts — the connected mailbox's own address, whichever provider it is.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Everything that decides who owes whom (the smart inbox, the briefing, inbox health, the conversation summary,
 * thread context, the action extractor, reply drafts) compares senders with this address. It used to be read from
 * the Google account alone, so an IMAP mailbox — the only kind an on-prem install without Google OAuth can connect —
 * had no "me": Waiting On never fired, every message counted as addressed to me, and no Action was ever extracted.
 */
import type { GoogleAccountRow, ImapAccountRow } from "../../types/shinraiDb.d.ts";

export interface MailboxAccounts {
    getGoogleAccount(): Pick<GoogleAccountRow, "email"> | null;
    getImapAccount(): Pick<ImapAccountRow, "address"> | null;
}

/** The mailbox owner's address: Gmail first (the order the senders use, emailExecutors.ts), then IMAP; "" if none. */
export function mailboxAddress(h: MailboxAccounts): string {
    const google = h.getGoogleAccount()?.email?.trim();
    if (google) return google;
    return h.getImapAccount()?.address?.trim() ?? "";
}

/** True when either provider is connected in this namespace. */
export function hasMailbox(h: MailboxAccounts): boolean {
    return h.getGoogleAccount() !== null || h.getImapAccount() !== null;
}
