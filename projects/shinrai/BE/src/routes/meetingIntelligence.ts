/**
 * Programme B — Meeting Intelligence HTTP façade.
 * Consumes Meetings Runtime; never calls Spark/SIL directly.
 * Mounted when SHINRAI_MEETING_INTELLIGENCE=1.
 */
import { Router } from "express";
import { productOf, requireAuth, tenantOf } from "../middleware/auth.ts";
import { parseUiLocale } from "../lib/google/triage.ts";
import {
    isMeetingIntelligenceEnabled,
    listMeetingRecipes,
    listMeetingWorkspace,
    getMeetingMetadata,
    buildTranscriptView,
    buildTimeline,
    searchTranscript,
    addBookmark,
    listBookmarks,
    addHighlight,
    listHighlights,
    extractActions,
    listActions,
    setActionCompleted,
    setActionPriority,
    exportActions,
    bindMeetingToCalendar,
    getCalendarBinding,
    buildMeetingMemory,
    searchMeetingsIntelligence,
    executeMeetingRecipe,
} from "../lib/meetingIntelligence/index.ts";
import type { Product } from "../lib/product.ts";

function requireFlag(_req: unknown, res: import("express").Response, next: () => void): void {
    if (!isMeetingIntelligenceEnabled()) {
        res.status(404).json({ error: "not_found" });
        return;
    }
    next();
}

