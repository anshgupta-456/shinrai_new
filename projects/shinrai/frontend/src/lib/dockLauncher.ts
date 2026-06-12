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
