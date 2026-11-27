/**
 * projects/match.ts — does this item belong to this project, how sure, and why. Pure: no database, no network.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Each signal gives a score 0..1 and a reason a person can read; they combine as 1 − Π(1 − s). Thresholds and
 * weights are in docs/PROJECTS-PLAN.md and here, once:
 *   follows its parent (attachment of a project thread / file shared in a project meeting)   1.0 / 0.95
 *   the project's name or a keyword in the title                                              0.9
 *   … only in the text                                                                         0.6
 *   a GENERIC word (in more than GENERIC_AT subjects / file names) in the title / only the text 0.6 / 0.35
 *     (not in mail the user sent or a chat they started: a word they wrote themselves was chosen deliberately)
 *   a mailing (newsletter, job alert, digest) is capped at BULK_CAP — not even suggested — unless it follows its
 *   parent or involves one of the project's listed people (measured 2026-11-23: "internship" filed ~250 job alerts)
 *   a participant listed in the project's people                                               0.8
 *   a participant seen in ≥ 2 of the project's items (never the user's own address, no no-reply senders)   0.5
 *   … else a participant from an organisation the user wrote to in the project's mail (no no-reply senders)  0.6
 *     (measured 2026-11-26: Lyzr's rejection came from janani@lyzr.com in a thread of its own, answering an application
 *     to hiring@lyzr.ai; across the mailbox the rule found 6 threads, all about the project)
 *   Brain match (reranker score of the project's words over the item's text)                   ≤ 0.7
 *   model check (only between 0.45 and 0.75): yes                                              0.85
 */
import type { CatalogItem } from "./catalog.ts";
import type { ItemSource } from "./store.ts";

export const ADD_AT = 0.8;
export const SUGGEST_AT = 0.5;
export const MODEL_BAND: readonly [number, number] = [0.45, 0.75];
/** A word in more than this many thread subjects and file names is generic. */
export const GENERIC_AT = 25;
/**
 * The most a mailing scores on words, the Brain or the model alone: below SUGGEST_AT, so it is not even suggested.
 * Measured 2026-11-23: at 0.6 (a suggestion) a project with the word "internship" suggested ~300 job alerts, which
 * buried the few suggestions worth reading. A mailing joins a project through its parent or a listed person.
 */
export const BULK_CAP = 0.45;

export type ProjectProfile = {
    name: string;
    keywords: string[];
    people: string[];
    /** Items already in the project, "kind:id" → title. */
    members: Map<string, string>;
    /** Addresses seen in the project's items → how many items. */
    memberPeople: Map<string, number>;
    /** Organisations the user wrote to in the project's mail (orgOf) → one address they wrote to there. */
    writtenTo: Map<string, string>;
};

export type MatchContext = {
    /** The user's own mailbox addresses: never evidence of anything. */
    ownAddresses: Set<string>;
    /** file_id → meeting ids it was shared in. */
    sharedIn: Map<string, string[]>;
    /** Brain reranker score of this project's words over this item's text, when it was asked. */
    brainScore?: number;
    /** The project's words that are generic in this mailbox (lower-cased). */
    genericTerms?: Set<string>;
};

export type Signal = { score: number; reason: string; source: Exclude<ItemSource, "manual"> };
export type Match = { score: number; source: Exclude<ItemSource, "manual">; reasons: string[]; signals: Signal[] };

const key = (kind: string, id: string) => `${kind}:${id}`;

const NO_REPLY = /^(no-?reply|do-?not-?reply|donotreply|notifications?|mailer-daemon|postmaster|bounce[s]?|alerts?|news(letter)?|info|support|hello)([+._-].*)?@/i;
const CJK = /[぀-ヿ㐀-鿿가-힯]/;

