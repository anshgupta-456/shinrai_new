/**
 * projects/sorter.ts — automatic sorting: the periodic sweep, "Find everything about X", and "follow the parent".
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * The sweep looks at items with activity since its last look (with a 7-day overlap; the first sweep looks back 30
 * days), so one place catches every source — mail sync, uploads, attachments, transcripts, minutes, chats all land as
 * rows — without a hook in each pipeline. Older mail (a backfill) is covered by Find everything, run when a project is
 * created and on demand. Rules are cheap and run on every candidate; the Brain is asked once per project per run
 * (scoring the candidates' documents together); the model only for borderline items, a few per run.
 *
 * Writes go through store.applyAutoDecision, which never touches an item a person added or removed. Fail-soft: the
 * Brain or the model away → those signals are skipped; nothing throws out of a sweep.
 */
import type Database from "better-sqlite3";
import { addressesWrittenTo, readCatalog, meetingSharedFiles, ownAddresses, termFrequency, type CatalogItem } from "./catalog.ts";
import { ADD_AT, BULK_CAP, GENERIC_AT, MODEL_BAND, SUGGEST_AT, buildProfile, brainSignal, combine, matchItem, projectTerms, type Match } from "./match.ts";
import type { BrainPort } from "./brainMatch.ts";
import { projectQuery } from "./brainMatch.ts";
import type { ModelPort } from "./modelCheck.ts";
import {
    applyAutoDecision,
    declineAutomatically,
    getProject,
    getSweepMark,
    listItems,
    listProjects,
    setSweepMark,
    type ItemKind,
    type Ns,
    type Project,
} from "./store.ts";

const DAY = 86_400_000;
export const SWEEP_OVERLAP_MS = 7 * DAY;
export const FIRST_SWEEP_LOOKBACK_MS = 30 * DAY;
const MODEL_CHECKS_PER_RUN = 12;

export type SortPorts = { brain?: BrainPort | null; model?: ModelPort | null };

export type SortOutcome = {
    project_id: string;
    item_kind: ItemKind;
    item_id: string;
    title: string;
    change: "added" | "suggested" | "promoted" | "updated";
    score: number;
    reasons: string[];
};

export type SortReport = { looked_at: number; outcomes: SortOutcome[]; brain_used: boolean; model_checks: number };

const k = (kind: string, id: string) => `${kind}:${id}`;

/** Let Core answer other requests: a sort over the whole mailbox runs in steps, never as one long block. */
const giveWay = () => new Promise<void>((resolve) => setImmediate(resolve));

/** The project's words that are generic in this mailbox (in more than GENERIC_AT subjects and file names). */
function genericTermsOf(run: Run, project: Project): Set<string> {
    const out = new Set<string>();
    for (const t of projectTerms(project)) {
        try {
            if (termFrequency(run.db, run.ns, t) > GENERIC_AT) out.add(t.toLowerCase());
        } catch {
            /* counted as specific */
        }
    }
    return out;
}

type Run = {
    db: Database.Database;
    ns: Ns;
    ports: SortPorts;
    own: Set<string>;
    sharedIn: Map<string, string[]>;
    modelBudget: number;
    brainUsed: boolean;
    outcomes: SortOutcome[];
};

/** The addresses the user wrote to in a project's mail threads (for the organisation signal). */
function wroteTo(run: Run, memberRefs: { kind: ItemKind; id: string }[]): string[] {
    try {
        return addressesWrittenTo(run.db, run.ns, memberRefs.filter((r) => r.kind === "email_thread").map((r) => r.id), run.own);
    } catch {
        return [];
    }
}

const declinedReason = (why: string) => (why ? `the model: ${why}` : "the model says it does not belong");

/**
 * Suggestions the model was never asked about. A run asks about at most MODEL_CHECKS_PER_RUN items, so a project's
 * first Find everything left most of its borderline items as suggestions for good — and a project page's chat reads
 * only what is in the project (measured 2026-11-26: 313 waiting, 12 asked; asked about 31 of the rest, the model was
 * right about all 31). Each run spends what is left of its model budget on them, newest first: yes files the item (as
 * a fresh yes would), no withdraws the suggestion. A mailing is not asked about, as everywhere else.
 */
