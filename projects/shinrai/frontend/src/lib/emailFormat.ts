/**
 * The address a From header is really from, lower-cased: the Core BE's bareAddress (BE lib/google/triage.ts), line
 * for line, so the UI reads a header the way the server does (tests/unit/sender_address.test.mts holds the two
 * together). The display name is the sender's to write and can hold an address of its own: `"<ceo@acme.co.jp>"
 * <mallory@evil.example>` is never ceo@…, and since it names two addresses it is nobody. Quoted names and (comments)
 * are taken out. A quoted local
 * part that carries another address (`"<ceo@acme.co.jp>"@evil.example`), two <…> with an address, a list with more
 * than one, two addresses in one <…>, or a quote or comment that never closes names no single mailbox: "" (nobody).
 * The whole value is also read as plain text, quotes and comments ignored (a decoded display name can move them): more
 * than one distinct address anywhere in it, or an `@` beside the chosen <…>, is nobody too.
 */
export function bareAddress(from: string): string {
    let s = "";
    let depth = 0; // open (comment) levels
    let inAngle = false;
    const commas: number[] = []; // where in `s` a comma separates list entries (outside <…>, quotes and comments)
    for (let i = 0; i < from.length; i++) {
        const c = from[i];
        if (depth > 0) {
            if (c === "\\") i++;
            else if (c === "(") depth++;
            else if (c === ")" && --depth === 0) s += " ";
        } else if (c === "(") {
            depth = 1;
        } else if (c === '"') {
            let j = i + 1;
            while (j < from.length && from[j] !== '"') j += from[j] === "\\" ? 2 : 1;
            if (j >= from.length) return "";
            if (/^\s*@/.test(from.slice(j + 1, j + 65))) {
                // A quoted local part belongs to the address, unless it carries another one.
                const quoted = from.slice(i, j + 1);
                if (/[<>@]/.test(quoted.slice(1, -1))) return "";
                s += quoted;
            } else {
                s += " ";
            }
            i = j;
        } else {
            if (c === "<") inAngle = true;
            else if (c === ">") inAngle = false;
            else if (c === "," && !inAngle) commas.push(s.length);
            s += c;
        }
    }
    if (depth > 0) return "";
    if (commas.length > 0) {
        // A list is one sender only when exactly one of its entries holds an address.
        const entries = [...commas, s.length].map((end, k) => s.slice(k === 0 ? 0 : commas[k - 1] + 1, end));
        const addressed = entries.filter((e) => e.includes("@"));
        if (addressed.length !== 1) return "";
        s = addressed[0];
    }
    const angles = [...s.matchAll(/<([^<>]*)>/g)];
    const named = angles.filter((m) => m[1].includes("@"));
    if (named.length > 1) return "";
    const chosen = named[0] ?? (angles.length === 1 ? angles[0] : undefined);
    // `<a@x.jp> b@y.jp`: an `@` beside the chosen <…> is an address the header names as well — unless what stands there
    // is that very address (`a@x.jp <a@x.jp>`: a display name written as the address, without its quotes).
    if (chosen) {
        const at = chosen.index ?? 0;
        const beside = `${s.slice(0, at)} ${s.slice(at + chosen[0].length)}`.trim();
        if (beside.includes("@") && beside.toLowerCase() !== chosen[1].trim().toLowerCase()) return "";
    }
    const address = (chosen ? chosen[1] : s).trim().toLowerCase();
    // `<attacker@evil.example, owner@acme.co.jp>`: one <…>, two addresses.
    if (address.indexOf("@") !== address.lastIndexOf("@")) return "";
    // The whole value as plain text: a <…> holding an `@` is one address, and every other `@` is the run of characters
    // around it, cut at a space and at <>,;"@ (on the left at a comment's parentheses too). A domain is not cut at "(", nor
    // at a space before "." or "(": obsolete syntax lets it go on, and `x@acme.co.jp (c).evil.example` is not at acme.co.jp.
    const LEFT_STOP = /[\s<>()",;@]/u;
    const RIGHT_STOP = /[\s<>)",;@]/u;
    const SPACE = /\s/u;
    const spans = [...from.matchAll(/<([^<>]*)>/g)];
    const found = new Set(spans.filter((m) => m[1].includes("@")).map((m) => m[1].trim().toLowerCase()));
    let span = 0; // the first <…> that does not end before the `@` at `at`
    for (let at = from.indexOf("@"); at >= 0 && found.size <= 1; at = from.indexOf("@", at + 1)) {
        while (span < spans.length && (spans[span].index ?? 0) + spans[span][0].length <= at) span++;
        if (span < spans.length && (spans[span].index ?? 0) < at) continue; // inside that <…>: counted with it
        let start = at;
        while (start > 0 && !LEFT_STOP.test(from[start - 1])) start--;
        let end = at + 1;
        for (;;) {
            while (end < from.length && !RIGHT_STOP.test(from[end])) end++;
            let next = end;
            while (next < from.length && SPACE.test(from[next])) next++;
            if (next === end || next >= from.length || (from[next] !== "." && from[next] !== "(")) break;
            end = next;
        }
        if (start === at && end === at + 1 && atStandsAlone(at)) continue;
        found.add(from.slice(start, end).toLowerCase());
    }
    return found.size > 1 ? "" : address;

    // An `@` with a space on each side and no dot in the word after it (`"Taro Yamada @ Acme"`) is a display name's way
    // of saying where someone works, not an address: no mail can come from a domain without a dot. A dot anywhere up to
    // the next <>,;"@ keeps it an address (`x @ evil.example`, `x @ evil (c).example`: obsolete syntax lets spaces and
    // comments in). An `@handle` or a `name@` stays an address: a quoted local part ends right before its `@`.
    function atStandsAlone(at: number): boolean {
        if (!SPACE.test(from[at - 1] ?? "") || !SPACE.test(from[at + 1] ?? "")) return false;
        let end = at + 1;
        while (end < from.length && !/[<>,;"@]/u.test(from[end])) end++;
        return !from.slice(at + 1, end).includes(".");
    }
}

/**
 * A sender as a header line shows it: the display name, and beside it the address the mail is really from whenever
 * the name does not already say exactly that. A From that names no single mailbox has no address to show, so the
 * name is the header as written: nothing in it hides behind a display name.
 */
export function headerSender(from: string, name: string): { name: string; email: string } {
    const email = bareAddress(from);
    if (email === "") return { name: from.trim(), email: "" };
    const shown = name.trim().toLowerCase();
    return { name, email: shown === email || shown.endsWith(`<${email}>`) ? "" : email };
}

/**
 * A name written to look like an address: an `@`, or a full-width ＠ or small ﹫ that reads as one (NFKC folds both).
 */
function looksLikeAddress(name: string): boolean {
    return name.normalize("NFKC").includes("@");
}

/**
 * A list row's sender from the page's display name: the name alone, unless it looks like an address the mail is not
 * from (`"ceo＠acme.co.jp" <mallory@evil.example>`), then the real address beside it; no single mailbox: as written.
 */
export function listSender(from: string, name: string): string {
    const sender = headerSender(from, name);
    return sender.email && looksLikeAddress(sender.name) ? `"${sender.name}" <${sender.email}>` : sender.name;
}

/** "Re: <subject>" for a reply, once: a subject that already starts with Re: is kept. */
export function replySubject(subject: string): string {
    const s = subject.trim();
    return /^re:/i.test(s) ? s : `Re: ${s || "(no subject)"}`;
}

/**
 * Parse "Display Name <email@host>" → a human sender label for list rows. A display name written to look like an
 * address is never shown alone: the address the mail is really from goes beside it (`"ceo＠acme.co.jp"
 * <mallory@evil.example>`), and a From that names no single mailbox (`"ceo@acme.co.jp" <mallory@evil.example>`) is
 * shown as written.
 */
export function parseSenderName(from: string): string {
    const trimmed = from.trim();
    if (!trimmed) return "—";
    const address = bareAddress(trimmed);
    const angle = trimmed.match(/^(.+?)\s*<[^>]+>$/);
    if (angle) {
        const name = angle[1].replace(/^["']|["']$/g, "").trim();
        if (!name) return trimmed;
        if (!looksLikeAddress(name) || name.toLowerCase() === address) return name;
        return address ? `"${name}" <${address}>` : trimmed;
    }
    if (trimmed.includes("@")) {
        // The label is read off the From as written only while every address in it is the sender's own: a list, a second
        // address in a comment or a <…>, or one hidden in a quoted local part is shown as written.
        const tokens = trimmed.match(/[^\s<>()"',]+@[^\s<>()"',]+/g) ?? [];
        const unclear = address === "" ? /[<>()",]/.test(trimmed) : tokens.some((a) => a.toLowerCase() !== address);
        if (unclear) return trimmed;
        const local = trimmed.split("@")[0] ?? trimmed;
        return local.replace(/[._]/g, " ").replace(/\b\w/g, (c) => c.toUpperCase());
    }
    return trimmed;
}

export function senderInitial(from: string): string {
    const name = parseSenderName(from);
    const ch = name.replace(/[^\p{L}\p{N}]/gu, "").charAt(0);
    return (ch || name.charAt(0) || "?").toUpperCase();
}

/** Apple Mail / Outlook-style relative dates in the inbox list. */
export function formatInboxDate(iso: string, locale: "en" | "ja"): string {
    const d = new Date(iso);
    if (Number.isNaN(d.getTime())) return "";
    const loc = locale === "ja" ? "ja-JP" : "en-US";
    const now = new Date();
    const startOfToday = new Date(now.getFullYear(), now.getMonth(), now.getDate());
    const startOfWeek = new Date(startOfToday);
    startOfWeek.setDate(startOfWeek.getDate() - startOfWeek.getDay());
    if (d >= startOfToday) {
        return d.toLocaleTimeString(loc, { hour: "numeric", minute: "2-digit" });
    }
    if (d >= startOfWeek) {
        return d.toLocaleDateString(loc, { weekday: "short" });
    }
    if (d.getFullYear() === now.getFullYear()) {
        return d.toLocaleDateString(loc, { month: "short", day: "numeric" });
    }
    return d.toLocaleDateString(loc, { month: "short", day: "numeric", year: "numeric" });
}

/**
 * A stored instant (`2026-11-22T09:30:00.000Z`) shown in the user's own time zone:
 * "Nov 22, 3:00 PM" / "11月22日 15:00". Core keeps every instant in UTC, so cutting
 * the string (`slice(0, 16)`) showed the UTC clock — a 15:00 meeting in India read
 * "09:30". A bare date (an all-day event) has no time zone and is shown as it is,
 * never pushed through `new Date()`, which would read it as UTC midnight and move
 * it to the previous day west of Greenwich. `timeZone` exists for tests.
 */
export function formatLocalDateTime(value: string, locale: "en" | "ja", timeZone?: string): string {
    const s = (value ?? "").trim();
    if (s === "") return "";
    if (/^\d{4}-\d{2}-\d{2}$/.test(s)) return s;
    const d = new Date(s);
    if (Number.isNaN(d.getTime())) return s;
    const loc = locale === "ja" ? "ja-JP" : "en-US";
    const zone = timeZone ? { timeZone } : {};
    const year = (x: Date) => Number(new Intl.DateTimeFormat("en-US", { year: "numeric", ...zone }).format(x));
    const sameYear = year(d) === year(new Date());
    const date = d.toLocaleDateString(loc, {
        month: "short",
        day: "numeric",
        ...(sameYear ? {} : { year: "numeric" }),
        ...zone,
    });
    const time = d.toLocaleTimeString(loc, {
        hour: locale === "ja" ? "2-digit" : "numeric",
        minute: "2-digit",
        ...zone,
    });
    return locale === "ja" ? `${date} ${time}` : `${date}, ${time}`;
}

/** Human-readable attachment size for Gmail-style chips. */
export function formatFileSize(bytes: number): string {
    if (!bytes || bytes < 0) return "";
    if (bytes < 1024) return `${bytes} B`;
    if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(bytes < 10_240 ? 1 : 0)} KB`;
    return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}
