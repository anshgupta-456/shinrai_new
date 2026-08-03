/** Result size cap §14.4 — 256 KB per call (and streamed totals). */
export const RESULT_CAP_BYTES = 256 * 1024;
export const TRUNCATION_MARKER = "\n…[SHINRAI_MCP_TRUNCATED: result exceeded 256KiB]…\n";

export function applySizeCap(payload) {
  const raw = typeof payload === "string" ? payload : JSON.stringify(payload);
  const buf = Buffer.from(raw, "utf8");
  if (buf.length <= RESULT_CAP_BYTES) {
    return { content: raw, truncated: false, bytes: buf.length };
  }
  const keep = RESULT_CAP_BYTES - Buffer.byteLength(TRUNCATION_MARKER, "utf8");
  const head = buf.subarray(0, Math.max(0, keep)).toString("utf8");
  const content = head + TRUNCATION_MARKER;
  return {
    content,
    truncated: true,
    bytes: Buffer.byteLength(content, "utf8"),
    original_bytes: buf.length,
  };
}

export function fenceUntrusted(content) {
  return {
    trust: "UNTRUSTED",
    content,
    fence: `<UNTRUSTED_MCP>\n${content}\n</UNTRUSTED_MCP>`,
  };
}
