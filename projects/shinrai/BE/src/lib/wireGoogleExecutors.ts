/**
 * wireGoogleExecutors.ts — register email + calendar moat executors at BE boot.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Email send (email_send_new_draft / email_send_reply_draft) is registered to a
 * PROVIDER-AWARE router (emailExecutors) so an on-prem IMAP/SMTP namespace can
 * send even when Google OAuth is unset — the router resolves Google vs SMTP per
 * (tenant, product) and fail-closes if neither is connected. Calendar executors
 * remain Google-only (no IMAP calendar yet) and are skipped without Google env.
 */
import { registerActionExecutor } from "./actionExecutors.ts";
import { executeCalendarCreate, executeCalendarUpdate } from "./googleExecutors.ts";
import { executeEmailSendNew, executeEmailSendReply } from "./emailExecutors.ts";

let wired = false;

/** Idempotent — safe if called twice. */
export function wireGoogleExecutors(): void {
    if (wired) return;
    wired = true;

    // Email always wired: the router picks Google or on-prem SMTP per ns and
    // fail-closes when neither is connected (501-equivalent at landing time).
    registerActionExecutor("email_send_new_draft", executeEmailSendNew);
    registerActionExecutor("email_send_reply_draft", executeEmailSendReply);

    const hasGoogle =
        process.env.GOOGLE_OAUTH_CLIENT_ID &&
        process.env.GOOGLE_OAUTH_CLIENT_SECRET &&
        process.env.GOOGLE_OAUTH_REDIRECT_URI;
    if (!hasGoogle) {
        // eslint-disable-next-line no-console
        console.warn(
            "[shinrai-be] Google OAuth unset — calendar executors not registered (email uses IMAP/SMTP per ns)",
        );
        // eslint-disable-next-line no-console
        console.log("[shinrai-be] email executors registered (provider-aware: IMAP/SMTP)");
        return;
    }
    registerActionExecutor("calendar_create_event", executeCalendarCreate);
    registerActionExecutor("calendar_update_event", executeCalendarUpdate);
    // eslint-disable-next-line no-console
    console.log("[shinrai-be] email + calendar executors registered (Google + IMAP/SMTP)");
}
