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
import { blobInfo, deleteBlob, putBlob } from "./blobStore.ts";
import { isBrowserNativeAudio, PLAYBACK_CACHE_EXT } from "./audioFormats.ts";

const FFMPEG_TIMEOUT_MS = 120_000;

/** How long a killed ffmpeg is given to exit before the timeout is reported anyway. */
const FFMPEG_KILL_GRACE_MS = 10_000;

/**
 * Runs ffmpeg. A timeout is reported once the killed process has exited (its 'close'), not as the kill is sent: on Windows
 * a running ffmpeg holds its input open, and the caller's clean-up of a deleted recording needs it to have let go.
 */
function runFfmpeg(args: string[]): Promise<void> {
    return new Promise((resolve, reject) => {
        const proc = spawn("ffmpeg", args, { stdio: ["ignore", "ignore", "pipe"] });
        let err = "";
        let timedOut = false;
        const timer = setTimeout(() => {
            timedOut = true;
            proc.kill("SIGKILL");
            // A process that never reports its exit still ends the wait.
            setTimeout(() => reject(new Error("ffmpeg timeout")), FFMPEG_KILL_GRACE_MS).unref();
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
            if (timedOut) reject(new Error("ffmpeg timeout"));
            else if (code === 0) resolve();
            else reject(new Error(`ffmpeg exit ${code}: ${err.slice(-400)}`));
        });
    });
}

/**
 * Transcode any staged audio blob to MP3 for HTML5 playback.
 * QTA: map the first audio stream (AAC stereo fallback; skip APAC spatial track).
 * `stillWanted` says whether the recording's files row is still there (the row, not the blob, says whether the recording
 * was deleted). `transcode` runs ffmpeg with these arguments (the output path last); a test passes its own.
 */
export async function ensurePlaybackMp3(
    tenant: string,
    product: string,
    fileId: string,
    sourceExt: string,
    stillWanted: () => boolean,
    transcode: (args: string[]) => Promise<void> = runFfmpeg,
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
        try {
            await transcode([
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
        } catch (err) {
            // A transcode that fails or times out has exited too (runFfmpeg waits for that): a recording deleted while it
            // ran must not keep its audio on disk just because ffmpeg did not finish.
            if (!stillWanted()) deleteBlob(tenant, product, fileId, sourceExt);
            throw err;
        }
        const bytes = await readFile(tmpOut);
        // The recording may have been deleted while ffmpeg ran (up to two minutes): the delete found no MP3 to remove
        // then, so one written now would keep a playable copy of audio the person threw away, with nothing to delete it.
        // Asked of the row, not the blob: on Windows ffmpeg holds its input open without letting it be deleted, so that
        // delete could not remove the recording's audio either (deleteBlob is best-effort). ffmpeg has exited now.
        if (!stillWanted()) {
            deleteBlob(tenant, product, fileId, sourceExt);
            throw new Error("source blob missing");
        }
        putBlob(tenant, product, fileId, PLAYBACK_CACHE_EXT, bytes);
    } finally {
        await unlink(tmpOut).catch(() => undefined);
    }

    if (!blobInfo(tenant, product, fileId, PLAYBACK_CACHE_EXT)) {
        throw new Error("playback cache write failed");
    }
    return { ext: PLAYBACK_CACHE_EXT, native: false };
}

/** Fire-and-forget warm the MP3 cache after upload (fail-soft). `stillWanted`: is the recording's files row still there. */
export function warmPlaybackCache(
    tenant: string,
    product: string,
    fileId: string,
    sourceExt: string,
    stillWanted: () => boolean,
): void {
    if (isBrowserNativeAudio(sourceExt)) return;
    void ensurePlaybackMp3(tenant, product, fileId, sourceExt, stillWanted).catch((err) => {
        // eslint-disable-next-line no-console
        console.warn(`[audioPlayback] warm cache failed (${fileId}):`, err);
    });
}
