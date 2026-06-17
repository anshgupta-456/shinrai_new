/**
 * audioPlayback.ts — on-prem ffmpeg transcode for browser playback.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * QTA (QuickTime Audio) and other exotic containers are transcoded to MP3 for
 * <audio controls>. Original bytes stay intact for ASR / TRUST replay.
 */
import { spawn } from "node:child_process";
import { readFile, unlink } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { randomUUID } from "node:crypto";
import { blobInfo, putBlob } from "./blobStore.ts";
import { isBrowserNativeAudio, PLAYBACK_CACHE_EXT } from "./audioFormats.ts";

const FFMPEG_TIMEOUT_MS = 120_000;

function runFfmpeg(args: string[]): Promise<void> {
    return new Promise((resolve, reject) => {
        const proc = spawn("ffmpeg", args, { stdio: ["ignore", "ignore", "pipe"] });
        let err = "";
        const timer = setTimeout(() => {
            proc.kill("SIGKILL");
            reject(new Error("ffmpeg timeout"));
        }, FFMPEG_TIMEOUT_MS);
        proc.stderr.on("data", (c: Buffer) => {
            err += c.toString();
            if (err.length > 4000) err = err.slice(-4000);
        });
        proc.on("error", (e) => {
            clearTimeout(timer);
            reject(e);
        });
        proc.on("close", (code) => {
            clearTimeout(timer);
            if (code === 0) resolve();
            else reject(new Error(`ffmpeg exit ${code}: ${err.slice(-400)}`));
        });
    });
}

/**
 * Transcode any staged audio blob to MP3 for HTML5 playback.
 * QTA: map the first audio stream (AAC stereo fallback; skip APAC spatial track).
 */
export async function ensurePlaybackMp3(
    tenant: string,
    product: string,
    fileId: string,
    sourceExt: string,
): Promise<{ ext: string; native: boolean }> {
    const src = blobInfo(tenant, product, fileId, sourceExt);
    if (!src) throw new Error("source blob missing");

    if (isBrowserNativeAudio(sourceExt)) {
        return { ext: sourceExt, native: true };
    }

    if (blobInfo(tenant, product, fileId, PLAYBACK_CACHE_EXT)) {
        return { ext: PLAYBACK_CACHE_EXT, native: false };
    }

    const tmpOut = join(tmpdir(), `shinrai-play-${randomUUID()}.mp3`);
    const mapArgs = sourceExt === ".qta" ? ["-map", "0:a:0"] : ["-map", "0:a:0?"];
    try {
        await runFfmpeg([
            "-y",
            "-i",
            src.path,
            ...mapArgs,
            "-vn",
            "-ac",
            "2",
            "-ar",
            "44100",
            "-codec:a",
            "libmp3lame",
            "-q:a",
            "4",
            tmpOut,
        ]);
        const bytes = await readFile(tmpOut);
        putBlob(tenant, product, fileId, PLAYBACK_CACHE_EXT, bytes);
    } finally {
        await unlink(tmpOut).catch(() => undefined);
    }

    if (!blobInfo(tenant, product, fileId, PLAYBACK_CACHE_EXT)) {
        throw new Error("playback cache write failed");
    }
    return { ext: PLAYBACK_CACHE_EXT, native: false };
}

/** Fire-and-forget warm the MP3 cache after upload (fail-soft). */
export function warmPlaybackCache(
    tenant: string,
    product: string,
    fileId: string,
    sourceExt: string,
): void {
    if (isBrowserNativeAudio(sourceExt)) return;
    void ensurePlaybackMp3(tenant, product, fileId, sourceExt).catch((err) => {
        // eslint-disable-next-line no-console
        console.warn(`[audioPlayback] warm cache failed (${fileId}):`, err);
    });
}
