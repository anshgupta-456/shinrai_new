/**
 * mailHostGuard.ts — refuse a mail server whose NAME resolves to a never-legitimate address.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * imapConfig.ts (pure) refuses loopback, link-local and unspecified IP literals. A name was never resolved, so
 * `localhost` — or any name pointing at 127.0.0.1 or the cloud-metadata address 169.254.169.254 — went through,
 * and the connect route returns the connection error, which makes an internal port probe-able by name. This
 * resolves every address of the name at connect time and refuses the same ranges (IPv4 and IPv6, including
 * IPv4-mapped IPv6). RFC1918 stays allowed: on-prem mail servers live there.
 *
 * Checked when an account is connected AND again before every sync (imapClient.ts) and every SMTP send
 * (emailExecutors.ts), so a name that later re-points (DNS rebinding) is refused on its next use. The narrow window
 * between this lookup and the client's own lookup remains. SHINRAI_MAIL_ALLOW_LOOPBACK=1 allows loopback (never
 * link-local) for a local test server only.
 */
import { lookup as dnsLookup } from "node:dns/promises";
import { ImapConfigError } from "./imapConfig.ts";

export class MailHostRefused extends ImapConfigError {}

type Lookup = (host: string) => Promise<Array<{ address: string; family: number }>>;

const defaultLookup: Lookup = (host) => dnsLookup(host, { all: true, verbatim: true });

function v4Kind(address: string): "loopback" | "link-local" | "unspecified" | null {
    const [a, b] = address.split(".").map(Number);
    if (a === 127) return "loopback";
    if (a === 169 && b === 254) return "link-local";
    if (a === 0) return "unspecified";
    return null;
}

function addressKind(address: string): "loopback" | "link-local" | "unspecified" | null {
    const lower = address.toLowerCase();
    if (!lower.includes(":")) return v4Kind(lower);
    const mapped = /^::ffff:(\d+\.\d+\.\d+\.\d+)$/.exec(lower);
    if (mapped) return v4Kind(mapped[1]);
    if (lower === "::1") return "loopback";
    if (lower === "::") return "unspecified";
    if (/^fe[89ab][0-9a-f]:/.test(lower)) return "link-local";
    return null;
}

export async function assertMailHostAllowed(
    host: string,
    field: string,
    opts: { lookup?: Lookup; env?: NodeJS.ProcessEnv } = {},
): Promise<void> {
    const env = opts.env ?? process.env;
    let addresses: Array<{ address: string }>;
    try {
        addresses = await (opts.lookup ?? defaultLookup)(host);
    } catch {
        return; // unresolvable: the connection test fails on it and says so
    }
    for (const { address } of addresses) {
        const kind = addressKind(address);
        if (kind === null) continue;
        if (kind === "loopback" && env.SHINRAI_MAIL_ALLOW_LOOPBACK === "1") continue;
        throw new MailHostRefused(`${field} resolves to a disallowed (${kind}) address`, "host_invalid");
    }
}
