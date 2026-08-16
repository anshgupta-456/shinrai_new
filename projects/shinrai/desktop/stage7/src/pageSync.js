/**
 * Desktop page sync — refresh inbox/calendar mirrors into page-cache.
 * - mode=fixture: hermetic upsert into local-first mirrors (no Google)
 * - mode=live: try Google sync when credentials exist; fail-soft otherwise
 * Electron utilityProcess: fixture writes page-cache only; live = cache re-read.
 */
import {
  listPageFromCache,
  listPageFromMirror,
  writePageCache,
  PAGE_LIST_IDS,
} from "./pageList.js";

const SYNC_PAGES = new Set(["email", "calendar", "meetings", "all"]);

function normalizePages(page) {
  const raw = String(page || "all");
  if (raw === "all") return ["email", "calendar"];
  if (!SYNC_PAGES.has(raw) || raw === "all") return ["email", "calendar"];
  if (raw === "meetings") return ["meetings"];
  return [raw];
}

function applyEmailFixture(store, rows) {
  let n = 0;
  for (const r of rows || []) {
    if (!r?.thread_id || !r?.subject) continue;
    store.upsertInboxThread({
      thread_id: String(r.thread_id).slice(0, 128),
      account_id: String(r.account_id || "fixture"),
      subject: String(r.subject).slice(0, 240),
      snippet: String(r.snippet || "").slice(0, 400),
      unread: Number(r.unread) > 0 ? 1 : 0,
      message_count: Number(r.message_count) || 1,
      last_message_at: String(r.last_message_at || new Date().toISOString()),
    });
    n += 1;
  }
  return n;
}

function applyCalendarFixture(store, rows) {
  let n = 0;
  if ((rows || []).length) {
    store.upsertCalendarCal({
      cal_id: "fixture-primary",
      title: "Fixture",
      source: "fixture",
    });
  }
  for (const r of rows || []) {
    if (!r?.event_id || !r?.title || !r?.starts_at || !r?.ends_at) continue;
    store.upsertCalendarEvent({
      event_id: String(r.event_id).slice(0, 128),
      cal_id: "fixture-primary",
      title: String(r.title).slice(0, 240),
      starts_at: String(r.starts_at),
      ends_at: String(r.ends_at),
      location: String(r.location || "").slice(0, 240),
      origin: "fixture",
    });
    n += 1;
  }
  return n;
}

function applyMeetingsFixture(store, rows) {
  let n = 0;
  if (typeof store.upsertMeeting !== "function") return 0;
  for (const r of rows || []) {
    if (!r?.meeting_id || !r?.title) continue;
    store.upsertMeeting({
      meeting_id: String(r.meeting_id).slice(0, 120),
      title: String(r.title).slice(0, 240),
      starts_at: String(r.starts_at || ""),
      status: String(r.status || "transcribed"),
      has_transcript: Number(r.has_transcript) > 0 ? 1 : 0,
      has_minutes: Number(r.has_minutes) > 0 ? 1 : 0,
    });
    n += 1;
  }
  return n;
}

async function refreshCaches(opts, pages) {
  const out = {};
  for (const page of pages) {
    if (!PAGE_LIST_IDS.has(page)) continue;
    const listed = await listPageFromMirror({
      tenant: opts.tenant,
      product: opts.product,
      page,
      env: opts.env,
      openMirrorStore: opts.openMirrorStore,
    });
    out[page] = {
      ok: listed.ok === true,
      count: listed.count || 0,
      source: listed.source || "empty",
    };
  }
  return out;
}

/**
 * Fork Core path — mirrors + page-cache.
 */
