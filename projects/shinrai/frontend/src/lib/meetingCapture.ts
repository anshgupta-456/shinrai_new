/**
 * meetingCapture.ts — record a Google Meet that is open in another browser tab.
 *
 * A microphone only hears this person (plus whatever leaks from the speakers). The other participants are audio
 * the Meet TAB plays, which a page can only get through screen capture with "share tab audio" ticked. So the two
 * are mixed into ONE stream for the recorder, and the usual upload → transcribe → minutes path takes it from there.
 *
 * Dependencies are injected so the logic is testable without a browser. Nothing here leaves the browser: the
 * recording goes to the same on-prem upload route as any other.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 */

export type CaptureFailure = "unsupported" | "denied" | "no_tab_audio" | "failed";

export class CaptureError extends Error {
    readonly code: CaptureFailure;
    constructor(code: CaptureFailure) {
        super(code);
        this.name = "CaptureError";
        this.code = code;
    }
}

interface TrackLike {
    kind: string;
    onended: (() => void) | null;
    stop(): void;
}
interface StreamLike {
    getTracks(): TrackLike[];
    getAudioTracks(): TrackLike[];
}
export interface CaptureDeps {
    mediaDevices: {
        getDisplayMedia?: (c: unknown) => Promise<StreamLike>;
        getUserMedia?: (c: unknown) => Promise<StreamLike>;
    };
    AudioContext: new () => {
        createMediaStreamSource(s: StreamLike): { connect(d: unknown): void };
        createMediaStreamDestination(): { stream: StreamLike };
        close(): Promise<void>;
    };
}

export interface MeetCapture {
    /** The mixed audio, ready for a MediaRecorder. */
    stream: StreamLike;
    /** False when the microphone was refused: only the other participants are on the recording. */
    micIncluded: boolean;
    /** Called once when the person stops sharing the tab (the recording should end with it). */
    onTabEnded(cb: () => void): void;
    /** Release the tab, the microphone and the audio graph. */
    dispose(): void;
}

function stopAll(...streams: Array<StreamLike | null>): void {
    for (const s of streams) s?.getTracks().forEach((t) => t.stop());
}

export async function openMeetCapture(deps: CaptureDeps): Promise<MeetCapture> {
    const { mediaDevices } = deps;
    if (typeof mediaDevices.getDisplayMedia !== "function" || typeof deps.AudioContext !== "function") {
        throw new CaptureError("unsupported");
    }
    let display: StreamLike;
    try {
        display = await mediaDevices.getDisplayMedia({ video: true, audio: true });
    } catch (err) {
        const name = (err as { name?: string }).name;
        throw new CaptureError(name === "NotAllowedError" || name === "AbortError" ? "denied" : "failed");
    }
    const tabAudio = display.getAudioTracks();
    if (tabAudio.length === 0) {
        // The picker was used without "Also share tab audio": the recording would hold nobody but silence.
        stopAll(display);
        throw new CaptureError("no_tab_audio");
    }

    let mic: StreamLike | null = null;
    if (typeof mediaDevices.getUserMedia === "function") {
        try {
            mic = await mediaDevices.getUserMedia({ audio: true });
        } catch {
            mic = null; // the others are still worth recording
        }
    }

    const ctx = new deps.AudioContext();
    const dest = ctx.createMediaStreamDestination();
    ctx.createMediaStreamSource(display).connect(dest);
    if (mic) ctx.createMediaStreamSource(mic).connect(dest);

    return {
        stream: dest.stream,
        micIncluded: mic !== null,
        onTabEnded(cb) {
            let fired = false;
            const once = () => {
                if (fired) return;
                fired = true;
                cb();
            };
            for (const t of tabAudio) t.onended = once;
        },
        dispose() {
            stopAll(display, mic);
            void ctx.close().catch(() => undefined);
        },
    };
}
