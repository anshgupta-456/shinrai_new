/** Parse "Display Name <email@host>" → a human sender label for list rows. */
export function parseSenderName(from: string): string {
    const trimmed = from.trim();
    if (!trimmed) return "—";
    const angle = trimmed.match(/^(.+?)\s*<[^>]+>$/);
    if (angle) {
        return angle[1].replace(/^["']|["']$/g, "").trim() || trimmed;
    }
    if (trimmed.includes("@")) {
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

/** Human-readable attachment size for Gmail-style chips. */
export function formatFileSize(bytes: number): string {
    if (!bytes || bytes < 0) return "";
    if (bytes < 1024) return `${bytes} B`;
    if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(bytes < 10_240 ? 1 : 0)} KB`;
    return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}