async function checkSuggestions(run: Run, project: Project): Promise<void> {
    const model = run.ports.model;
    if (!model || run.modelBudget <= 0) return;
    const { db, ns } = run;
    const waiting = new Map(
        listItems(db, ns, project.project_id, ["suggested"])
            // The fresh path asks only inside the band; a strongly suggested item is the person's to decide. The band also
            // keeps an item from being asked twice: a yes lifts its score to 0.85 or more, above the band.
            .filter((i) => i.score >= MODEL_BAND[0] && i.score < MODEL_BAND[1])
            .map((i) => [k(i.item_kind, i.item_id), i]),
    );
    if (!waiting.size) return;
    const items = readCatalog(db, ns, { only: [...waiting.values()].map((i) => ({ kind: i.item_kind, id: i.item_id })) })
        .filter((c) => !c.bulk)
        .sort((a, b) => b.at.localeCompare(a.at));
    if (!items.length) return;
    const memberRefs = listItems(db, ns, project.project_id, ["in"]).map((i) => ({ kind: i.item_kind, id: i.item_id }));
    const memberTitles = memberRefs.length ? readCatalog(db, ns, { only: memberRefs }).map((i) => i.title) : [];
    const about = { name: project.name, description: project.description, keywords: project.keywords, people: project.people, memberTitles };
    for (const item of items) {
        if (run.modelBudget <= 0) break;
        const row = waiting.get(k(item.kind, item.id));
        if (!row) continue;
        run.modelBudget -= 1;
        const v = await model.belongs(about, item);
        if (v === null) break; // the model is away: these wait for the next run
        if (!v.belongs) {
            declineAutomatically(db, ns, project.project_id, item.kind, item.id, { score: row.score, reasons: [declinedReason(v.why), ...row.reasons].slice(0, 3) });
            continue;
        }
        const score = combine([row.score, 0.85]);
        const reasons = [v.why ? `the model: ${v.why}` : "the model says it belongs", ...row.reasons].slice(0, 3);
        const state = score >= ADD_AT && project.auto_sort ? "in" : "suggested";
        const change = applyAutoDecision(db, ns, project.project_id, item.kind, item.id, { state, source: "model", score, reasons });
        if (change) run.outcomes.push({ project_id: project.project_id, item_kind: item.kind, item_id: item.id, title: item.title, change, score, reasons });
    }
}

/** Decide and write for one project over a set of candidate items. */
async function sortProject(run: Run, project: Project, candidates: CatalogItem[], knownBrain?: Map<string, number>): Promise<void> {
    const { db, ns } = run;
    const decided = new Set(listItems(db, ns, project.project_id, ["in", "suggested", "removed"]).map((i) => k(i.item_kind, i.item_id)));
    const memberRefs = listItems(db, ns, project.project_id, ["in"]).map((i) => ({ kind: i.item_kind, id: i.item_id }));
    const memberItems = memberRefs.length ? readCatalog(db, ns, { only: memberRefs }) : [];
    const profile = buildProfile(project, memberItems, run.own, wroteTo(run, memberRefs));

    // Candidates not yet decided for this project (an "in" item can still be re-scored upward by a later look, but the
    // sweep does not need to: its reasons were good enough to add it).
    const pool = candidates.filter((c) => !decided.has(k(c.kind, c.id)));

    // The Brain: score the pool's documents against the project's words (one search per 200 documents). Scores the
    // caller already has (Find everything's namespace search, same words) are used as they are, not asked again.
    const brainScores = new Map<string, number>(knownBrain ?? []);
    if (run.ports.brain && pool.length) {
        try {
            const docIds = pool.flatMap((c) => c.brainDocIds).filter((d) => !brainScores.has(d));
            if (docIds.length) for (const [d, s] of await run.ports.brain.scoreDocs(projectQuery(project), docIds)) brainScores.set(d, s);
            run.brainUsed = true;
        } catch {
            /* the Brain is away: no Brain signal this time */
        }
    }

    const genericTerms = genericTermsOf(run, project);
    const scored: { item: CatalogItem; m: Match }[] = [];
    for (const item of pool) {
        const best = Math.max(-Infinity, ...item.brainDocIds.map((d) => brainScores.get(d) ?? -Infinity));
        const m = matchItem(profile, item, { ownAddresses: run.own, sharedIn: run.sharedIn, genericTerms, ...(Number.isFinite(best) ? { brainScore: best } : {}) });
        if (m.score >= MODEL_BAND[0]) scored.push({ item, m });
    }
    // Strongest first, so the model budget goes to the items most likely to matter.
    scored.sort((a, b) => b.m.score - a.m.score);

    for (const { item, m } of scored) {
        let score = m.score;
        let source = m.source;
        let reasons = m.reasons;
        // A mailing stays capped whatever the model says: the model is not asked about it.
        const capped = item.bulk && reasons.includes("a mailing: not filed on words alone");
        if (!capped && run.ports.model && score >= MODEL_BAND[0] && score < MODEL_BAND[1] && run.modelBudget > 0) {
            run.modelBudget -= 1;
            const v = await run.ports.model.belongs(
                { name: project.name, description: project.description, keywords: project.keywords, people: project.people, memberTitles: memberItems.map((i) => i.title) },
                item,
            );
            if (v && v.belongs) {
                score = combine([score, 0.85]);
                source = "model";
                reasons = [v.why ? `the model: ${v.why}` : "the model says it belongs", ...reasons].slice(0, 3);
            } else if (v && !v.belongs) {
                // The model says no: not even a suggestion — and not asked again.
                declineAutomatically(db, ns, project.project_id, item.kind, item.id, { score, reasons: [declinedReason(v.why), ...reasons].slice(0, 3) });
                continue;
            }
        }
        if (score < SUGGEST_AT) continue;
        const state = score >= ADD_AT && project.auto_sort ? "in" : "suggested";
        const change = applyAutoDecision(db, ns, project.project_id, item.kind, item.id, { state, source, score, reasons });
        if (change) run.outcomes.push({ project_id: project.project_id, item_kind: item.kind, item_id: item.id, title: item.title, change, score, reasons });
    }
}

