/**
 * agentSessions.ts — one Hermes SessionDB thread per work unit.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Interactive chats already have unique chat ids. Unattended jobs (pre-grade,
 * email→calendar suggestion, overnight routines) must NOT share a dock page
 * session: Hermes hydrates that SessionDB and later sheets/events get ignored.
 *
 * Core provenance (the teacher's dock transcript) stays on `dock-<page>`.
 * The runtime session is `dock-<page>:<workId>` and is never mixed across items.
 */
const ID_SAFE = /[^a-zA-Z0-9._-]+/g;

/** Hermes chat id for ONE unattended job. `dockPage` may be `grading` or `dock-grading`. */
export function isolatedAgentChatId(dockPage: string, workId: string): string {
    const page = dockPage.replace(/^dock-/, "").trim() || "work";
    const id = String(workId || "")
        .replace(ID_SAFE, "")
        .slice(0, 80);
    return `dock-${page}:${id || "item"}`;
}