export async function syncPagesFromMirror(opts) {
  const tenant = String(opts.tenant || "");
  const product = opts.product === "education" ? "education" : "corporate";
  const env = opts.env || process.env;
  const mode = opts.mode === "fixture" ? "fixture" : "live";
  const pages = normalizePages(opts.page);
  if (!tenant || env.SHINRAI_LOCAL_FIRST !== "1") {
    return { ok: false, error: "local_first_required" };
  }

  const result = {
    ok: true,
    core: true,
    mode,
    pages,
    synced: false,
    reason: null,
    applied: {},
    lists: {},
  };

  if (mode === "fixture") {
    const { openMirrorStore } = await opts.openMirrorStore();
    const store = openMirrorStore(tenant, product, env);
    const fx = opts.fixture || {};
    if (pages.includes("email")) {
      result.applied.email = applyEmailFixture(store, fx.email);
    }
    if (pages.includes("calendar")) {
      result.applied.calendar = applyCalendarFixture(store, fx.calendar);
    }
    if (pages.includes("meetings")) {
      result.applied.meetings = applyMeetingsFixture(store, fx.meetings);
    }
    result.synced = true;
    result.reason = "fixture";
  } else {
    // Live Google — only email/calendar; fail-soft when disconnected.
    const livePages = pages.filter((p) => p === "email" || p === "calendar");
    try {
      const syncMod = await opts.openGoogleSync();
      if (livePages.includes("email")) {
        const inbox = await syncMod.syncInboxOnce(tenant, product);
        result.applied.email = inbox.threads_synced;
        result.synced = true;
      }
      if (livePages.includes("calendar")) {
        const n = await syncMod.syncCalendarOnce(tenant, product);
        result.applied.calendar = n;
        result.synced = true;
      }
      result.reason = result.synced ? "google" : "noop";
    } catch (err) {
      result.reason =
        err?.name === "GoogleNotConnectedError" ||
        /not connected|no.?account/i.test(String(err?.message || err))
          ? "no_account"
          : "sync_failed";
      result.error = String(err?.message || err).slice(0, 240);
    }
  }

  result.lists = await refreshCaches(
    { tenant, product, env, openMirrorStore: opts.openMirrorStore },
    pages,
  );

  return result;
}

/**
 * Electron path — page-cache only (no better-sqlite3).
 */
export function syncPagesFromCache(opts) {
  const tenant = String(opts.tenant || "");
  const product = opts.product === "education" ? "education" : "corporate";
  const env = opts.env || process.env;
  const dataRoot = env.SHINRAI_DATA_ROOT;
  const mode = opts.mode === "fixture" ? "fixture" : "live";
  const pages = normalizePages(opts.page);
  if (!tenant || !dataRoot) {
    return { ok: false, error: "bad_page_sync_args" };
  }

  const result = {
    ok: true,
    core: true,
    mode,
    pages,
    synced: false,
    reason: null,
    applied: {},
    lists: {},
    transport: "cache",
  };

  if (mode === "fixture") {
    const fx = opts.fixture || {};
    if (pages.includes("email") && Array.isArray(fx.email)) {
      const items = fx.email
        .filter((r) => r && (r.id || r.thread_id) && (r.title || r.subject))
        .map((r) => ({
          id: String(r.id || r.thread_id).slice(0, 128),
          title: String(r.title || r.subject).slice(0, 240),
          subtitle: String(r.subtitle || r.snippet || "").slice(0, 400),
          at: String(r.at || r.last_message_at || ""),
          badge: Number(r.unread) > 0 || r.badge === "unread" ? "unread" : "",
        }));
      writePageCache(dataRoot, tenant, product, "email", items);
      result.applied.email = items.length;
      result.synced = true;
    }
    if (pages.includes("calendar") && Array.isArray(fx.calendar)) {
      const items = fx.calendar
        .filter((r) => r && (r.id || r.event_id) && r.title)
        .map((r) => ({
          id: String(r.id || r.event_id).slice(0, 128),
          title: String(r.title).slice(0, 240),
          subtitle: String(r.subtitle || r.location || "").slice(0, 400),
          at: String(r.at || r.starts_at || ""),
          badge: "",
        }));
      writePageCache(dataRoot, tenant, product, "calendar", items);
      result.applied.calendar = items.length;
      result.synced = true;
    }
    if (pages.includes("meetings") && Array.isArray(fx.meetings)) {
      const items = fx.meetings
        .filter((r) => r && (r.id || r.meeting_id) && r.title)
        .map((r) => ({
          id: String(r.id || r.meeting_id).slice(0, 128),
          title: String(r.title).slice(0, 240),
          subtitle: String(r.subtitle || r.status || "").slice(0, 400),
          at: String(r.at || r.starts_at || ""),
          badge: r.badge || "",
        }));
      writePageCache(dataRoot, tenant, product, "meetings", items);
      result.applied.meetings = items.length;
      result.synced = true;
    }
    result.reason = "fixture_cache";
  } else {
    result.reason = "electron_cache_only";
    result.synced = false;
  }

  for (const page of pages) {
    const listed = listPageFromCache({ tenant, product, page, env });
    result.lists[page] = {
      ok: listed.ok === true,
      count: listed.count || 0,
      source: listed.source || "empty",
    };
  }
  return result;
}
