/** Header ↔ page dock bridge — the hanko launcher lives in TopBar only. */

export const DOCK_TOGGLE_EVENT = "shinrai:dock-toggle";
export const DOCK_OPEN_CHANGED_EVENT = "shinrai:dock-open-changed";

export function toggleAssistantDock() {
    window.dispatchEvent(new CustomEvent(DOCK_TOGGLE_EVENT));
}

export function isDockPage(pathname: string): boolean {
    const segment = pathname.split("/").filter(Boolean)[1];
    return Boolean(segment && !["assistant", "approvals", "settings"].includes(segment));
}

/*
 * One dock per page. Calendar, Meetings, Files and a project page mount their own AssistantDock (it carries the
 * selected event, the open document or the project id). The shell's dock sat on top of it — same place, same
 * z-index — so questions went to the shell's, without that context, and an ask meant for the page ran in both.
 * A page dock registers while mounted; the shell dock shows only while none is.
 */
let pageDocks = 0;
const pageDockListeners = new Set<() => void>();

function notifyPageDocks(): void {
    for (const l of pageDockListeners) l();
}

/** Called by a page's own dock when it mounts; returns its release (safe to call more than once). */
export function registerPageDock(): () => void {
    pageDocks += 1;
    notifyPageDocks();
    let released = false;
    return () => {
        if (released) return;
        released = true;
        pageDocks -= 1;
        notifyPageDocks();
    };
}

export function pageDockCount(): number {
    return pageDocks;
}

export function subscribePageDocks(listener: () => void): () => void {
    pageDockListeners.add(listener);
    return () => {
        pageDockListeners.delete(listener);
    };
}

/** Whether the shell's dock shows on this page: a dock page, not Home, and no page dock of its own. */
export function shellDockShown(pathname: string, pageDockCountNow: number): boolean {
    const segment = pathname.split("/").filter(Boolean)[1];
    return isDockPage(pathname) && segment !== "home" && pageDockCountNow === 0;
}