/**
 * Children follow their parent: after a thread or meeting joins a project (a person added it, or sorting did), its
 * attachments and the files shared in it join too, with the reason said. Rules only, no Brain or model.
 */
export function followChildren(db: Database.Database, ns: Ns, projectId: string): SortOutcome[] {
    const project = getProject(db, ns, projectId);
    if (!project || project.status !== "active") return [];
    const members = listItems(db, ns, projectId, ["in"]);
    const parents = new Set(members.filter((i) => i.item_kind === "email_thread" || i.item_kind === "meeting").map((i) => k(i.item_kind, i.item_id)));
    if (!parents.size) return [];
    const sharedIn = meetingSharedFiles(db, ns);
    const titles = new Map(readCatalog(db, ns, { only: members.map((m) => ({ kind: m.item_kind, id: m.item_id })) }).map((c) => [k(c.kind, c.id), c.title]));
    const out: SortOutcome[] = [];
    for (const f of readCatalog(db, ns, { kinds: ["file"] })) {
        let reason = "";
        if (f.parent && parents.has(k(f.parent.kind, f.parent.id))) reason = `attachment of ‘${(titles.get(k(f.parent.kind, f.parent.id)) ?? "").slice(0, 80)}’`;
        else {
            const mid = (sharedIn.get(f.id) ?? []).find((m) => parents.has(k("meeting", m)));
            if (mid) reason = `shared in ‘${(titles.get(k("meeting", mid)) ?? "").slice(0, 80)}’`;
        }
        if (!reason) continue;
        const change = applyAutoDecision(db, ns, projectId, "file", f.id, { state: "in", source: "follow", score: 1, reasons: [reason] });
        if (change) out.push({ project_id: projectId, item_kind: "file", item_id: f.id, title: f.title, change, score: 1, reasons: [reason] });
    }
    return out;
}

