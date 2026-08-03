/**
 * Delta resume (§11.4) — salted prefix hash chain.
 * block_size=512 tokens; salt=HKDF(WDK,"prefix-salt-v1"); never leaves desktop.
 */
import crypto from "node:crypto";
import { hkdf } from "../../stage1/src/keys.js";
import { countTokens } from "./tokens.js";

export const BLOCK_SIZE = 512;

export function prefixSalt(wdk) {
  return hkdf(wdk, "prefix-salt-v1", 32);
}

function H(buf) {
  return crypto.createHash("sha256").update(buf).digest();
}

/**
 * Split token-ish units into blocks of BLOCK_SIZE (by approx token count on whitespace/CJK).
 * Returns array of block text strings.
 */
export function splitBlocks(text, blockSize = BLOCK_SIZE) {
  const parts = [];
  // Unit = CJK char or latin word
  const units = [];
  const s = String(text);
  let buf = "";
  for (const ch of s) {
    if (/[\u3040-\u30ff\u3400-\u9fff]/.test(ch)) {
      if (buf) {
        units.push(buf);
        buf = "";
      }
      units.push(ch);
    } else if (/\s/.test(ch)) {
      if (buf) {
        units.push(buf);
        buf = "";
      }
    } else {
      buf += ch;
    }
  }
  if (buf) units.push(buf);

  let cur = [];
  let tok = 0;
  for (const u of units) {
    cur.push(u);
    tok += 1;
    if (tok >= blockSize) {
      parts.push(cur.join(""));
      cur = [];
      tok = 0;
    }
  }
  if (cur.length) parts.push(cur.join(""));
  return parts.length ? parts : [""];
}

/**
 * Build hash chain h[0]=H(salt), h[i]=H(h[i-1] || tokens(block_i))
 * @returns {{ hashes: Buffer[], blocks: string[] }}
 */
export function buildPrefixChain(salt, assembledPrefixText, blockSize = BLOCK_SIZE) {
  const blocks = splitBlocks(assembledPrefixText, blockSize);
  const hashes = [];
  let prev = H(salt);
  hashes.push(prev); // h[0]
  for (const block of blocks) {
    prev = H(Buffer.concat([prev, Buffer.from(block, "utf8")]));
    hashes.push(prev);
  }
  return { hashes, blocks };
}

/**
 * Server-side stand-in: given previously stored hashes, return largest k still held.
 */
export function serverWarmPrefix(clientHashesHex, serverHeldSet) {
  let k = 0;
  for (let i = 1; i < clientHashesHex.length; i += 1) {
    if (!serverHeldSet.has(clientHashesHex[i])) break;
    k = i;
  }
  return k;
}

/**
 * Measure prefill reduction: blocks sent = n - k.
 */
export function deltaPlan(salt, prefixText, serverHeldHashesHex = [], { blockSize = BLOCK_SIZE } = {}) {
  const { hashes, blocks } = buildPrefixChain(salt, prefixText, blockSize);
  const hex = hashes.map((h) => h.toString("hex"));
  const held = new Set(serverHeldHashesHex);
  const k = serverWarmPrefix(hex, held);
  const send = blocks.slice(k);
  const fullTokens = countTokens(prefixText);
  const deltaTokens = countTokens(send.join(""));
  return {
    n: blocks.length,
    k,
    blocks_total: blocks.length,
    blocks_sent: send.length,
    hashes_hex: hex,
    blocks,
    full_tokens: fullTokens,
    delta_tokens: deltaTokens,
    saved_tokens: fullTokens - deltaTokens,
    saved_blocks: blocks.length - send.length,
    block_size: blockSize,
  };
}
