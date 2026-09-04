"use client";

/**
 * useEducationPulse — one shared poll for education counts (home, cockpit bars).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 */
import { useCallback, useEffect, useSyncExternalStore } from "react";
import { useApp } from "@/lib/app-context";
import { listApprovals, listFiles } from "@/lib/coreClient";
import type { Product } from "@/lib/i18n";

export type EducationPulseSnapshot = {
    submissions: number;
    graded: number;
    sources: number;
    exams: number;
    pendingGrades: number;
    pendingExams: number;
    pendingTotal: number;
    loading: boolean;
};

const EMPTY: EducationPulseSnapshot = {
    submissions: 0,
    graded: 0,
    sources: 0,
    exams: 0,
    pendingGrades: 0,
    pendingExams: 0,
    pendingTotal: 0,
    loading: true,
};

const DEFAULT_POLL_MS = 12_000;

let snapshot: EducationPulseSnapshot = { ...EMPTY };
const listeners = new Set<() => void>();
let pollTimer: ReturnType<typeof setInterval> | null = null;
let pollMs = DEFAULT_POLL_MS;
let activeToken: string | null = null;
let activeProduct: Product | null = null;
let inFlight = false;
let visibilityBound = false;

function emit() {
    for (const listener of listeners) listener();
}

function subscribe(listener: () => void) {
    listeners.add(listener);
    return () => {
        listeners.delete(listener);
        if (listeners.size === 0) stopPolling();
    };
}

function getSnapshot() {
    return snapshot;
}

function stopPolling() {
    if (pollTimer) {
        clearInterval(pollTimer);
        pollTimer = null;
    }
    activeToken = null;
    activeProduct = null;
}

async function fetchPulse(token: string, product: Product) {
    if (inFlight || (typeof document !== "undefined" && document.hidden)) return;
    inFlight = true;
    const opts = { token, product };
    try {
        const [files, approvals] = await Promise.all([
            listFiles(opts),
            listApprovals(opts, "pending"),
        ]);
        const pendingGrades = approvals.filter((a) => a.action_kind === "grading_commit").length;
        const pendingExams = approvals.filter((a) => a.action_kind === "exam_publish").length;
        snapshot = {
            submissions: files.filter((f) => f.kind === "submission").length,
            graded: files.filter((f) => f.kind === "grade").length,
            sources: files.filter((f) => f.kind === "exam_source").length,
            exams: files.filter((f) => f.kind === "exam").length,
            pendingGrades,
            pendingExams,
            pendingTotal: pendingGrades + pendingExams,
            loading: false,
        };
    } catch {
        snapshot = { ...EMPTY, loading: false };
    } finally {
        inFlight = false;
        emit();
    }
}

function onVisibilityChange() {
    if (!document.hidden && activeToken && activeProduct) {
        void fetchPulse(activeToken, activeProduct);
    }
}

function ensurePolling(token: string, product: Product, intervalMs: number) {
    pollMs = intervalMs;

    if (activeToken !== token || activeProduct !== product) {
        activeToken = token;
        activeProduct = product;
        snapshot = { ...EMPTY, loading: true };
        emit();
        void fetchPulse(token, product);
    }

    if (!pollTimer) {
        pollTimer = setInterval(() => {
            if (activeToken && activeProduct) void fetchPulse(activeToken, activeProduct);
        }, pollMs);
    }

    if (typeof document !== "undefined" && !visibilityBound) {
        document.addEventListener("visibilitychange", onVisibilityChange);
        visibilityBound = true;
    }
}

function teardownPolling() {
    stopPolling();
    if (typeof document !== "undefined" && visibilityBound) {
        document.removeEventListener("visibilitychange", onVisibilityChange);
        visibilityBound = false;
    }
}

export function useEducationPulse(intervalMs = DEFAULT_POLL_MS): EducationPulseSnapshot {
    const { session, product } = useApp();

    useEffect(() => {
        if (!session || product !== "education") return;
        ensurePolling(session.token, product, intervalMs);
        return () => {
            if (listeners.size === 0) teardownPolling();
        };
    }, [session?.token, product, intervalMs]);

    const getServerSnapshot = useCallback(() => EMPTY, []);
    return useSyncExternalStore(subscribe, getSnapshot, getServerSnapshot);
}
