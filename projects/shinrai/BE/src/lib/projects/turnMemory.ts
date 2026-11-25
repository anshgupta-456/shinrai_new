/**
 * projects/turnMemory.ts — what a project page's turn may remember.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * A project turn's tools read one project (readScope.ts), but its instructions also carried the whole workspace's
 * memory: durable facts learned in any chat, the open actions of the whole inbox and the handovers between page
 * assistants. Live 2026-11-24 the "Internship applications" project answered with "your workspace memory notes … HDFC
 * Bank maintenance". A project turn now keeps only what came from the project itself: facts learned in the project's
 * own chats (a fact records its chat as `source_ref: chat:<id>`, memory.ts), and open actions on the project's own
 * email threads and meetings. A fact or action that cannot say where it came from is left out, never assumed to belong.
 */
import type { Action } from "../actions/types.ts";

/** Keeps a durable fact only when it was learned in one of these chats. */
export function projectFactFilter(chats: ReadonlySet<string>): (sourceRef: string) => boolean {
    return (sourceRef) => typeof sourceRef === "string" && sourceRef.startsWith("chat:") && chats.has(sourceRef.slice(5));
}

/** The open actions that point at the project's own email threads or meetings. */
export function projectActions(
    actions: Action[],
    project: { threads: ReadonlySet<string>; meetings: ReadonlySet<string> },
): Action[] {
    return actions.filter((a) => {
        const ref = a.source_reference;
        if (!ref || typeof ref.id !== "string") return false;
        if (ref.kind === "email_thread") return project.threads.has(ref.id);
        if (ref.kind === "calendar_event") return project.meetings.has(ref.id);
        return false;
    });
}
