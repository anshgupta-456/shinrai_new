/**
 * Desktop page list — email/calendar/meetings for shell cockpits.
 * Fork Core reads local-first catalog mirrors; Electron reads page-cache JSON
 * (no better-sqlite3 in utilityProcess). Same workspace id hashing as BE.
 */
import { createHash } from "node:crypto";
import fs from "node:fs";
import path from "node:path";

const PAGES = new Set(["email", "calendar", "meetings"]);

export function localWorkspaceId(tenant, product) {
  const h = createHash("sha256")
    .update(`${String(tenant).trim()}\0${String(product).trim()}`, "utf8")
    .digest("hex");
  return `ws_${h.slice(0, 24)}`;
}

export function pageCachePath(dataRoot, tenant, product, page) {
  const ws = localWorkspaceId(tenant, product);
  return path.join(dataRoot, "workspaces", ws, "page-cache", `${page}.json`);
}

export function readPageCache(dataRoot, tenant, product, page) {
  try {
    const file = pageCachePath(dataRoot, tenant, product, page);
    if (!fs.existsSync(file)) return null;
    const raw = JSON.parse(fs.readFileSync(file, "utf8"));
    if (!raw || !Array.isArray(raw.items)) return null;
    return {
      page: String(raw.page || page),
      updated_at: raw.updated_at || null,
      items: raw.items
        .filter((it) => it && it.id && it.title)
        .map((it) => ({
          id: String(it.id).slice(0, 128),
          title: String(it.title).slice(0, 240),
          subtitle: String(it.subtitle || "").slice(0, 400),
          at: it.at ? String(it.at) : "",
          badge: it.badge ? String(it.badge).slice(0, 32) : "",
        }))
        .slice(0, 50),
    };
  } catch {
    return null;
  }
}

export function writePageCache(dataRoot, tenant, product, page, items) {
  const file = pageCachePath(dataRoot, tenant, product, page);
  fs.mkdirSync(path.dirname(file), { recursive: true });
  const payload = {
    page,
    updated_at: new Date().toISOString(),
    items: (items || []).slice(0, 50),
  };
  fs.writeFileSync(file, JSON.stringify(payload, null, 2) + "\n", "utf8");
  return file;
}

export function itemsFromInboxThreads(rows) {
  return (rows || []).map((r) => ({
    id: String(r.thread_id),
    title: String(r.subject || "(no subject)").slice(0, 240),
    subtitle: String(r.snippet || "").slice(0, 400),
    at: String(r.last_message_at || ""),
    badge: Number(r.unread) > 0 ? "unread" : "",
  }));
}

export function itemsFromCalendarEvents(rows) {
  return (rows || []).map((r) => ({
    id: String(r.event_id),
    title: String(r.title || "(untitled)").slice(0, 240),
    subtitle: [r.location, r.starts_at].filter(Boolean).join(" · ").slice(0, 400),
    at: String(r.starts_at || ""),
    badge: "",
  }));
}

export function itemsFromMeetings(rows) {
  return (rows || []).map((r) => {
    const bits = [];
    if (r.status) bits.push(String(r.status));
    if (Number(r.has_transcript) > 0) bits.push("transcript");
    if (Number(r.has_minutes) > 0) bits.push("minutes");
    return {
      id: String(r.meeting_id),
      title: String(r.title || "(untitled meeting)").slice(0, 240),
      subtitle: bits.join(" · ").slice(0, 400),
      at: String(r.starts_at || r.updated_at || ""),
      badge:
        Number(r.has_minutes) > 0
          ? "minutes"
          : Number(r.has_transcript) > 0
            ? "ready"
            : "",
    };
  });
}

/**
 * Mirror-backed list (fork Core). Writes page-cache for Electron readers.
 */
export async function listPageFromMirror(opts) {
  const tenant = String(opts.tenant || "");
  const product = opts.product === "education" ? "education" : "corporate";
  const page = String(opts.page || "");
  const env = opts.env || process.env;
  const dataRoot = env.SHINRAI_DATA_ROOT;
  if (!PAGES.has(page) || !tenant || !dataRoot) {
    return { ok: false, error: "bad_page_list_args" };
  }

  const { openMirrorStore } = await opts.openMirrorStore();
  const store = openMirrorStore(tenant, product, env);
  let items = [];
  let source = "empty";

  if (page === "email") {
    items = itemsFromInboxThreads(store.listInboxThreads(30));
    source = items.length ? "mirror" : "empty";
    writePageCache(dataRoot, tenant, product, page, items);
  } else if (page === "calendar") {
    const from = new Date().toISOString();
    const to = new Date(Date.now() + 7 * 864e5).toISOString();
    items = itemsFromCalendarEvents(store.listCalendarEvents(from, to));
    source = items.length ? "mirror" : "empty";
    writePageCache(dataRoot, tenant, product, page, items);
  } else if (page === "meetings") {
    if (typeof store.listMeetings === "function") {
      items = itemsFromMeetings(store.listMeetings(30));
      source = items.length ? "mirror" : "empty";
      writePageCache(dataRoot, tenant, product, page, items);
    } else {
      const cached = readPageCache(dataRoot, tenant, product, page);
      if (cached?.items?.length) {
        items = cached.items;
        source = "cache";
      }
    }
  }

  return {
    ok: true,
    core: true,
    page,
    items,
    source,
    count: items.length,
  };
}

/** Electron / no-sqlite path — page-cache JSON only. */
export function listPageFromCache(opts) {
  const tenant = String(opts.tenant || "");
  const product = opts.product === "education" ? "education" : "corporate";
  const page = String(opts.page || "");
  const env = opts.env || process.env;
  const dataRoot = env.SHINRAI_DATA_ROOT;
  if (!PAGES.has(page) || !tenant || !dataRoot) {
    return { ok: false, error: "bad_page_list_args" };
  }
  const cached = readPageCache(dataRoot, tenant, product, page);
  const items = cached?.items || [];
  return {
    ok: true,
    core: true,
    page,
    items,
    source: items.length ? "cache" : "empty",
    count: items.length,
  };
}

export { PAGES as PAGE_LIST_IDS };
