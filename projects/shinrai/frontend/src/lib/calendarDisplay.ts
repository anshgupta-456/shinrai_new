"use client";

/**
 * calendarDisplay — persists the user's Calendar Display preference (Gregorian /
 * Japanese Era / Dual) and exposes it to the calendar surfaces.
 *
 * The preference is a PURE presentation choice: it lives only in `localStorage`
 * (client-only, never sent to the backend, never part of the auth session) and
 * feeds the `CalendarFormatter`. Changing it re-renders the calendar in place —
 * it never touches events, storage, the API, or Google Calendar.
 *
 * Sync: a same-tab CustomEvent (Settings → calendar, no reload) plus the native
 * cross-tab `storage` event keep every mounted surface in step, via
 * `useSyncExternalStore`.
 *
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 */
import { useCallback, useMemo, useSyncExternalStore } from "react";
import { useApp } from "@/lib/app-context";
import {
    getCalendarFormatter,
    isCalendarDisplayMode,
    type CalendarDisplayMode,
    type CalendarFormatter,
} from "@/lib/calendarFormat";

const STORAGE_KEY = "shinrai.calendarDisplay";
const CHANGE_EVENT = "shinrai:calendar-display";
const DEFAULT_MODE: CalendarDisplayMode = "gregorian";

// Module-level cache so getSnapshot returns a stable reference between renders
// (a fresh localStorage read every render would tear useSyncExternalStore).
let cached: CalendarDisplayMode | null = null;

function read(): CalendarDisplayMode {
    if (cached !== null) return cached;
    if (typeof window === "undefined") return DEFAULT_MODE;
    try {
        const raw = window.localStorage.getItem(STORAGE_KEY);
        cached = isCalendarDisplayMode(raw) ? raw : DEFAULT_MODE;
    } catch {
        cached = DEFAULT_MODE;
    }
    return cached;
}

export function readCalendarDisplayMode(): CalendarDisplayMode {
    return read();
}

export function writeCalendarDisplayMode(mode: CalendarDisplayMode): void {
    cached = mode;
    if (typeof window === "undefined") return;
    try {
        window.localStorage.setItem(STORAGE_KEY, mode);
    } catch {
        /* storage may be unavailable (private mode) — the in-memory cache still holds */
    }
    // Same-tab notification: the `storage` event only fires in OTHER tabs.
    window.dispatchEvent(new CustomEvent(CHANGE_EVENT));
}

function subscribe(onChange: () => void): () => void {
    // Same-tab: the writer already updated the in-memory `cached`, so just
    // notify — do NOT re-read (that would drop the value if localStorage writes
    // are unavailable, e.g. private mode).
    const onSameTab = () => onChange();
    // Cross-tab: another tab changed localStorage, so our cache is stale.
    const onCrossTab = (e: StorageEvent) => {
        if (e.key === STORAGE_KEY) {
            cached = null;
            onChange();
        }
    };
    window.addEventListener(CHANGE_EVENT, onSameTab);
    window.addEventListener("storage", onCrossTab);
    return () => {
        window.removeEventListener(CHANGE_EVENT, onSameTab);
        window.removeEventListener("storage", onCrossTab);
    };
}

/** The persisted display mode + a setter. */
export function useCalendarDisplayMode(): [CalendarDisplayMode, (mode: CalendarDisplayMode) => void] {
    const mode = useSyncExternalStore(subscribe, read, () => DEFAULT_MODE);
    const setMode = useCallback((next: CalendarDisplayMode) => writeCalendarDisplayMode(next), []);
    return [mode, setMode];
}

/** The formatter bound to the current display mode + UI locale — the single
 *  call a rendering component makes to present dates. `setMode` lets a surface
 *  (e.g. the calendar toolbar switcher) change the mode in place. */
export function useCalendarFormatter(): {
    formatter: CalendarFormatter;
    mode: CalendarDisplayMode;
    setMode: (mode: CalendarDisplayMode) => void;
} {
    const [mode, setMode] = useCalendarDisplayMode();
    const { locale } = useApp();
    const formatter = useMemo(() => getCalendarFormatter(mode, locale), [mode, locale]);
    return { formatter, mode, setMode };
}
