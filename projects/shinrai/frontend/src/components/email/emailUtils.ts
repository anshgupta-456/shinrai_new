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

/** Attributes that hold a URL (or a list of them): where a script URL can hide. */
const URL_ATTRIBUTES = /\s(href|src|action|formaction|xlink:href|poster|background|data|srcset|ping|codebase|cite|manifest|usemap|longdesc)\s*=\s*("[^"]*"|'[^']*'|[^\s>]*)/gi;

const NAMED_ENTITIES: Record<string, string> = { tab: "", newline: "", colon: ":", lpar: "(", rpar: ")", sol: "/", nbsp: " " };

/** A URL attribute value as a browser would read it: entities decoded, then whitespace and control characters dropped. */
function normalisedUrl(raw: string): string {
    const unquoted = raw.replace(/^["']|["']$/g, "");
    const decoded = unquoted
        .replace(/&#x([0-9a-f]+);?/gi, (_, h: string) => String.fromCodePoint(Math.min(parseInt(h, 16), 0x10ffff)))
        .replace(/&#(\d+);?/g, (_, d: string) => String.fromCodePoint(Math.min(parseInt(d, 10), 0x10ffff)))
        .replace(/&([a-z]+);?/gi, (m, n: string) => (n.toLowerCase() in NAMED_ENTITIES ? NAMED_ENTITIES[n.toLowerCase()]! : m));
    // eslint-disable-next-line no-control-regex
    return decoded.replace(/[\s\u0000-\u001f\u007f-\u009f\u200b-\u200f\u2028\u2029\ufeff]/g, "").toLowerCase();
}

const DANGEROUS_URL = /^(javascript|vbscript|livescript|mocha|data:text\/html|data:text\/xml|data:application|data:image\/svg|data:text\/javascript)/;

/**
 * Email HTML made safe to show. The iframe's sandbox (no scripts, no forms) and its Content-Security-Policy are what really protect
 * the app; this removes the active content as well, so a weakness in either is not the only thing between a hostile email and the
 * reader. Removed: scripts, frames, objects, embeds, forms, <meta> (a refresh tag could send the frame to a phishing page), <base>,
 * <link>; every on…= handler; and any URL attribute that is, once a browser decodes it, a script or a document (javascript:,
 * vbscript:, data:text/html …, however it is spelled with tabs, entities or capitals).
 * Plain https links and images, tables and inline styles — what real mail is made of — are left alone.
 */
export function sanitizeEmailHtml(rawHtml: string): string {
    let html = String(rawHtml ?? "");
    // whole elements, with their content
    html = html.replace(/<\s*(script|style\s+[^>]*type\s*=\s*["']?text\/javascript[^>]*|noscript|template)\b[^>]*>[\s\S]*?<\s*\/\s*(script|style|noscript|template)\s*>/gi, "");
    // an element that is dangerous even without a closing tag. A tag runs to the first `>` NOT inside a quoted attribute value:
    // with `[^>]*` a `>` in an earlier value (`<img alt="a>b" onerror=…>`) hid everything after it from the passes below.
    html = html.replace(/<\s*\/?\s*(script|iframe|frame|frameset|object|embed|applet|form|meta|base|link|portal|dialog|noembed|noframes)\b(?:"[^"]*"|'[^']*'|[^"'>])*>/gi, "");
    // every remaining tag: handlers and script URLs
    html = html.replace(/<[a-z](?:"[^"]*"|'[^']*'|[^"'>])*>/gi, (tag) => {
        // A handler may follow a quoted value with no space between (`src="x"onerror=…`): browsers read it as a new attribute.
        let t = tag.replace(/([\s/"'])on[a-z0-9_:-]+\s*=\s*("[^"]*"|'[^']*'|[^\s>]*)/gi, "$1 ");
        t = t.replace(URL_ATTRIBUTES, (whole, name: string, value: string) => (DANGEROUS_URL.test(normalisedUrl(value)) ? ` ${name}="#"` : whole));
        // a style attribute may carry behaviour (expression(), url(javascript:)) in old engines
        t = t.replace(/\sstyle\s*=\s*("[^"]*"|'[^']*')/gi, (whole, value: string) => (/expression\s*\(|javascript\s*:|behavior\s*:|-moz-binding/i.test(value) ? "" : whole));
        return t;
    });
    // In a browser, finish with the browser's own parser: text patterns cannot see a document the way a browser does (a comment,
    // a <style> or a <textarea> can hide a quote or a `>` from them), so the elements and attributes the browser will actually
    // build are checked as well. Tests and the server have no DOMParser and keep the text passes above.
    return sanitizeWithDom(html) ?? html;
}

/** Elements removed outright in the DOM pass (their content too). */
const DOM_REMOVE = "script,iframe,frame,frameset,object,embed,applet,form,meta,base,link,portal,dialog,noembed,noframes,noscript,template";
/** Attributes whose value is a URL (or can become one through SVG animation). */
const DOM_URL_ATTRIBUTES = new Set([
    "href", "src", "action", "formaction", "xlink:href", "poster", "background", "data", "srcset", "ping", "codebase",
    "cite", "manifest", "usemap", "longdesc", "to", "from", "values", "by",
]);

/** Strip what is active from a parsed document, in place. Returns how many things were removed or rewritten. */
function stripActive(doc: Document): number {
    let changed = 0;
    for (const el of Array.from(doc.querySelectorAll(DOM_REMOVE))) {
        el.remove();
        changed += 1;
    }
    for (const el of Array.from(doc.querySelectorAll("*"))) {
        for (const attr of Array.from(el.attributes)) {
            const name = attr.name.toLowerCase();
            if (name.startsWith("on") || name === "srcdoc") {
                el.removeAttribute(attr.name);
                changed += 1;
            } else if (DOM_URL_ATTRIBUTES.has(name) && DANGEROUS_URL.test(normalisedUrl(attr.value))) {
                el.setAttribute(attr.name, "#");
                changed += 1;
            } else if (name === "style" && /expression\s*\(|javascript\s*:|behavior\s*:|-moz-binding/i.test(attr.value)) {
                el.removeAttribute(attr.name);
                changed += 1;
            }
        }
    }
    return changed;
}

/**
 * The DOM pass: parse into an inert document (nothing runs or loads), strip what is active, serialise. null without a DOMParser.
 * The result is parsed once more, exactly as the reader frame will parse it, and must have nothing left to strip: a namespace
 * trick (a <style> inside <math> or <svg>) can serialise into markup that parses into something different the second time.
 * Such a mail is shown as plain text instead.
 */
function sanitizeWithDom(html: string): string | null {
    if (typeof DOMParser === "undefined") return null;
    const parser = new DOMParser();
    const doc = parser.parseFromString(html, "text/html");
    stripActive(doc);
    const out = doc.head.innerHTML + doc.body.innerHTML;
    const again = parser.parseFromString(out, "text/html");
    if (stripActive(again) === 0) return out;
    const text = (again.body.textContent ?? "").replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
    return `<pre style="white-space:pre-wrap;font-family:inherit">${text}</pre>`;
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
    const stripped = sanitizeEmailHtml(rawHtml).replace(/\bhttp:\/\//gi, "https://");
    const csp = allowRemote ? EMAIL_CSP_REMOTE : EMAIL_CSP_LOCAL;
    return `<meta http-equiv="Content-Security-Policy" content="${csp}"><base target="_blank" rel="noopener noreferrer"><style>${skin}${responsive}</style>${stripped}`;
}

export function readerIframeMinHeight(): number {
    if (typeof window === "undefined") return 280;
    return Math.max(Math.floor(window.innerHeight * 0.35), 200);
}

export function resolvedThemeDark(_theme: string): boolean {
    return false;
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