export function meetingIntelligenceRouter(): Router {
    const router = Router();
    router.use(requireFlag);

    router.get("/meeting-intel/recipes", requireAuth, (_req, res) => {
        res.json({ wave: "programme-b", recipes: listMeetingRecipes() });
    });

    router.get("/meeting-intel/workspace", requireAuth, (req, res) => {
        const product = productOf(req, res);
        if (!product) return;
        const folder =
            typeof req.query.folder === "string" ? (req.query.folder as "all") : "all";
        const limit =
            typeof req.query.limit === "string" ? Number(req.query.limit) : 100;
        res.json({
            meetings: listMeetingWorkspace(tenantOf(res), product as Product, {
                folder,
                limit: Number.isFinite(limit) ? limit : 100,
            }),
        });
    });

    router.get("/meeting-intel/meetings/:id", requireAuth, (req, res) => {
        const product = productOf(req, res);
        if (!product) return;
        const out = getMeetingMetadata(tenantOf(res), product as Product, req.params.id);
        if (!out.meeting && !out.files.length) {
            res.status(404).json({ error: "not_found" });
            return;
        }
        res.json(out);
    });

    router.get("/meeting-intel/meetings/:id/transcript-view", requireAuth, (req, res) => {
        const product = productOf(req, res);
        if (!product) return;
        const out = buildTranscriptView(tenantOf(res), product as Product, req.params.id);
        res.status(out.ok ? 200 : 404).json(out);
    });

    router.get("/meeting-intel/meetings/:id/timeline", requireAuth, (req, res) => {
        const product = productOf(req, res);
        if (!product) return;
        const out = buildTimeline(tenantOf(res), product as Product, req.params.id);
        res.status(out.ok ? 200 : 404).json(out);
    });

    router.get("/meeting-intel/meetings/:id/transcript-search", requireAuth, (req, res) => {
        const product = productOf(req, res);
        if (!product) return;
        const q = typeof req.query.q === "string" ? req.query.q : "";
        res.json({
            hits: searchTranscript(tenantOf(res), product as Product, req.params.id, q),
        });
    });

    router.get("/meeting-intel/meetings/:id/bookmarks", requireAuth, (req, res) => {
        res.json({ bookmarks: listBookmarks(tenantOf(res), req.params.id) });
    });

    router.post("/meeting-intel/meetings/:id/bookmarks", requireAuth, (req, res) => {
        const b = addBookmark(tenantOf(res), req.params.id, {
            start_s: Number(req.body?.start_s) || 0,
            label: typeof req.body?.label === "string" ? req.body.label : "bookmark",
            segment_id: typeof req.body?.segment_id === "string" ? req.body.segment_id : undefined,
        });
        res.status(201).json({ bookmark: b });
    });

    router.get("/meeting-intel/meetings/:id/highlights", requireAuth, (req, res) => {
        res.json({ highlights: listHighlights(tenantOf(res), req.params.id) });
    });

    router.post("/meeting-intel/meetings/:id/highlights", requireAuth, (req, res) => {
        const h = addHighlight(tenantOf(res), req.params.id, {
            start_s: Number(req.body?.start_s) || 0,
            end_s: Number(req.body?.end_s) || 0,
            text: typeof req.body?.text === "string" ? req.body.text : "",
            color: typeof req.body?.color === "string" ? req.body.color : undefined,
        });
        res.status(201).json({ highlight: h });
    });

    router.get("/meeting-intel/meetings/:id/actions", requireAuth, (req, res) => {
        const product = productOf(req, res);
        if (!product) return;
        const tenant = tenantOf(res);
        let actions = listActions(tenant, req.params.id);
        if (!actions.length || req.query.refresh === "1") {
            actions = extractActions(tenant, product as Product, req.params.id);
        }
        res.json({ actions });
    });

    router.get("/meeting-intel/meetings/:id/actions/export", requireAuth, (req, res) => {
        const format = req.query.format === "csv" ? "csv" : "markdown";
        const body = exportActions(tenantOf(res), req.params.id, format);
        res.type(format === "csv" ? "text/csv" : "text/markdown").send(body);
    });

    router.post("/meeting-intel/meetings/:id/actions/:actionId/complete", requireAuth, (req, res) => {
        const item = setActionCompleted(
            tenantOf(res),
            req.params.id,
            req.params.actionId,
            req.body?.completed !== false,
        );
        if (!item) {
            res.status(404).json({ error: "not_found" });
            return;
        }
        res.json({ action: item });
    });

    router.post("/meeting-intel/meetings/:id/actions/:actionId/priority", requireAuth, (req, res) => {
        const priority = req.body?.priority;
        if (priority !== "low" && priority !== "normal" && priority !== "high") {
            res.status(400).json({ error: "invalid_request" });
            return;
        }
        const item = setActionPriority(tenantOf(res), req.params.id, req.params.actionId, priority);
        if (!item) {
            res.status(404).json({ error: "not_found" });
            return;
        }
        res.json({ action: item });
    });

    router.post("/meeting-intel/meetings/:id/calendar/bind", requireAuth, (req, res) => {
        const event = req.body?.event || {
            event_id: typeof req.body?.event_id === "string" ? req.body.event_id : req.params.id,
            title: req.body?.title,
            starts_at: req.body?.starts_at,
            ends_at: req.body?.ends_at,
            description: req.body?.description,
        };
        const actions = listActions(tenantOf(res), req.params.id);
        const binding = bindMeetingToCalendar(tenantOf(res), req.params.id, event, actions);
        res.json({ binding });
    });

    router.get("/meeting-intel/meetings/:id/calendar", requireAuth, (req, res) => {
        const binding = getCalendarBinding(tenantOf(res), req.params.id);
        if (!binding) {
            res.status(404).json({ error: "not_found" });
            return;
        }
        res.json({ binding });
    });

    router.get("/meeting-intel/meetings/:id/memory", requireAuth, (req, res) => {
        const product = productOf(req, res);
        if (!product) return;
        res.json({
            memory: buildMeetingMemory(tenantOf(res), product as Product, req.params.id),
        });
    });

    router.get("/meeting-intel/search", requireAuth, (req, res) => {
        const product = productOf(req, res);
        if (!product) return;
        const q = typeof req.query.q === "string" ? req.query.q : "";
        const meetingId =
            typeof req.query.meeting_id === "string" ? req.query.meeting_id : null;
        res.json({
            hits: searchMeetingsIntelligence(tenantOf(res), product as Product, q, {
                meeting_id: meetingId,
            }),
        });
    });

    router.post("/meeting-intel/run", requireAuth, async (req, res) => {
        const product = productOf(req, res);
        if (!product) return;
        const locale = parseUiLocale(req.body?.locale ?? req.query.locale);
        const out = await executeMeetingRecipe({
            tenantId: tenantOf(res),
            product: product as Product,
            utterance: typeof req.body?.utterance === "string" ? req.body.utterance : null,
            recipe_id: typeof req.body?.recipe_id === "string" ? req.body.recipe_id : null,
            meeting_id: typeof req.body?.meeting_id === "string" ? req.body.meeting_id : null,
            query: typeof req.body?.query === "string" ? req.body.query : null,
            locale,
            title: typeof req.body?.title === "string" ? req.body.title : null,
            calendar_event:
                req.body?.calendar_event && typeof req.body.calendar_event === "object"
                    ? req.body.calendar_event
                    : null,
            accept_low_confidence: req.body?.accept_low_confidence === true,
        });
        res.status(out.ok ? 200 : 409).json(out);
    });

    return router;
}
