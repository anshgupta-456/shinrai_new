/**
 * Product OCR/ASR sidecar probes (Unlimited-OCR :9010, shinrai-asr :8211).
 * These are not Spark residents. Fail-soft, short timeout — for /health only.
 */

export type SidecarProbe = {
    configured: boolean;
    reachable: boolean;
    engine: string;
};

async function probe(url: string | undefined, engine: string): Promise<SidecarProbe> {
    const base = (url || "").trim().replace(/\/+$/, "").replace(/\/v1\/parse$/i, "");
    if (!base) return { configured: false, reachable: false, engine };
    try {
        const res = await fetch(`${base}/health`, { signal: AbortSignal.timeout(2_000) });
        return { configured: true, reachable: res.ok, engine };
    } catch {
        return { configured: true, reachable: false, engine };
    }
}

export async function productSidecarHealth(env: NodeJS.ProcessEnv = process.env): Promise<{
    ocr: SidecarProbe;
    asr: SidecarProbe;
}> {
    const asrEngine = (env.SHINRAI_ASR_ENGINE || "auto").trim().toLowerCase() || "auto";
    const [ocr, asr] = await Promise.all([
        probe(env.SHINRAI_UNLIMITED_OCR_URL || env.SIL_PRODUCT_OCR_URL, "unlimited-ocr"),
        probe(env.SHINRAI_ASR_URL, asrEngine === "spark" ? "spark" : "sidecar"),
    ]);
    return { ocr, asr };
}
