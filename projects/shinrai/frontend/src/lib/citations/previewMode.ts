/**
 * What the citation preview shows under a source's excerpt, decided from the stored original.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * `null` means Core holds no original for that document — most often a file deleted after the answer cited it. That is "missing",
 * never "PDF only": telling the user the file is in the wrong format when it is gone sends them looking for a file that is not there.
 */
export type CitationPreviewMode = "pdf" | "text" | "missing" | "unavailable";

export interface StoredOriginal {
    /** The response's content type. */
    type: string;
    /** The bytes start with "%PDF". */
    pdfMagic: boolean;
}

const TEXT_NAME_RE = /\.(txt|md|csv|json|log)$/i;

export function citationPreviewMode(original: StoredOriginal | null, title?: string): CitationPreviewMode {
    if (original === null) return "missing";
    if (original.pdfMagic || original.type === "application/pdf") return "pdf";
    if (original.type.startsWith("text/") || (title !== undefined && TEXT_NAME_RE.test(title))) return "text";
    return "unavailable";
}
