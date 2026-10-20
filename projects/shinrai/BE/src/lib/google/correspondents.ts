/**
 * correspondents.ts — who does this mailbox's owner actually write to?
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * The strongest evidence that a mail is a PERSON's and waits for an answer is that the owner has written to that
 * person before: a boss, a client, a university office the owner has corresponded with. Wording rules alone cannot see
 * this (a boss rarely writes "thanks" or a question mark), so the smart inbox is given this set as an input.
 *
 * Built from the messages the owner SENT (the store keeps whole threads, so the owner's own messages are in it):
 * every address they wrote to or copied. Pure parsing here; the store read and a short cache are `knownCorrespondents`.
 */

import { bareAddress } from "./triage.ts";

/** Domain of an address, lowercased; empty when there is none. (Not shared with smartInbox.ts: it imports this file.) */
function domainOf(raw: string): string {
    const bare = bareAddress(raw);
    const at = bare.lastIndexOf("@");
    return at < 0 ? "" : bare.slice(at + 1);
}

export interface Correspondents {
    /** Bare, lowercased addresses the owner has written to. */
    addresses: ReadonlySet<string>;
    /** Their organisations' domains, without public mail providers (everyone is at gmail.com). */
    domains: ReadonlySet<string>;
    /** Changes exactly when the set does (a short hash of its members): part of the classification cache key. */
    version: string;
}

export const NO_CORRESPONDENTS: Correspondents = { addresses: new Set(), domains: new Set(), version: "0" };

/** A small stable hash (FNV-1a) of the sorted members: equal sets give equal versions, whatever order they were read in. */
function versionOf(addresses: ReadonlySet<string>): string {
    let h = 0x811c9dc5;
    for (const a of [...addresses].sort()) {
        for (let i = 0; i < a.length; i++) {
            h ^= a.charCodeAt(i);
            h = Math.imul(h, 0x01000193) >>> 0;
        }
        h ^= 0x2c;
        h = Math.imul(h, 0x01000193) >>> 0;
    }
    return `${addresses.size}:${h.toString(16)}`;
}

/** Public mailbox providers: being at one says nothing about who someone works for. */
const PUBLIC_DOMAINS = new Set([
    "gmail.com", "googlemail.com", "yahoo.com", "yahoo.co.in", "yahoo.co.jp", "ymail.com", "outlook.com", "hotmail.com", "live.com",
    "msn.com", "icloud.com", "me.com", "aol.com", "proton.me", "protonmail.com", "gmx.com", "zoho.com", "rediffmail.com",
    "docomo.ne.jp", "ezweb.ne.jp", "softbank.ne.jp", "au.com", "nifty.com", "biglobe.ne.jp",
]);

function jsonArray(raw: string): string[] {
    try {
        const v = JSON.parse(raw || "[]");
        return Array.isArray(v) ? v.filter((x): x is string => typeof x === "string") : [];
    } catch {
        return [];
    }
}

/** Pure: the `to_addrs` / `cc_addrs` JSON strings of the owner's sent messages → the set. The owner's own address is left out. */
export function correspondentsFrom(recipientJson: readonly string[], myAddress: string): Correspondents {
    const me = bareAddress(myAddress);
    const addresses = new Set<string>();
    const domains = new Set<string>();
    for (const json of recipientJson) {
        for (const raw of jsonArray(json)) {
            const addr = bareAddress(raw);
            if (!addr.includes("@") || addr === me) continue;
            addresses.add(addr);
            const domain = domainOf(addr);
            if (domain && !PUBLIC_DOMAINS.has(domain)) domains.add(domain);
        }
    }
    return { addresses, domains, version: versionOf(addresses) };
}

export function isKnownAddress(c: Correspondents | undefined, rawAddress: string): boolean {
    return c !== undefined && c.addresses.has(bareAddress(rawAddress));
}

/** The sender's organisation is one the owner has written to (a different person there than the one they wrote to). */
export function isKnownOrganisation(c: Correspondents | undefined, rawAddress: string): boolean {
    if (c === undefined) return false;
    const domain = domainOf(rawAddress);
    return domain !== "" && c.domains.has(domain);
}

// ── store read with a short cache ───────────────────────────────────────────────────────────────────────────────────

interface ReadHandle {
    listRecipientsOfMessagesFrom(address: string): string[];
}

const CACHE_MS = 60_000;
const cache = new Map<string, { at: number; value: Correspondents }>();

/**
 * The owner's correspondents, cached for a minute per mailbox: the list, the header counts, the briefing and the
 * background drafter all ask on every request, and the set changes only when the owner sends mail. `key` names the
 * mailbox (tenant + product); `now` is injectable for tests.
 */
export function knownCorrespondents(h: ReadHandle, key: string, myAddress: string, now: number = Date.now()): Correspondents {
    if (myAddress === "") return NO_CORRESPONDENTS;
    const cacheKey = `${key}\u0000${bareAddress(myAddress)}`;
    const hit = cache.get(cacheKey);
    if (hit && now - hit.at < CACHE_MS) return hit.value;
    const value = correspondentsFrom(h.listRecipientsOfMessagesFrom(myAddress), myAddress);
    cache.set(cacheKey, { at: now, value });
    return value;
}

/** For tests, and after the owner sends mail. */
export function forgetCorrespondents(): void {
    cache.clear();
}
