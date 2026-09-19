/**
 * rosterSuggest.ts — put OCR name-block matches first in the bind picker (D-001).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Suggestion is display order only. Bind still requires an explicit teacher click.
 */
export function rankRosterByHint<T extends { student_id: string }>(
    students: readonly T[],
    suggestedIds: readonly string[],
): T[] {
    const byId = new Map(students.map((s) => [s.student_id, s]));
    const seen = new Set<string>();
    const first: T[] = [];
    for (const id of suggestedIds) {
        const row = byId.get(id);
        if (!row || seen.has(id)) continue;
        seen.add(id);
        first.push(row);
    }
    const rest = students.filter((s) => !seen.has(s.student_id));
    return [...first, ...rest];
}
