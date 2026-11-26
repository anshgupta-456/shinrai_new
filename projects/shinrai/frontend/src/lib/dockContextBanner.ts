import type { Messages } from "./i18n";

/** Human-readable dock context strip — derived from the structured context pages pass to the model. */
export function dockContextBanner(context: string, page: string, messages: Messages): string {
    const pageLabel =
        page === "email"
            ? messages.email
            : page === "calendar"
              ? messages.calendar
              : page === "meetings"
                ? messages.meetings
                : page === "files"
                  ? messages.files
                  : page === "brain"
                    ? messages.brain
                    : page === "grading"
                      ? messages.grading
                      : page === "exams"
                        ? messages.exams
                      : page === "sketch"
                      ? messages.sketch
                      : page.startsWith("project-")
                        ? messages.projects // never the internal key ("project-prj_…")
                        : page;

    const line = context.split("\n")[0].trim();
    let detail = line;

    const pick = (re: RegExp, fn: (m: RegExpMatchArray) => string): boolean => {
        const m = line.match(re);
        if (!m) return false;
        detail = fn(m);
        return true;
    };

    if (
        pick(/^Sketch CAD job: (.+?) \(/, (m) => m[1]) ||
        pick(/^Selected email thread: "(.+)"$/, (m) => m[1]) ||
        pick(/^Inbox overview: (\d+) threads?, (\d+) unread/, (m) =>
            messages.dockContextInbox
                .replace("{threads}", m[1])
                .replace("{unread}", m[2]),
        ) ||
        pick(/^Selected event: "(.+?)"/, (m) => m[1]) ||
        pick(/^Visible week starting (\d{4}-\d{2}-\d{2}): (.+)$/, (m) => {
            const tail = m[2] === "no events" ? messages.noEventsThisWeek : m[2].slice(0, 72);
            return messages.dockContextWeek.replace("{date}", m[1]).replace("{summary}", tail);
        }) ||
        pick(/^Selected meeting: "(.+?)"/, (m) => m[1]) ||
        pick(/^Today's meetings \((\d+)\):/, (m) =>
            messages.dockContextMeetingsToday.replace("{n}", m[1]),
        ) ||
        pick(/^Selected file: ([^(]+)/, (m) => m[1].trim()) ||
        pick(/^(\d+) files indexed in the knowledge base\.$/, (m) =>
            messages.dockContextFilesIndexed.replace("{n}", m[1]),
        ) ||
        pick(/^Selected submission file_id: [^,]+, name: ([^(]+)/, (m) => m[1].trim()) ||
        pick(/^(\d+) submissions uploaded; (\d+) grade drafts awaiting approval\.$/, (m) =>
            messages.dockContextGradingQueue
                .replace("{submissions}", m[1])
                .replace("{pending}", m[2]),
        ) ||
        pick(/^Selected exam source: ([^(]+)/, (m) => m[1].trim()) ||
        pick(
            /^(\d+) exam sources uploaded; (\d+) published exams; (\d+) drafts awaiting approval\.$/,
            (m) =>
                messages.dockContextExamsQueue
                    .replace("{sources}", m[1])
                    .replace("{exams}", m[2])
                    .replace("{pending}", m[3]),
        ) ||
        pick(/^Selected knowledge chunk from "(.+?)" \(p\.(\d+)\)/, (m) =>
            messages.dockContextBrainChunk
                .replace("{title}", m[1])
                .replace("{page}", m[2]),
        ) ||
        pick(/^User is searching the knowledge base for: "(.+?)"/, (m) =>
            messages.dockContextBrainSearch.replace("{query}", m[1]),
        ) ||
        pick(/^Project page: (.+)\. (\d+) items\b/, (m) =>
            messages.dockContextProject.replace("{name}", m[1]).replace("{n}", m[2]),
        )
    ) {
        /* matched */
    } else if (detail.length > 96) {
        detail = `${detail.slice(0, 93)}…`;
    }

    return `${pageLabel} · ${detail}`;
}
