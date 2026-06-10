/**
 * wireGoogleExecutors.ts — register P8 Gmail/Calendar executors at BE boot.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 */
import { registerActionExecutor } from "./actionExecutors.ts";
import {
    executeCalendarCreate,
    executeCalendarUpdate,
    executeEmailSendNew,
    executeEmailSendReply,
} from "./googleExecutors.ts";

let wired = false;

/** Idempotent — safe if called twice. Skips registration when Google OAuth unset. */
export function wireGoogleExecutors(): void {
    if (wired) return;
    wired = true;
    const hasGoogle =
        process.env.GOOGLE_OAUTH_CLIENT_ID &&
        process.env.GOOGLE_OAUTH_CLIENT_SECRET &&
        process.env.GOOGLE_OAUTH_REDIRECT_URI;
    if (!hasGoogle) {
        // eslint-disable-next-line no-console
        console.warn(
            "[shinrai-be] Google OAuth unset — email/calendar executors not registered (501 until wired)",
        );
        return;
    }
    registerActionExecutor("email_send_new_draft", executeEmailSendNew);
    registerActionExecutor("email_send_reply_draft", executeEmailSendReply);
    registerActionExecutor("calendar_create_event", executeCalendarCreate);
    registerActionExecutor("calendar_update_event", executeCalendarUpdate);
    // eslint-disable-next-line no-console
    console.log("[shinrai-be] Google executors registered (email + calendar)");
}
