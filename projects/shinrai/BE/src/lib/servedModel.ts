/**
 * servedModel.ts — ask an OpenAI-compatible endpoint what it serves.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Three modules used to carry a literal model id as their fallback, so a swap in
 * `deploy/model-plane/bindings.yaml` left them sending a name the engine no longer
 * answered to. On 2026-08-30 one of them was pointed at the Spark GATEWAY ALIAS instead
 * of the engine-served name — two different naming planes that happen to look alike —
 * and every call 404'd. The fail-soft swallowed it, so a whole evaluation cohort quietly
 * measured its baseline twice and the model got the blame for a wiring error.
 *
 * A hardcoded default is what made that possible: it is a guess that looks like a
 * configuration. `GET /v1/models` is the endpoint's own answer to the same question, it
 * costs one cached request, and it cannot go stale against a swap the way a literal does.
 *
 * An explicit env override still wins, because an operator pinning a name during a
 * migration is a legitimate act. What is gone is the SILENT default.
 */

const TTL_MS = 60_000;
const cache = new Map<string, { at: number; id: string }>();

export class NoServedModel extends Error {
    constructor(base: string, detail: string) {
        super(
            `no model resolvable at ${base}: ${detail}. Set the endpoint's model env var to ` +
                `pin one, or check that the engine bound to this role is up.`,
        );
        this.name = "NoServedModel";
    }
}

/** Test seam — a swap in a test must not wait out the TTL. */
export function clearServedModelCache(): void {
    cache.clear();
}

/**
 * The id this endpoint serves.
 *
 * @param base       endpoint root, with or without a trailing `/v1`
 * @param override   an explicit operator pin; returned as-is when non-empty
 *
 * Throws rather than returning a plausible-looking default. A wrong model id fails at
 * request time inside a fail-soft path, which is exactly how the original bug stayed
 * invisible; failing here names the endpoint and the fix.
 */
export async function servedModel(
    base: string,
    override?: string | undefined,
    signal?: AbortSignal,
): Promise<string> {
    const pinned = (override ?? "").trim();
    if (pinned) return pinned;

    const root = base.trim().replace(/\/+$/, "").replace(/\/v1$/, "");
    const hit = cache.get(root);
    if (hit && Date.now() - hit.at < TTL_MS) return hit.id;

    let res: Response;
    try {
        res = await fetch(`${root}/v1/models`, {
            headers: { Accept: "application/json" },
            ...(signal ? { signal } : {}),
        });
    } catch (err) {
        throw new NoServedModel(root, err instanceof Error ? err.message : String(err));
    }
    if (!res.ok) throw new NoServedModel(root, `HTTP ${res.status}`);

    const body = (await res.json().catch(() => null)) as
        | { data?: Array<{ id?: unknown }>; models?: Array<{ id?: unknown; name?: unknown }> }
        | null;
    // OpenAI spells it `data`; llama.cpp's ollama-compat surface spells it `models`.
    const rows = body?.data ?? body?.models ?? [];
    const id = rows
        .map((r) => (typeof r.id === "string" ? r.id : typeof (r as { name?: unknown }).name === "string" ? (r as { name: string }).name : ""))
        .find((x) => x.length > 0);
    if (!id) throw new NoServedModel(root, "endpoint listed no models");

    cache.set(root, { at: Date.now(), id });
    return id;
}