/** Is `term` in `text`? Latin terms match whole words (an optional plural "s"); CJK terms match as substrings. */
export function mentions(text: string, term: string): boolean {
    const t = term.trim();
    if (!t) return false;
    if (CJK.test(t)) return t.length >= 2 && text.includes(t);
    if (t.length < 3) return false;
    const escaped = t.toLowerCase().replace(/[.*+?^${}()|[\]\\]/g, "\\$&").replace(/\s+/g, "\\s+");
    return new RegExp(`(^|[^\\p{L}\\p{N}])${escaped}s?(?=$|[^\\p{L}\\p{N}])`, "iu").test(text.toLowerCase());
}

/** Mail services anyone can have an address at: sharing one says nothing about who a person works for. */
const SHARED_MAIL = new Set([
    "gmail", "googlemail", "outlook", "hotmail", "live", "msn", "yahoo", "ymail", "icloud", "mac", "proton", "protonmail",
    "zoho", "zohomail", "rediffmail", "rediff", "aol", "gmx", "yandex", "mail", "inbox", "fastmail", "tutanota", "naver",
]);
/** Second-level names under a two-letter country code: x.co.in, x.ac.jp, x.com.au. */
const UNDER_COUNTRY = new Set(["co", "com", "ac", "or", "ne", "go", "org", "net", "gov", "edu", "ltd", "plc"]);

/**
 * The organisation an address belongs to: its domain's own name, without subdomains or the suffix — hiring@lyzr.ai and
 * janani@lyzr.com are both "lyzr", team@yudi.co.in is "yudi". Null for a shared mail service, or a name too short to
 * mean anything.
 */
export function orgOf(address: string): string | null {
    const at = address.lastIndexOf("@");
    if (at < 1) return null;
    const parts = address.slice(at + 1).toLowerCase().split(".").filter(Boolean);
    if (parts.length < 2) return null;
    let i = parts.length - 2;
    if (parts.length >= 3 && parts[parts.length - 1]!.length === 2 && UNDER_COUNTRY.has(parts[i]!)) i -= 1;
    const name = parts[i]!;
    return name.length < 3 || SHARED_MAIL.has(name) ? null : name;
}

/** The project's words: its name, then its keywords; once each. */
export function projectTerms(p: Pick<ProjectProfile, "name" | "keywords">): string[] {
    const out: string[] = [];
    for (const t of [p.name, ...p.keywords]) {
        const s = t.trim();
        if (s && !out.some((o) => o.toLowerCase() === s.toLowerCase())) out.push(s);
    }
    return out;
}

/**
 * Map a reranker score to a Brain signal: a strong match is evidence, never proof on its own. GBrain's scores are the
 * bge-reranker's raw values, not 0..1 — measured 2026-11-23 on the live mailbox for "internship interview": the
 * interview threads 2.6 / 2.3 / 1.6, an internship programme PDF 0.76, a course newsletter 0.47, a job-alert digest
 * −0.50; an unrelated query's best hit −2.2.
 */
export function brainSignal(score: number | undefined): number {
    if (typeof score !== "number" || !Number.isFinite(score)) return 0;
    if (score >= 2) return 0.7;
    if (score >= 1) return 0.55;
    if (score >= 0.3) return 0.35;
    return 0;
}

export function combine(scores: number[]): number {
    let miss = 1;
    for (const s of scores) miss *= 1 - Math.min(Math.max(s, 0), 1);
    return Math.round((1 - miss) * 1000) / 1000;
}

