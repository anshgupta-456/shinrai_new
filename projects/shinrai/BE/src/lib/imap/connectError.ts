/**
 * connectError.ts — what went wrong when a mail server could not be reached or would not let us in, as a reason code.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * The connect and sync routes used to return the connection error's own text ("connect ECONNREFUSED 10.0.0.5:143",
 * a TLS library's certificate dump). That told whoever asked which internal addresses and ports answer, which is a port
 * scanner with extra steps. Now the caller gets one of a few reasons, enough to fix a wrong setting, and the full text goes
 * to the server log only.
 */
import { ImapConfigError } from "./imapConfig.ts";

export type MailConnectReason =
    | "auth_failed"
    | "tls_failed"
    | "refused"
    | "timeout"
    | "host_not_found"
    | "host_refused"
    | "unreachable"
    | "failed";

export const MAIL_CONNECT_MESSAGE: Record<MailConnectReason, string> = {
    auth_failed: "the mail server rejected the address or password",
    tls_failed: "a secure (TLS) connection to the mail server could not be made — check the security setting and port",
    refused: "the mail server refused the connection — check the host and port",
    timeout: "the mail server did not answer in time — check the host and port",
    host_not_found: "the mail server name could not be found",
    host_refused: "this mail server address is not allowed",
    unreachable: "the mail server could not be reached",
    failed: "could not connect to the mail server with these settings",
};

/** Classify a connection or login error from imapflow / nodemailer / node:net. */
export function classifyMailConnectError(err: unknown): MailConnectReason {
    if (err instanceof ImapConfigError) return "host_refused";
    const e = (err ?? {}) as { code?: unknown; authenticationFailed?: unknown; message?: unknown; responseCode?: unknown };
    const code = typeof e.code === "string" ? e.code : "";
    const message = typeof e.message === "string" ? e.message : "";
    if (e.authenticationFailed === true || code === "EAUTH" || /AUTHENTICATIONFAILED|invalid credentials|authentication failed|login failed/i.test(message)) {
        return "auth_failed";
    }
    if (code === "ENOTFOUND" || code === "EAI_AGAIN" || code === "EAI_NONAME" || code === "EDNS") return "host_not_found";
    if (code === "ECONNREFUSED") return "refused";
    if (/TIMEOUT|TIMEDOUT/i.test(code)) return "timeout";
    if (
        code.startsWith("ERR_SSL") ||
        code.startsWith("ERR_TLS") ||
        /CERT|SELF_SIGNED|UNABLE_TO_VERIFY|STARTTLS|ETLS/i.test(code) ||
        /certificate|\bTLS\b|\bSSL\b|STARTTLS/i.test(message)
    ) {
        return "tls_failed";
    }
    if (["EHOSTUNREACH", "ENETUNREACH", "ECONNRESET", "EPIPE", "NoConnection", "EConnectionClosed", "ESOCKET", "ECONNECTION"].includes(code)) {
        return "unreachable";
    }
    return "failed";
}
