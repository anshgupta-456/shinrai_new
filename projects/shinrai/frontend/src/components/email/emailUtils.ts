/** Shared email reader utilities — CSP, HTML iframe srcDoc, search, formatting. */

export const EMAIL_CSP_LOCAL = [
    "default-src 'none'",
    "style-src 'unsafe-inline'",
    "style-src-elem 'unsafe-inline'",
    "img-src data: blob:",
    "font-src data:",
    "media-src data: blob:",
].join("; ");

export const EMAIL_CSP_REMOTE = [
    "default-src 'none'",
    "style-src 'unsafe-inline' https:",
    "style-src-elem 'unsafe-inline' https:",
    "img-src data: blob: https:",
    "font-src data: https:",
    "media-src data: blob: https:",
].join("; ");

export type TriageUrgency = "urgent" | "normal" | "low";

export function looksLikeHtmlBody(text: string): boolean {
    const t = text.trim();
    if (!t) return false;
    if (/<html[\s>]/i.test(t) || /<(table|div|style|body|center)[\s>]/i.test(t)) return true;
    return (t.match(/&#\d+;/g)?.length ?? 0) >= 8;
}

export function decodeHtmlEntities(text: string): string {
    if (typeof document === "undefined") return text;
    const ta = document.createElement("textarea");
    ta.innerHTML = text;
    return ta.value;
}

export function hasRemoteResources(html: string): boolean {
    return (
        /(?:src|href|background)\s*=\s*["']https?:\/\//i.test(html) ||
        /url\s*\(\s*["']?https?:\/\//i.test(html)
    );
}

export function buildEmailSrcDoc(rawHtml: string, _isDark: boolean, allowRemote = false): string {
    const pageBg = "#ffffff";
    const reset =
        "html,body{margin:0;padding:0;width:100%!important;max-width:100%!important;height:auto;min-height:100%;background:" +
        pageBg +
        ";overflow-x:hidden!important;overflow-y:visible;}";
    const responsive =
        "*,*::before,*::after{box-sizing:border-box;}img,video,iframe,svg{max-width:100%!important;height:auto!important;}table{max-width:100%!important;}td,th{max-width:100%!important;word-wrap:break-word;overflow-wrap:anywhere;}@media only screen and (max-width:620px){table,tbody,tr,td,div{width:100%!important;max-width:100%!important;min-width:0!important;}}";
    const skin = `${reset}body{font-family:system-ui,sans-serif;line-height:1.5;color:#1c1917;}a{color:#c45c3e;}`;
    const stripped = rawHtml
        .replace(/<script[\s\S]*?>[\s\S]*?<\/script>/gi, "")
        .replace(/\son\w+\s*=\s*["'][^"']*["']/gi, "")
        .replace(/\sjavascript:/gi, " ")
        .replace(/\bhttp:\/\//gi, "https://");
    const csp = allowRemote ? EMAIL_CSP_REMOTE : EMAIL_CSP_LOCAL;
    return `<meta http-equiv="Content-Security-Policy" content="${csp}"><base target="_blank" rel="noopener noreferrer"><style>${skin}${responsive}</style>${stripped}`;
}

export function readerIframeMinHeight(): number {
    if (typeof window === "undefined") return 280;
    return Math.max(Math.floor(window.innerHeight * 0.35), 200);
}

export function resolvedThemeDark(theme: string): boolean {
    if (theme === "dark") return true;
    if (theme === "light") return false;
    return typeof window !== "undefined" && window.matchMedia("(prefers-color-scheme: dark)").matches;
}

export function isTypingTarget(el: Element | null): boolean {
    if (!el) return false;
    const tag = el.tagName;
    if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT") return true;
    return (el as HTMLElement).isContentEditable;
}

export function isDialogOpen(): boolean {
    return document.querySelector('[role="dialog"]:not([hidden])') !== null;
}

export function threadSearchHaystack(t: { from: string; subject: string; snippet?: string }): string {
    return [t.from, t.subject, t.snippet].filter(Boolean).join("\n");
}

export function threadMatchesQuery(
    t: { from: string; subject: string; snippet?: string },
    query: string,
    locale: string,
): boolean {
    const q = query.trim();
    if (!q) return true;
    const loc = locale === "ja" ? "ja" : "en";
    const needle = q.toLocaleLowerCase(loc);
    const hay = threadSearchHaystack(t).toLocaleLowerCase(loc);
    return hay.includes(needle);
}

export function triageUrgencyLabel(urgency: TriageUrgency, locale: string): string {
    const labels: Record<TriageUrgency, { en: string; ja: string }> = {
        urgent: { en: "Urgent", ja: "緊急" },
        normal: { en: "Normal", ja: "通常" },
        low: { en: "Low", ja: "低" },
    };
    return locale === "ja" ? labels[urgency].ja : labels[urgency].en;
}

export function scrollThreadIntoView(threadId: string) {
    document.getElementById(`email-thread-${threadId}`)?.scrollIntoView({ block: "nearest" });
}

export function forwardSubject(subject: string): string {
    const s = subject.trim();
    if (/^(fwd|fw):/i.test(s)) return s;
    return `Fwd: ${s}`;
}

export function buildForwardBody(thread: {
    messages: Array<{
        from: string;
        date: string;
        subject: string;
        to: string;
        body_text?: string;
    }>;
}): string {
    return thread.messages
        .map((m) => {
            const header =
                `---------- Forwarded message ---------\n` +
                `From: ${m.from}\n` +
                `Date: ${m.date}\n` +
                `Subject: ${m.subject}\n` +
                `To: ${m.to}\n\n`;
            return header + (m.body_text || "").trim();
        })
        .join("\n\n");
}

export function formatPlainBody(text: string): string {
    const decoded = decodeHtmlEntities(text);
    return decoded
        .replace(/\r\n/g, "\n")
        .replace(/[ \t]+\n/g, "\n")
        .replace(/\n{3,}/g, "\n\n")
        .trim();
}

export function measureIframeContent(iframe: HTMLIFrameElement): number {
    try {
        const doc = iframe.contentDocument;
        if (!doc?.body) return readerIframeMinHeight();
        return Math.ceil(
            Math.max(
                doc.documentElement?.scrollHeight ?? 0,
                doc.body.scrollHeight,
                doc.body.offsetHeight,
                80,
            ),
        );
    } catch {
        return readerIframeMinHeight();
    }
}

export function isHtmlOnlyNotice(text: string): boolean {
    if (!text) return false;
    const t = text.toLowerCase();
    return (
        t.includes("html形式") ||
        t.includes("html形式で配信") ||
        t.includes("this email is in html format") ||
        t.includes("this message is in html") ||
        t.includes("こちらのメールはhtml形式") ||
        /visit.*url|下記urlから.*ご覧|please visit the following url/i.test(text)
    );
}