export function matchItem(project: ProjectProfile, item: CatalogItem, ctx: MatchContext): Match {
    const signals: Signal[] = [];

    // 1. follows its parent
    if (item.parent && project.members.has(key(item.parent.kind, item.parent.id))) {
        const parentTitle = project.members.get(key(item.parent.kind, item.parent.id)) ?? "";
        signals.push({ score: 1, source: "follow", reason: `attachment of ‘${parentTitle.slice(0, 80)}’` });
    }
    if (item.kind === "file") {
        for (const mid of ctx.sharedIn.get(item.id) ?? []) {
            if (project.members.has(key("meeting", mid))) {
                signals.push({ score: 0.95, source: "follow", reason: `shared in ‘${(project.members.get(key("meeting", mid)) ?? "").slice(0, 80)}’` });
                break;
            }
        }
    }

    // 2. the project's words — strongest place only, once per term, at most two terms reported
    let termHits = 0;
    for (const term of projectTerms(project)) {
        if (termHits >= 2) break;
        // A generic word counts for less — except in what the user wrote: there it was chosen deliberately.
        const generic = !item.mine && ctx.genericTerms?.has(term.toLowerCase()) === true;
        if (mentions(item.title, term)) {
            signals.push({ score: generic ? 0.6 : 0.9, source: "rule", reason: `mentions ‘${term}’` });
            termHits += 1;
        } else if (mentions(item.text, term)) {
            signals.push({ score: generic ? 0.35 : 0.6, source: "rule", reason: `mentions ‘${term}’ in the text` });
            termHits += 1;
        }
    }

    // 3. people
    const people = item.people.filter((a) => !ctx.ownAddresses.has(a));
    const listed = people.find((a) => project.people.includes(a));
    if (listed) {
        signals.push({ score: 0.8, source: "rule", reason: `with ${listed}` });
    } else {
        let known = false;
        for (const a of people) {
            const n = project.memberPeople.get(a) ?? 0;
            if (n >= 2 && !NO_REPLY.test(a)) {
                signals.push({ score: 0.5, source: "rule", reason: `${a} is in ${n} items of this project` });
                known = true;
                break;
            }
        }
        // Their organisation: a company answers an application from another address, in a thread of its own.
        for (const a of known ? [] : people) {
            if (NO_REPLY.test(a)) continue;
            const org = orgOf(a);
            const wrote = org ? project.writtenTo.get(org) : undefined;
            if (wrote) {
                signals.push({ score: 0.6, source: "rule", reason: `from ${a.slice(a.lastIndexOf("@") + 1)}: you wrote to ${wrote} in this project` });
                break;
            }
        }
    }

    // 4. Brain
    const b = brainSignal(ctx.brainScore);
    if (b > 0) signals.push({ score: b, source: "brain", reason: "content matches the project" });

    signals.sort((x, y) => y.score - x.score);
    let score = combine(signals.map((s) => s.score));
    const reasons = signals.slice(0, 3).map((s) => s.reason);
    // A mailing is never filed on words alone: only its parent or a listed person makes it the project's.
    if (item.bulk && score > BULK_CAP && !signals.some((s) => s.source === "follow" || s.reason.startsWith("with "))) {
        score = BULK_CAP;
        reasons.push("a mailing: not filed on words alone");
    }
    return { score, source: signals[0]?.source ?? "rule", reasons: reasons.slice(0, 4), signals };
}

/**
 * The profile of a project from its row and its current items (with the catalog rows of those items), and the addresses
 * the user wrote to in the project's mail (catalog.addressesWrittenTo).
 */
export function buildProfile(
    p: { name: string; keywords: string[]; people: string[] },
    memberItems: CatalogItem[],
    ownAddresses: Set<string>,
    wroteTo: string[] = [],
): ProjectProfile {
    const members = new Map<string, string>();
    const memberPeople = new Map<string, number>();
    for (const it of memberItems) {
        members.set(key(it.kind, it.id), it.title);
        for (const a of new Set(it.people)) {
            if (ownAddresses.has(a)) continue;
            memberPeople.set(a, (memberPeople.get(a) ?? 0) + 1);
        }
    }
    const writtenTo = new Map<string, string>();
    for (const a of wroteTo) {
        const org = orgOf(a);
        if (org && !ownAddresses.has(a) && !writtenTo.has(org)) writtenTo.set(org, a);
    }
    return { name: p.name, keywords: p.keywords, people: p.people, members, memberPeople, writtenTo };
}
