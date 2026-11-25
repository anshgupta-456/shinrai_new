// One-off helper (already run; the results are committed): makes the manifest "key" that pins the extension's ID, and the icons.
// The private key is discarded on purpose — only Chrome Web Store / a signed build needs one, and it makes its own.
// Usage: node tools/make-key-and-icons.mjs
import { createHash, generateKeyPairSync } from "node:crypto";
import { deflateSync } from "node:zlib";
import { mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const root = join(dirname(fileURLToPath(import.meta.url)), "..");
const manifestPath = join(root, "manifest.json");
const manifest = JSON.parse(readFileSync(manifestPath, "utf8"));

if (!manifest.key) {
    const { publicKey } = generateKeyPairSync("rsa", { modulusLength: 2048 });
    manifest.key = publicKey.export({ type: "spki", format: "der" }).toString("base64");
    writeFileSync(manifestPath, JSON.stringify(manifest, null, 4) + "\n");
}
const der = Buffer.from(manifest.key, "base64");
const id = [...createHash("sha256").update(der).digest().subarray(0, 16)]
    .map((b) => String.fromCharCode(97 + (b >> 4)) + String.fromCharCode(97 + (b & 15)))
    .join("");
console.log("extension id:", id);
writeFileSync(join(root, "EXTENSION_ID.txt"), id + "\n");

// ── icons: a rounded indigo tile with a white record dot, drawn per pixel ──────────────────────────────────────────
function png(size) {
    const raw = Buffer.alloc(size * (size * 4 + 1));
    const r = size * 0.22;
    for (let y = 0; y < size; y++) {
        raw[y * (size * 4 + 1)] = 0;
        for (let x = 0; x < size; x++) {
            const o = y * (size * 4 + 1) + 1 + x * 4;
            const dx = Math.max(r - x, 0, x - (size - 1 - r));
            const dy = Math.max(r - y, 0, y - (size - 1 - r));
            const inside = dx * dx + dy * dy <= r * r;
            const cx = x - size / 2 + 0.5;
            const cy = y - size / 2 + 0.5;
            const dot = cx * cx + cy * cy <= (size * 0.22) ** 2;
            const [R, G, B, A] = !inside ? [0, 0, 0, 0] : dot ? [255, 255, 255, 255] : [67, 86, 200, 255];
            raw[o] = R;
            raw[o + 1] = G;
            raw[o + 2] = B;
            raw[o + 3] = A;
        }
    }
    const crcTable = Array.from({ length: 256 }, (_, n) => {
        let c = n;
        for (let k = 0; k < 8; k++) c = c & 1 ? 0xedb88320 ^ (c >>> 1) : c >>> 1;
        return c >>> 0;
    });
    const crc = (buf) => {
        let c = 0xffffffff;
        for (const b of buf) c = crcTable[(c ^ b) & 255] ^ (c >>> 8);
        return (c ^ 0xffffffff) >>> 0;
    };
    const chunk = (type, data) => {
        const len = Buffer.alloc(4);
        len.writeUInt32BE(data.length);
        const td = Buffer.concat([Buffer.from(type), data]);
        const c = Buffer.alloc(4);
        c.writeUInt32BE(crc(td));
        return Buffer.concat([len, td, c]);
    };
    const ihdr = Buffer.alloc(13);
    ihdr.writeUInt32BE(size, 0);
    ihdr.writeUInt32BE(size, 4);
    ihdr[8] = 8;
    ihdr[9] = 6;
    return Buffer.concat([Buffer.from([137, 80, 78, 71, 13, 10, 26, 10]), chunk("IHDR", ihdr), chunk("IDAT", deflateSync(raw)), chunk("IEND", Buffer.alloc(0))]);
}
mkdirSync(join(root, "icons"), { recursive: true });
for (const s of [16, 32, 48, 128]) writeFileSync(join(root, "icons", `icon${s}.png`), png(s));
console.log("icons written");
