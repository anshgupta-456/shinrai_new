/**
 * Token counting (§10.3) — Stage 6 uses a stable approx tokenizer locked to a fixture digest.
 * Production bundles SentencePiece version-locked to the model; mismatch = startup error.
 */
import crypto from "node:crypto";

/** Whitespace + CJK-char approx — deterministic for budget tests. */
export function countTokens(text) {
  if (!text) return 0;
  const s = String(text);
  // CJK chars ≈ 1 token each; latin words ≈ 1; punctuation ignored lightly
  const cjk = s.match(/[\u3040-\u30ff\u3400-\u9fff]/g);
  const words = s
    .replace(/[\u3040-\u30ff\u3400-\u9fff]/g, " ")
    .split(/\s+/)
    .filter(Boolean);
  return (cjk ? cjk.length : 0) + words.length;
}

export function tokenizeFixtureDigest(samples) {
  const joined = samples.map((t) => `${countTokens(t)}:${t}`).join("\n");
  return crypto.createHash("sha256").update(joined, "utf8").digest("hex");
}

export function assertTokenizerFixture(samples, expectedDigest) {
  const got = tokenizeFixtureDigest(samples);
  if (got !== expectedDigest) {
    const err = new Error(`tokenizer fixture mismatch: ${got.slice(0, 12)}…`);
    err.code = "TOKENIZER_MISMATCH";
    err.got = got;
    throw err;
  }
  return true;
}
