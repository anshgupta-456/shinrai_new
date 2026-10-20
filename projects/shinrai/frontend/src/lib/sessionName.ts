/**
 * sessionName.ts — the first name to greet someone by, from their login token.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * The token's `name` claim (the account's display name, when it has a real one) wins; otherwise the first part of the email's local part
 * (`ansh.gupta@x` -> "Ansh"); otherwise nothing, and the greeting simply has no name. Display only — never read for access.
 */
export function nameFromToken(token: string): string {
    try {
        const [, payload] = token.split(".");
        if (!payload) return "";
        // atob() gives a string of BYTES; a non-ASCII name (田中) must be decoded as UTF-8 or it arrives as mojibake.
        const bytes = Uint8Array.from(atob(payload.replace(/-/g, "+").replace(/_/g, "/")), (c) => c.charCodeAt(0));
        const claims = JSON.parse(new TextDecoder().decode(bytes)) as { name?: unknown; email?: unknown; sub?: unknown };
        const named = typeof claims.name === "string" ? claims.name.trim() : "";
        if (named) return firstName(named);
        const raw = typeof claims.email === "string" && claims.email ? claims.email : typeof claims.sub === "string" ? claims.sub : "";
        const local = raw.includes("@") ? raw.split("@")[0]! : raw;
        const first = local.split(/[.\-_ ]/)[0] ?? "";
        return first ? first.charAt(0).toUpperCase() + first.slice(1) : "";
    } catch {
        return "";
    }
}

/** "Ansh Gupta" -> "Ansh"; "田中 太郎" -> "田中" (a given name is not guessable, the first word is what was typed first). */
function firstName(full: string): string {
    return full.split(/\s+/)[0] ?? "";
}