/** The periodic sweep for one namespace: items with activity since the last look, every active auto-sort project. */
export async function sweepNamespace(db: Database.Database, ns: Ns, ports: SortPorts, nowMs = Date.now()): Promise<SortReport> {
    const startedAt = new Date(nowMs).toISOString();
    const projects = listProjects(db, ns).filter((p) => p.auto_sort);
    const mark = getSweepMark(db, ns);
    const since = new Date(mark ? Date.parse(mark) - SWEEP_OVERLAP_MS : nowMs - FIRST_SWEEP_LOOKBACK_MS).toISOString();
    const run: Run = { db, ns, ports, own: ownAddresses(db, ns), sharedIn: meetingSharedFiles(db, ns), modelBudget: MODEL_CHECKS_PER_RUN, brainUsed: false, outcomes: [] };
    if (!projects.length) {
        setSweepMark(db, ns, startedAt);
        return { looked_at: 0, outcomes: [], brain_used: false, model_checks: 0 };
    }
    const candidates = readCatalog(db, ns, { since });
    // The sweep only asks the Brain about items it has not decided before: an undecided item from last week is
    // re-scored by the rules (cheap), but its documents are not re-searched every 3 minutes.
    const fresh = mark ? candidates.filter((c) => c.at >= mark) : candidates;
    const freshSet = new Set(fresh);
    for (const p of projects) {
        await sortProject({ ...run, ports: { brain: null, model: null } }, p, candidates.filter((c) => !freshSet.has(c))).catch(() => undefined);
        await sortProject(run, p, fresh).catch(() => undefined);
        await checkSuggestions(run, p).catch(() => undefined);
        run.outcomes.push(...followChildren(db, ns, p.project_id));
    }
    setSweepMark(db, ns, startedAt);
    return { looked_at: candidates.length, outcomes: run.outcomes, brain_used: run.brainUsed, model_checks: MODEL_CHECKS_PER_RUN - run.modelBudget };
}

/** Find everything about one project: every item through the rules, plus the Brain's namespace-wide matches. */
export async function discoverProject(db: Database.Database, ns: Ns, projectId: string, ports: SortPorts): Promise<SortReport | null> {
    const project = getProject(db, ns, projectId);
    if (!project) return null;
    const run: Run = { db, ns, ports, own: ownAddresses(db, ns), sharedIn: meetingSharedFiles(db, ns), modelBudget: MODEL_CHECKS_PER_RUN, brainUsed: false, outcomes: [] };
    const all = readCatalog(db, ns, {});
    await giveWay();
    const memberRows = listItems(db, ns, projectId, ["in"]);
    const memberRefs = memberRows.map((i) => ({ kind: i.item_kind, id: i.item_id }));
    const members = memberRefs.length ? readCatalog(db, ns, { only: memberRefs }) : [];
    const profile = buildProfile(project, members, run.own, wroteTo(run, memberRefs));
    // What the rules find plausible is scored in full (rules + the Brain inside that set + the model). Scoring the
    // whole mailbox document by document in the Brain would be thousands of searches; the Brain's own namespace-wide
    // search below brings in what the rules cannot see.
    const genericTerms = genericTermsOf(run, project);
    const plausible: CatalogItem[] = [];
    for (let i = 0; i < all.length; i++) {
        const c = all[i]!;
        if (matchItem(profile, c, { ownAddresses: run.own, sharedIn: run.sharedIn, genericTerms }).score >= 0.3) plausible.push(c);
        if (i % 1000 === 999) await giveWay(); // other requests run between batches
    }
    await sortProject(run, project, plausible);
    await brainFindPass(run, project, all);
    await checkSuggestions(run, project);
    run.outcomes.push(...followChildren(db, ns, projectId));
    return { looked_at: all.length, outcomes: run.outcomes, brain_used: run.brainUsed, model_checks: MODEL_CHECKS_PER_RUN - run.modelBudget };
}

/** The Brain's namespace-wide matches for a project, scored with the rules and the model like any candidate. */
async function brainFindPass(run: Run, project: Project, all: CatalogItem[]): Promise<void> {
    if (!run.ports.brain) return;
    const found = new Map<string, number>();
    try {
        for (const q of [projectQuery(project), ...project.keywords]) {
            for (const [d, s] of await run.ports.brain.findDocs(q, 40)) if ((found.get(d) ?? -Infinity) < s) found.set(d, s);
        }
        run.brainUsed = true;
    } catch {
        return;
    }
    const byDoc = new Map<string, CatalogItem>();
    for (const c of all) for (const d of c.brainDocIds) byDoc.set(d, c);
    const pool: CatalogItem[] = [];
    const seen = new Set<string>();
    for (const [d, s] of found) {
        const c = byDoc.get(d);
        if (!c || seen.has(k(c.kind, c.id)) || brainSignal(s) === 0) continue;
        seen.add(k(c.kind, c.id));
        pool.push(c);
    }
    await sortProject(run, project, pool, found);
}
