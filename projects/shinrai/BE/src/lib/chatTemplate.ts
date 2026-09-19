/**
 * chatTemplate.ts — render a prompt from the framing the MANIFEST declares.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Spark serves `/v1/generate`, a raw completion surface that applies no template, so
 * something on this side has to know how a turn is framed. That knowledge used to live
 * in `inferenceSeam.ts` as a branch on the model's NAME — a substring test per known
 * family, declining anything unrecognised. Bind a role to a family outside that list and
 * every seam surface stopped working, silently, by taking the decline branch. Nothing
 * errored and no test failed; the feature simply went quiet.
 *
 * That is the same mistake Spark's own `test_no_model_specific_logic.py` exists to
 * prevent, one layer downstream of where that test can see it. The fix is not a longer
 * list of families. It is to stop naming families here at all:
 *
 *   · the model.yaml declares the framing as STRINGS (prefix/suffix per turn, the
 *     generation prefix, the stop sequences, and whether a system turn exists),
 *   · Spark publishes it per ALIAS on /v1/status, so a consumer holding a role never
 *     resolves which model serves it,
 *   · this module concatenates. It has no table to fall out of and nothing to guess.
 *
 * Swapping a model is then an edit to deploy/model-plane/bindings.yaml and nothing else.
 */
import { sparkStatus } from "./sparkClient.ts";

export type TurnFraming = { prefix?: string; suffix?: string };

export type ChatTemplate = {
    system_role: "native" | "folded";
    user: TurnFraming;
    assistant: TurnFraming;
    system?: TurnFraming;
    generation_prefix?: string;
    stop?: string[];
};

export type TemplateMessage = { role: "system" | "user" | "assistant"; content: string };

/**
 * Render `messages` into a raw prompt using the declared framing.
 *
 * `folded` is not a formatting preference. A model without a system turn that is handed
 * one sees a token sequence it never saw in training, and the result is degraded output
 * rather than an error — the worst failure available here, because nothing surfaces it.
 * So the system prompt joins the first user turn, which is what the upstream template for
 * such a model does.
 */
export function renderWithTemplate(t: ChatTemplate, messages: TemplateMessage[]): string {
    const frame = (f: TurnFraming | undefined, body: string) =>
        `${f?.prefix ?? ""}${body}${f?.suffix ?? ""}`;

    let out = "";
    if (t.system_role === "native") {
        for (const m of messages) {
            const framing = m.role === "system" ? t.system : m.role === "user" ? t.user : t.assistant;
            out += frame(framing, m.content);
        }
        return out + (t.generation_prefix ?? "");
    }

    const preamble = messages
        .filter((m) => m.role === "system")
        .map((m) => m.content.trim())
        .filter(Boolean)
        .join("\n\n");
    const rest = messages.filter((m) => m.role !== "system");

    let firstUser = true;
    for (const m of rest) {
        if (m.role === "user") {
            const body = firstUser && preamble ? `${preamble}\n\n${m.content}` : m.content;
            firstUser = false;
            out += frame(t.user, body);
        } else {
            out += frame(t.assistant, m.content);
        }
    }
    // A system-only conversation still has to reach the model as a user turn, or the
    // instruction is silently dropped and the model answers an empty prompt.
    if (rest.length === 0 && preamble) out += frame(t.user, preamble);
    return out + (t.generation_prefix ?? "");
}

/** Shape-check a template off the wire before trusting it to frame a prompt. */
function isTemplate(v: unknown): v is ChatTemplate {
    if (!v || typeof v !== "object") return false;
    const t = v as Record<string, unknown>;
    if (t.system_role !== "native" && t.system_role !== "folded") return false;
    const turn = (x: unknown) => x === undefined || (typeof x === "object" && x !== null);
    if (!turn(t.user) || !turn(t.assistant) || !turn(t.system)) return false;
    // `native` without a system framing would silently drop every system prompt. Spark's
    // schema already refuses that combination; re-checking here means a stale or hand-
    // edited status payload cannot reintroduce it downstream.
    if (t.system_role === "native" && !t.system) return false;
    return true;
}

/**
 * Cached alias → template. Model swaps are rare and a swap is a deliberate act, so a
 * short TTL is the right trade: it keeps the hot path off the network while guaranteeing
 * a swapped binding is picked up without a Core restart.
 */
const TTL_MS = 60_000;
const cache = new Map<string, { at: number; template: ChatTemplate | null }>();

/** Test seam — a swap in a test must not wait out the TTL. */
export function clearTemplateCache(): void {
    cache.clear();
}

/**
 * The framing for `alias`, or null when Spark declares none.
 *
 * Null is a first-class answer and callers must treat it as "I cannot render for this
 * role" rather than reaching for a default. A wrong template does not raise — it degrades
 * output in a way no test would catch, so refusing to send is strictly better than
 * sending something plausible.
 */
export async function templateForAlias(
    alias: string,
    signal?: AbortSignal,
): Promise<ChatTemplate | null> {
    const hit = cache.get(alias);
    if (hit && Date.now() - hit.at < TTL_MS) return hit.template;

    // sparkStatus carries the Bearer token; /v1/status is 401 without one.
    const body = (await sparkStatus(signal)) as { aliases?: Array<Record<string, unknown>> };
    const row = (body.aliases ?? []).find((a) => a.alias === alias);
    const raw = row?.chat_template;
    const template = isTemplate(raw) ? raw : null;
    cache.set(alias, { at: Date.now(), template });
    return template;
}
