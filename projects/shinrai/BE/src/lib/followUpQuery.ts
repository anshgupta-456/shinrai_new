/**
 * followUpQuery.ts — what to search the Brain for when a message only makes sense after the one before it.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Grounding searches with the user's message. A follow-up such as "Where in the document does it say that? Cite the
 * source." names nothing: searched on its own it retrieved unrelated mail, and the answer cited those passages
 * (measured 2026-11-06 through the full Assistant, testdata/evals/corporate_rag_eval.mts --phase assistant). A message
 * that POINTS BACK ("it", "that", "それ"…) and brings almost no topic of its own is searched as the previous question
 * plus the topic words it does bring. Anything else is searched exactly as typed, so a new topic in the same chat is
 * not dragged back to the old one. Deterministic, no model call.
 */

const BACK_REFERENCE_EN =
    /\b(?:it|its|that|those|they|them|their|theirs|he|him|his|she|her|hers|there|same|above|earlier|previous|former|latter|this (?:one|email|e-mail|mail|message|document|file|letter|memo|thread|attachment))\b/i;
const BACK_REFERENCE_JA = /それ|その|そこ|そちら|あれ|あの|あそこ|彼女|彼|上記|前述|先ほど|さっき|同じ/;
const JAPANESE = /[぀-ヿ一-鿿]/;

// Words that ask, point or refer to sources without naming a topic. A follow-up made only of these is about the
// previous question's topic.
const FILLER = new Set(
    (
        "where what which who whom whose when why how does do did doing done is are was were be been being am has have had " +
        "it its that those these this they them their theirs he him his she her hers there here the a an in on of to for " +
        "from by with about and or but so then also again same above earlier previous former latter say says said saying " +
        "cite cited cites citing citation source sources document documents doc docs email e-mail emails mail mails message " +
        "messages file files page pages part line lines quote quotes excerpt excerpts passage show shows me please can could " +
        "would should will you tell give exactly mention mentions mentioned state states stated write wrote written find " +
        "found point reference references refer refers according more detail details sure right correct true really ok okay " +
        "thanks thank i my we our us at as not no yes one any some all just only which's it's that's where's what's who's"
    ).split(/\s+/),
);
const MAX_OWN_TOPIC_WORDS = 3;
const MAX_JA_FOLLOW_UP_CHARS = 24;

function topicWords(text: string): string[] {
    const out: string[] = [];
    for (const m of text.matchAll(/[\p{L}\p{N}][\p{L}\p{N}'’-]*/gu)) {
        const w = m[0].replace(/['’]s$/i, "");
        if (!FILLER.has(w.toLowerCase())) out.push(w);
    }
    return out;
}

/** The previous question as the stem of a search: one sentence, no question marks (the compound splitter cuts at "?"). */
function stem(previousAsk: string): string {
    return previousAsk.replace(/[?？]+/g, " ").replace(/\s+/g, " ").trim();
}

/**
 * The text to search the Brain with for `message`, given the user's previous message in the chat (`null` for the
 * first one). Returns `message` itself unless the message is a follow-up that names no topic of its own.
 */
export function followUpRetrievalQuery(message: string, previousAsk: string | null): string {
    const prev = previousAsk ? stem(previousAsk) : "";
    if (!prev) return message;
    if (JAPANESE.test(message)) {
        const bare = message.replace(/[\s、。？！?!・「」『』（）()]/g, "");
        if (!BACK_REFERENCE_JA.test(message) || bare.length > MAX_JA_FOLLOW_UP_CHARS) return message;
        return `${prev} ${message.trim()}`;
    }
    if (!BACK_REFERENCE_EN.test(message)) return message;
    const own = topicWords(message);
    if (own.length > MAX_OWN_TOPIC_WORDS) return message;
    return own.length > 0 ? `${prev} ${own.join(" ")}` : prev;
}
