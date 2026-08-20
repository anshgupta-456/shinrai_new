/**
 * Product sidecar probes. These are not Spark residents. Fail-soft, short timeout —
 * for /health only. Runtime URLs are unchanged (chat, ingest, Factory API, SearXNG).
 */

export type SidecarProbe = {
    configured: boolean;
    reachable: boolean;
    engine: string;
};

export type SidecarId =
    | "ocr"
    | "asr"
    | "hermes"
    | "ingest"
    | "search"
    | "render"
    | "compile"
    | "hermes-education"
    | "hermes-factory";

async function probe(
    url: string | undefined,
    engine: string,
    healthPath = "/health",
): Promise<SidecarProbe> {
    const base = (url || "")
        .trim()
        .replace(/\/+$/, "")
        .replace(/\/v1\/parse$/i, "")
        .replace(/\/v1\/runs$/i, "")
        .replace(/\/ingest$/i, "")
        .replace(/\/search$/i, "")
        .replace(/\/render$/i, "")
        .replace(/\/compile$/i, "");
    if (!base) return { configured: false, reachable: false, engine };
    const path = healthPath.startsWith("/") ? healthPath : `/${healthPath}`;
    try {
        const res = await fetch(`${base}${path}`, { signal: AbortSignal.timeout(2_000) });
        return { configured: true, reachable: res.ok, engine };
    } catch {
        return { configured: true, reachable: false, engine };
    }
}

export async function productSidecarHealth(
    env: NodeJS.ProcessEnv = process.env,
): Promise<Record<SidecarId, SidecarProbe>> {
    const asrEngine = (env.SHINRAI_ASR_ENGINE || "auto").trim().toLowerCase() || "auto";
    const [ocr, asr, hermes, ingest, search, render, compile, hermesEducation, hermesFactory] =
        await Promise.all([
            probe(env.SHINRAI_UNLIMITED_OCR_URL || env.SIL_PRODUCT_OCR_URL, "unlimited-ocr"),
            probe(env.SHINRAI_ASR_URL, asrEngine === "spark" ? "spark" : "sidecar"),
            probe(env.SHINRAI_AGENT_RUNTIME_URL_CORPORATE, "shinrai-hermes"),
            probe(env.SHINRAI_INGEST_URL, "shinrai-ingest"),
            probe(env.SEARXNG_URL, "searxng", "/healthz"),
            probe(env.FACTORY_RENDER_URL, "factory-render"),
            probe(env.FACTORY_COMPILE_URL, "factory-compile"),
            probe(env.SHINRAI_AGENT_RUNTIME_URL_EDUCATION, "shinrai-hermes-education"),
            probe(env.SHINRAI_AGENT_RUNTIME_URL_FACTORY, "shinrai-hermes-factory"),
        ]);
    return {
        ocr,
        asr,
        hermes,
        ingest,
        search,
        render,
        compile,
        "hermes-education": hermesEducation,
        "hermes-factory": hermesFactory,
    };
}
