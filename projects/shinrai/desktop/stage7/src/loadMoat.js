/**
 * Load the SHIPPED moat/hmac/agentApprovals.ts by the same slice+eval technique
 * as byte_parity_test.mjs — binds to shipped bytes, no drift copy.
 */
import { createHmac, timingSafeEqual } from "node:crypto";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import vm from "node:vm";

const here = path.dirname(fileURLToPath(import.meta.url));
export const MOAT_TS_PATH = path.resolve(here, "../../../moat/hmac/agentApprovals.ts");

function sliceFn(src, startMarker, endMarker) {
  const i = src.indexOf(startMarker);
  if (i < 0) throw new Error(`marker not found: ${startMarker}`);
  const j = src.indexOf(endMarker, i);
  if (j < 0) throw new Error(`end marker not found after: ${startMarker}`);
  return src.slice(i, j + endMarker.length);
}

function stripTs(s) {
  return s
    .replaceAll("export function", "function")
    .replaceAll("export const", "const")
    .replaceAll("export class", "class")
    .replaceAll(": readonly ApprovalActionKind[]", "")
    .replaceAll(" as readonly string[]", "")
    .replaceAll(" as Record<string, unknown>", "")
    .replaceAll("(message: string)", "(message)")
    .replaceAll("(value: unknown): string {", "(value) {")
    .replaceAll("(value: unknown): void {", "(value) {")
    .replaceAll("(payload: Record<string, unknown>, secret: string): string {", "(payload, secret) {")
    .replaceAll(
      "(token: string, secret: string): { ok: boolean; payload?: Record<string, unknown> } {",
      "(token, secret) {"
    );
}

let cached = null;

export function loadShippedMoat() {
  if (cached) return cached;
  // Windows checkouts may be CRLF; slice markers are LF (same as byte_parity_test).
  const tsSrc = fs.readFileSync(MOAT_TS_PATH, "utf8").replace(/\r\n/g, "\n");
  const kindsSrc = sliceFn(tsSrc, "export const APPROVAL_ACTION_KINDS", '"exam_publish",\n];');
  const classSrc = sliceFn(
    tsSrc,
    "export class NonStringScalarPayload",
    'this.name = "NonStringScalarPayload";\n    }\n}'
  );
  const guardSrc = sliceFn(tsSrc, "export function assertStringScalarPayload(", "    );\n}");
  const canonicalSrc = sliceFn(
    tsSrc,
    "function canonicalJson(value: unknown): string {",
    '    return "null";\n}'
  );
  const signSrc = sliceFn(
    tsSrc,
    "export function signApprovalToken(",
    'return b64Payload + "." + b64Sig;\n}'
  );
  const verifySrc = sliceFn(
    tsSrc,
    "export function verifyApprovalToken(",
    "return { ok: true, payload: parsed };\n}"
  );

  const evalSrc = `
${stripTs(kindsSrc)}
${stripTs(classSrc)}
${stripTs(guardSrc)}
${stripTs(canonicalSrc)}
${stripTs(signSrc)}
${stripTs(verifySrc)}
return { APPROVAL_ACTION_KINDS, NonStringScalarPayload, assertStringScalarPayload, canonicalJson, signApprovalToken, verifyApprovalToken };
`;

  const sandbox = {
    createHmac,
    timingSafeEqual,
    Buffer,
    Date,
    JSON,
    Math,
    Array,
    Object,
    String,
    Error,
  };
  const fn = vm.compileFunction(evalSrc, Object.keys(sandbox), {
    filename: "agentApprovals.sliced.js",
  });
  cached = fn(...Object.values(sandbox));
  if (!cached.signApprovalToken || cached.APPROVAL_ACTION_KINDS.length !== 10) {
    throw new Error("failed to load shipped moat / union width");
  }
  return cached;
}
