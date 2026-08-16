/**
 * Local extract stub (§6.3 stages 3–4 without Spark).
 * Splits bytes into page-sized chunks for the kill/resume gate.
 * Real OCR/layout stays on Spark — this proves durable checkpointing only.
 */
export function planPages(plainBytes, { pages = 2000, pageBytes = 64 } = {}) {
  const total = Math.max(1, pages);
  // Deterministic synthetic pages from content hash seed so resume is stable.
  const text = plainBytes.toString("utf8");
  const out = [];
  for (let i = 0; i < total; i += 1) {
    const slice = text.slice(0, Math.min(pageBytes, text.length)) || `page-${i}`;
    out.push({
      page: i,
      text: `[p${i}] ${slice}`,
      char_start: i * pageBytes,
      char_end: i * pageBytes + slice.length,
    });
  }
  return out;
}

/** Wakati stand-in — Stage 5 owns real Sudachi; here whitespace tokens. */
export function wakatiStub(text) {
  return text.replace(/\s+/g, " ").trim();
}
