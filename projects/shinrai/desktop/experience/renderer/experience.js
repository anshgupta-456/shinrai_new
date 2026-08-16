/**
 * Renderer bootstrap — presentation only.
 * In Electron, host injects Core transport via MessagePort; this module talks to a façade.
 * Standalone: set window.__SHINRAI_EXPERIENCE__ from main/preload.
 */

import { DesktopExperience, MemoryStorage, isDesktopExperienceEnabled } from "../src/index.js";

function hostConfig() {
  const g = globalThis;
  return (
    g.__SHINRAI_EXPERIENCE__ || {
      baseUrl: "http://127.0.0.1:3001",
      getHeaders: () => ({}),
      storage: new MemoryStorage(),
    }
  );
}

async function main() {
  if (!isDesktopExperienceEnabled(globalThis.__SHINRAI_ENV__ || {}) && !hostConfig().force) {
    document.body.innerHTML =
      "<p style='padding:24px;font-family:sans-serif'>Desktop Experience disabled. Set SHINRAI_DESKTOP_EXPERIENCE=1.</p>";
    return;
  }

  const cfg = hostConfig();
  const exp = new DesktopExperience({
    baseUrl: cfg.baseUrl,
    getHeaders: cfg.getHeaders,
    fetchImpl: cfg.fetchImpl,
    storage: cfg.storage || new MemoryStorage(),
    workspaceId: cfg.workspaceId || null,
    projectId: cfg.projectId || null,
    workspaceRoot: cfg.workspaceRoot || null,
  });

  const treeEl = document.getElementById("exp-tree");
  const tabsEl = document.getElementById("exp-tabs");
  const activityEl = document.getElementById("exp-activity");
  const notifEl = document.getElementById("exp-notifications");
  const historyEl = document.getElementById("exp-history");
  const dlg = document.getElementById("exp-switcher-dlg");
  const listEl = document.getElementById("exp-switcher-list");

  function renderTabs() {
    tabsEl.innerHTML = "";
    for (const t of exp.tabs.state.open) {
      const el = document.createElement("button");
      el.type = "button";
      el.className = "exp-tab";
      el.textContent = t.title;
      el.dataset.dirty = String(t.dirty);
      el.dataset.pinned = String(t.pinned);
      el.onclick = () => {
        exp.tabs.state.active_id = t.id;
        exp.tabs.persist();
        renderTabs();
      };
      tabsEl.appendChild(el);
    }
  }

  function renderTree() {
    if (!exp.explorer) {
      treeEl.textContent = "No workspace attached.";
      return;
    }
    treeEl.innerHTML = "";
    const win = exp.explorer.visibleRows({ start: 0, count: 200 });
    for (const row of win.items) {
      const el = document.createElement("div");
      el.className = "exp-tree-row";
      el.dataset.kind = row.node.kind;
      el.style.paddingLeft = `${10 + row.depth * 12}px`;
      el.textContent = `${row.node.expanded ? "▾" : "▸"} ${row.node.name}`;
      el.onclick = async () => {
        if (row.node.kind === "file") {
          exp.tabs.openTab({ path: row.node.path || row.node.name, workspaceId: exp.workspaceId });
          exp.history.record({
            category: "file",
            label: row.node.name,
            value: row.node.path,
          });
          renderTabs();
          renderHistory();
          return;
        }
        if (row.node.expanded) exp.explorer.collapse(row.node.id);
        else await exp.explorer.expand(row.node.id);
        renderTree();
      };
      treeEl.appendChild(el);
    }
  }

  function renderActivity() {
    const parts = [
      ["Running pipelines", exp.activity.runningPipelines()],
      ["Failed pipelines", exp.activity.failedPipelines()],
      ["Queued tasks", exp.activity.queuedTasks()],
      ["Recent recipes", exp.activity.recentRecipes()],
    ];
    activityEl.innerHTML = parts
      .map(
        ([title, items]) =>
          `<h3>${title}</h3>` +
          items
            .slice(0, 8)
            .map(
              (i) =>
                `<div class="exp-item" data-state="${i.state}">${i.title} · ${i.state}</div>`,
            )
            .join(""),
      )
      .join("");
  }

  function renderNotifications() {
    const unread = exp.notifications.unreadCount();
    const list = exp.notifications.list({ count: 12 }).items;
    notifEl.innerHTML =
      `<h3>Notifications (${unread})</h3>` +
      list
        .map(
          (n) =>
            `<div class="exp-item">${n.title}` +
            `<button type="button" data-id="${n.id}" class="exp-dismiss">×</button></div>`,
        )
        .join("");
    notifEl.querySelectorAll(".exp-dismiss").forEach((btn) => {
      btn.addEventListener("click", () => {
        exp.notifications.dismiss(btn.getAttribute("data-id"));
        renderNotifications();
      });
    });
  }

  function renderHistory() {
    const tl = exp.history.timeline({ count: 12 }).items;
    historyEl.innerHTML =
      "<h3>History</h3>" +
      tl.map((e) => `<div class="exp-item">${e.category}: ${e.label}</div>`).join("");
  }

  document.getElementById("exp-switcher-btn").onclick = async () => {
    await exp.switcher.refreshCatalog().catch(() => []);
    const q = document.getElementById("exp-switcher-q");
    const paint = () => {
      const hits = exp.switcher.search(q.value);
      listEl.innerHTML = hits
        .map((w) => `<li><button type="button" data-id="${w.id}">${w.name}</button></li>`)
        .join("");
      listEl.querySelectorAll("button").forEach((b) => {
        b.onclick = async () => {
          const ws = hits.find((x) => x.id === b.dataset.id);
          if (!ws) return;
          await exp.attachWorkspace({ workspaceId: ws.id, name: ws.name, product: ws.product });
          dlg.close();
          renderTree();
          renderActivity();
        };
      });
    };
    q.oninput = paint;
    paint();
    dlg.showModal();
  };

  document.getElementById("exp-search").onchange = async (ev) => {
    const q = ev.target.value;
    if (!exp.explorer) return;
    const hits = await exp.explorer.search(q).catch(() => []);
    exp.history.record({ category: "search", label: q });
    renderHistory();
    treeEl.innerHTML = hits
      .slice(0, 50)
      .map((h) => {
        const label = typeof h === "string" ? h : h.path || h.name || JSON.stringify(h);
        return `<div class="exp-tree-row">${label}</div>`;
      })
      .join("");
  };

  document.getElementById("exp-settings-btn").onclick = () => {
    alert(JSON.stringify(exp.settings.state, null, 2));
  };

  if (exp.workspaceId) {
    await exp.attachWorkspace({
      workspaceId: exp.workspaceId,
      projectId: exp.projectId,
      workspaceRoot: exp.workspaceRoot,
    });
    try {
      exp.startSse();
    } catch {
      /* host may feed MessagePort ingest instead */
    }
  }

  renderTree();
  renderTabs();
  renderActivity();
  renderNotifications();
  renderHistory();

  globalThis.__SHINRAI_EXPERIENCE_INSTANCE__ = exp;
}

void main();
