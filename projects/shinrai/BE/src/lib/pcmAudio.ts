/**
 * pcmAudio.ts — the live-audio wire format (spec §7).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * The browser streams RAW PCM (16 kHz, mono, 16-bit LE) — not a sequence of
 * self-contained files. That matters for one concrete reason: PCM frames
 * CONCATENATE, container files do not. A caption's text has to grow across ticks
 * ("I think we should" → "I think we should change"), which means re-transcribing
 * a cumulative buffer; if each chunk carried its own WAV header the buffer could
 * never be joined and every window would be a disjoint fragment.
 *
 * So chunks stay headerless on the wire, and exactly one header is added here,
 * once, when a window is handed to the ASR engine.
 */

export const PCM_SAMPLE_RATE = Number(process.env.SHINRAI_AUDIO_SAMPLE_RATE) || 16_000;
export const PCM_CHANNELS = 1;
export const PCM_BITS = 16;

/** Bytes of PCM per second at the wire format — used for duration accounting. */
export const PCM_BYTES_PER_SEC = (PCM_SAMPLE_RATE * PCM_CHANNELS * PCM_BITS) / 8;

/** Seconds of audio represented by a raw PCM buffer. */
export function pcmDurationSeconds(pcm: Buffer): number {
    return pcm.length / PCM_BYTES_PER_SEC;
}

/**
 * Wrap raw PCM in a 44-byte canonical WAV header so any decoder accepts it.
 * Cheap enough to do per tick; allocates one header, not a copy of the audio.
 */
export function wavFromPcm(
    pcm: Buffer,
    sampleRate: number = PCM_SAMPLE_RATE,
    channels: number = PCM_CHANNELS,
    bits: number = PCM_BITS,
): Buffer {
    const byteRate = (sampleRate * channels * bits) / 8;
    const blockAlign = (channels * bits) / 8;
    const header = Buffer.alloc(44);

    header.write("RIFF", 0, "ascii");
    header.writeUInt32LE(36 + pcm.length, 4); // chunk size = header tail + data
    header.write("WAVE", 8, "ascii");
    header.write("fmt ", 12, "ascii");
    header.writeUInt32LE(16, 16); // PCM fmt chunk size
    header.writeUInt16LE(1, 20); // audio format = PCM
    header.writeUInt16LE(channels, 22);
    header.writeUInt32LE(sampleRate, 24);
    header.writeUInt32LE(byteRate, 28);
    header.writeUInt16LE(blockAlign, 32);
    header.writeUInt16LE(bits, 34);
    header.write("data", 36, "ascii");
    header.writeUInt32LE(pcm.length, 40);

    return Buffer.concat([header, pcm]);
}

/**
 * Strip a RIFF/WAVE header if one is present, returning raw PCM.
 *
 * Tolerated because a browser MediaRecorder path (or a test harness) may still
 * send WAV; the caption loop must never concatenate two headers into the middle
 * of an audio stream, which would decode as a burst of noise.
 */
export function pcmFromMaybeWav(buf: Buffer): Buffer {
    if (buf.length < 44) return buf;
    if (buf.toString("ascii", 0, 4) !== "RIFF" || buf.toString("ascii", 8, 12) !== "WAVE") {
        return buf;
    }
    // Walk the chunk list to find `data` — the header is not always exactly 44 bytes.
    let offset = 12;
    while (offset + 8 <= buf.length) {
        const id = buf.toString("ascii", offset, offset + 4);
        const size = buf.readUInt32LE(offset + 4);
        if (id === "data") return buf.subarray(offset + 8, Math.min(buf.length, offset + 8 + size));
        offset += 8 + size + (size % 2); // chunks are word-aligned
    }
    return buf.subarray(44);
}
