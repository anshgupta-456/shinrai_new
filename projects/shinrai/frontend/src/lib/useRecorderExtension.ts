"use client";

/**
 * useRecorderExtension — is the Meet-recorder extension installed and paired, and the actions on it.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 */
import { useCallback, useEffect, useRef, useState } from "react";
import { useApp } from "@/lib/app-context";
import { agentApiBase, pairRecorder } from "@/lib/coreClient";
import { createRecorderBridge, meetCodeOf, type RecorderBridge } from "@/lib/recorderExtension";

export interface RecorderExtensionState {
    /** null = still checking */
    installed: boolean | null;
    paired: boolean;
    email: string;
    version: string;
    busy: boolean;
    error: string | null;
}

export function useRecorderExtension() {
    const { session, product } = useApp();
    const bridgeRef = useRef<RecorderBridge | null>(null);
    const [state, setState] = useState<RecorderExtensionState>({ installed: null, paired: false, email: "", version: "", busy: false, error: null });

    const refresh = useCallback(async () => {
        const bridge = bridgeRef.current;
        if (!bridge) return;
        const r = await bridge.ping();
        setState((s) =>
            r ? { ...s, installed: true, paired: r.paired, email: r.email, version: r.version } : { ...s, installed: false, paired: false, email: "", version: "" },
        );
    }, []);

    useEffect(() => {
        if (typeof window === "undefined" || product !== "corporate") return;
        const bridge = createRecorderBridge(window);
        bridgeRef.current = bridge;
        void refresh();
        // the extension may finish loading after this page (or be installed while it is open)
        const onReady = (e: MessageEvent) => {
            const d = e.data as { source?: string; type?: string } | null;
            if (e.source === window && d?.source === "shinrai-recorder" && d.type === "ready") void refresh();
        };
        window.addEventListener("message", onReady);
        const poll = setInterval(() => void refresh(), 15000);
        return () => {
            window.removeEventListener("message", onReady);
            clearInterval(poll);
            bridge.dispose();
            bridgeRef.current = null;
        };
    }, [product, refresh]);

    /** Pair the extension with this SHINRAI. Returns whether it is paired afterwards. */
    const pairNow = useCallback(async (): Promise<boolean> => {
        const bridge = bridgeRef.current;
        if (!bridge || !session) return false;
        setState((s) => ({ ...s, busy: true, error: null }));
        try {
            const { token, email } = await pairRecorder({ token: session.token, product });
            const r = await bridge.pair({ token, apiBase: agentApiBase(), email });
            if (!r || r.ok !== true) throw new Error(r?.error ?? "no_answer");
            await refresh();
            return true;
        } catch (err) {
            setState((s) => ({ ...s, error: err instanceof Error ? err.message : "failed" }));
            return false;
        } finally {
            setState((s) => ({ ...s, busy: false }));
        }
    }, [session, product, refresh]);

    const connect = useCallback(async () => {
        await pairNow();
    }, [pairNow]);

    /** Pair first when the extension is installed but not paired yet. */
    const ensurePaired = useCallback(async (): Promise<boolean> => {
        if (state.installed !== true) return false;
        return state.paired ? true : pairNow();
    }, [state.installed, state.paired, pairNow]);

    const disconnect = useCallback(async () => {
        await bridgeRef.current?.unpair();
        await refresh();
    }, [refresh]);

    /** Tell the extension which SHINRAI meeting this Meet link is, before the Meet tab opens. Never throws. */
    const expectMeeting = useCallback(async (url: string, meetingId: string, title: string) => {
        const code = meetCodeOf(url);
        if (!code || !bridgeRef.current) return false;
        const r = await bridgeRef.current.expect({ code, meetingId, title });
        return r?.ok === true;
    }, []);

    /**
     * "Join Google Meet": announce the meeting to the extension (pairing it first when needed), so the recording it makes
     * is filed under this SHINRAI meeting. Never opens a capture dialog. Never throws.
     */
    const prepareMeeting = useCallback(
        async (url: string, meetingId: string, title: string): Promise<boolean> => {
            if (!meetCodeOf(url) || !(await ensurePaired())) return false;
            return expectMeeting(url, meetingId, title);
        },
        [ensurePaired, expectMeeting],
    );

    /**
     * "Record this Meet": the extension records the Meet tab of this meeting — now when it is open and in the call, or as
     * soon as the person joins. Never throws.
     */
    const recordMeet = useCallback(
        async (url: string, meetingId: string, title: string): Promise<RecordMeetResult> => {
            const code = meetCodeOf(url);
            if (!code || !bridgeRef.current) return { ok: false, reason: "no_meet_link" };
            if (!(await ensurePaired())) return { ok: false, reason: "not_paired" };
            const r = await bridgeRef.current.record({ code, meetingId, title });
            if (!r || r.ok !== true) return { ok: false, reason: r?.error ?? "no_answer" };
            return { ok: true, recordingNow: (r.started ?? 0) > 0, meetOpen: (r.tabs ?? 0) > 0 };
        },
        [ensurePaired],
    );

    return { ...state, connect, disconnect, expectMeeting, prepareMeeting, recordMeet, refresh };
}

export type RecordMeetResult =
    | { ok: true; recordingNow: boolean; meetOpen: boolean }
    | { ok: false; reason: string };
