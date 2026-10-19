// An in-memory IMAP mailbox standing in for the `imapflow` package (see _imapflow-hook.mjs).
//
// It implements only what src/lib/imap/imapClient.ts calls — connect, mailboxOpen, getMailboxLock, fetch, logout —
// but it is deliberately faithful to the parts of RFC 3501 that bite:
//
//   * `n:*` ALWAYS matches the highest message, even when n is above it: `*` means "the largest number in use",
//     and a range whose ends are in either order is the same range, so `UID 6:*` with nothing above 5 is `5:6`
//     and returns UID 5. A poller that asks for "everything after my cursor" therefore gets the newest message
//     back on every tick when there is no new mail.
//   * sequence numbers are 1-based positions; UIDs only ever grow within one UIDVALIDITY.
//
// What it does NOT model: the protocol itself (TLS, STARTTLS, LOGIN/AUTHENTICATE, literals). Those are imapflow's
// job and were in use before the email-ingest hooks existed; the tests that use this stub prove OUR code against
// a mailbox, not the library's wire handling.

export const mailbox = {
    users: new Map(), // username -> password
    uidValidity: 1n,
    messages: [], // { uid, source: Buffer }, ascending uid
    connectError: null, // when set, connect() rejects with this message
    log: [], // "connect <user>", "open INBOX", "fetch uid 4:*", "logout"
};

export function reset() {
    mailbox.users.clear();
    mailbox.uidValidity = 1n;
    mailbox.messages.length = 0;
    mailbox.connectError = null;
    mailbox.log.length = 0;
}

/** Append a raw RFC 822 message; returns its UID. */
export function addMessage(source) {
    const uid = (mailbox.messages.at(-1)?.uid ?? 0) + 1;
    mailbox.messages.push({ uid, source: Buffer.from(source) });
    return uid;
}

/** A message whose bytes cannot be parsed at all (the parser is handed something that is not a message). */
export function addPoison() {
    const uid = (mailbox.messages.at(-1)?.uid ?? 0) + 1;
    mailbox.messages.push({ uid, source: Buffer.alloc(0), poison: true });
    return uid;
}

/** "a:b" / "n" / "a,b:c" against the highest number in use; `*` is that highest number. Returns [lo, hi] pairs. */
function parseSet(set, max) {
    const num = (x) => (x === "*" ? max : Number(x));
    return String(set)
        .split(",")
        .map((part) => {
            const [a, b = a] = part.split(":");
            const x = num(a);
            const y = num(b);
            return [Math.min(x, y), Math.max(x, y)];
        });
}

export class ImapFlow {
    constructor(opts) {
        this.opts = opts;
        this.mailbox = null;
    }

    async connect() {
        if (mailbox.connectError) throw new Error(mailbox.connectError);
        const user = this.opts?.auth?.user;
        if (mailbox.users.get(user) !== this.opts?.auth?.pass) {
            const err = new Error("Invalid credentials");
            err.authenticationFailed = true;
            throw err;
        }
        mailbox.log.push(`connect ${user}`);
    }

    async mailboxOpen(path) {
        mailbox.log.push(`open ${path}`);
        const top = mailbox.messages.at(-1)?.uid ?? 0;
        this.mailbox = { path, exists: mailbox.messages.length, uidValidity: mailbox.uidValidity, uidNext: top + 1 };
        return this.mailbox;
    }

    async getMailboxLock(path) {
        await this.mailboxOpen(path);
        return { release() {} };
    }

    async *fetch(range, _query, options = {}) {
        if (!this.mailbox) return;
        let byUid = Boolean(options.uid);
        let set;
        if (typeof range === "string" || typeof range === "number") {
            set = String(range);
        } else if (range && typeof range === "object" && Object.keys(range).length === 1 && range.uid) {
            // imapflow turns {uid: "6:*"} into a plain UID FETCH
            set = String(range.uid);
            byUid = true;
        } else {
            throw new Error(`imapflow stub: unsupported range ${JSON.stringify(range)}`);
        }
        mailbox.log.push(`fetch ${byUid ? "uid" : "seq"} ${set}`);

        const numbered = mailbox.messages.map((m, i) => ({ n: byUid ? m.uid : i + 1, m, seq: i + 1 }));
        const max = numbered.at(-1)?.n ?? 0;
        const ranges = parseSet(set, max);
        for (const { n, m, seq } of numbered) {
            if (ranges.some(([lo, hi]) => n >= lo && n <= hi)) {
                yield { seq, uid: m.uid, source: m.poison ? { not: "a message" } : Buffer.from(m.source) };
            }
        }
    }

    async logout() {
        mailbox.log.push("logout");
    }
}
