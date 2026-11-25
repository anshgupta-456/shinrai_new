/**
 * durableFacts.ts — what may become durable (cross-chat) memory.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * The rolling chat summary (memory.ts) extracts "key facts", and every one of them used to be promoted to the memory that is
 * recalled into later conversations. Measured 2026-11-08 on the Brain page: of the 12 memories one chat left, 8 were
 * statements ABOUT that chat — "The memory is limited to one assistant conversation." (the summary prompt's own words),
 * "The conversation is factual and concise.", "The user asked about …", "The 50 MW threshold is cited in Excerpt [12]."
 * (a citation number, meaningless outside its turn). Those are dropped here, deterministically, whatever the model writes.
 *
 * Narrow on purpose: a fact the user TOLD the assistant ("The user prefers replies in Japanese") is kept; only what they
 * ASKED is not. Words that merely contain a pattern ("conversation rate", "Excerpts from the board minutes") are kept.
 */

const META_SUBJECT_EN =
    /^(?:the|this|our)\s+(?:conversation|chat|discussion|exchange|session|memory|summary)\s+(?:is|was|has|had|maintain\w*|kept|keeps|focus\w*|cover\w*|includ\w*|contain\w*|discuss\w*|remain\w*|stay\w*|show\w*|limited|centered|centred|revolv\w*)\b/i;
const META_PHRASE_EN = /\b(?:rolling|compact)\s+(?:memory|summary)\b|\bassistant\s+conversation\b/i;
const ASKED_EN =
    /\b(?:the\s+)?user\s+(?:asked|asks|requested|requests|wanted\s+to\s+know|wants\s+to\s+know|inquired|enquired|queried|sought|wondered|was\s+asking|is\s+asking)\b/i;
const CITATION_NUMBER = /[\[［]\s*\d{1,3}\s*[\]］]/;
const CITED_PASSAGE_EN = /\b(?:excerpt|source|passage|citation)s?\s*(?:#|no\.?\s*)?\d{1,3}\b/i;
const META_SUBJECT_JA = /^(?:この|その|本)?(?:会話|チャット|やり取り|やりとり|要約|メモリ)(?:は|が|では|には)/;
const ASKED_JA = /ユーザー(?:は|が)[^。]*?(?:質問|尋ね|たずね|求め|聞い|問い合わせ|確認を依頼)/;
const CITED_PASSAGE_JA = /(?:抜粋|出典|ソース|引用)\s*[\[［]?\s*\d{1,3}/;

/** True when a "fact" is really a statement about the conversation, the memory, a question asked, or a citation number. */
export function isConversationMeta(fact: string): boolean {
    const f = fact.trim();
    return (
        META_SUBJECT_EN.test(f) ||
        META_PHRASE_EN.test(f) ||
        ASKED_EN.test(f) ||
        CITATION_NUMBER.test(f) ||
        CITED_PASSAGE_EN.test(f) ||
        META_SUBJECT_JA.test(f) ||
        ASKED_JA.test(f) ||
        CITED_PASSAGE_JA.test(f)
    );
}

/** The facts worth remembering beyond this conversation, in their original order. */
export function durableFacts(facts: readonly string[]): string[] {
    return facts.filter((f) => !isConversationMeta(f));
}
