/**
 * Shell renderer — picker + DESIGN-LANGUAGE product chrome + rail page surfaces.
 * No secrets in the DOM. Honest empty states only (no fake mailbox/threads).
 */
const api = window.shinraiShell;

const pickerEl = document.getElementById("picker");
const openEl = document.getElementById("open");
const listEl = document.getElementById("workspace-list");
const emptyEl = document.getElementById("empty");
const statusEl = document.getElementById("status");
const openStatus = document.getElementById("open-status");
const openProduct = document.getElementById("open-product");
const openWorkspaceEl = document.getElementById("open-workspace");
const contentEl = document.getElementById("content");
const pageTitle = document.getElementById("page-title");
const pageLede = document.getElementById("page-lede");
const pageBody = document.getElementById("page-body");
const briefMine = document.getElementById("brief-mine");
const briefNeeds = document.getElementById("brief-needs");
const briefGenius = document.getElementById("brief-genius");
const railEl = document.getElementById("rail");
const btnSwitch = document.getElementById("btn-switch");
const btnLocale = document.getElementById("btn-locale");
const btnPageRefresh = document.getElementById("btn-page-refresh");

const SYNC_PAGES = new Set(["email", "calendar", "meetings"]);

/** Product rails — ids match PAGE_DEFS keys. */
const RAILS = Object.freeze({
  corporate: [
    "assistant",
    "email",
    "calendar",
    "meetings",
    "files",
    "brain",
    "approvals",
  ],
  education: ["assistant", "grading", "exams", "files", "brain", "approvals"],
});

const RAIL_LABEL = Object.freeze({
  en: {
    assistant: "Assistant",
    email: "Email",
    calendar: "Calendar",
    meetings: "Meetings",
    files: "Files",
    brain: "Brain",
    approvals: "Approvals",
    grading: "Grading",
    exams: "Exams",
  },
  ja: {
    assistant: "アシスタント",
    email: "メール",
    calendar: "カレンダー",
    meetings: "会議",
    files: "ファイル",
    brain: "Brain",
    approvals: "承認",
    grading: "採点",
    exams: "試験",
  },
});

/**
 * Page surfaces — DESIGN-LANGUAGE §1/§2. Honest empties; Approvals has no dock.
 */
const PAGE_DEFS = Object.freeze({
  assistant: {
    en: {
      title: "Assistant",
      lede: "Open conversation — the genius is this page.",
      mine: "Conversation history for this workspace (local-first).",
      needs: "Nothing waiting in chat yet.",
      genius: "This page is the genius. Dock is not required here.",
      empty: "No turns yet. AssistantDock wires in a later slice.",
    },
    ja: {
      title: "アシスタント",
      lede: "会話 — このページが天才そのものです。",
      mine: "このワークスペースの会話履歴（ローカルファースト）。",
      needs: "いまチャットで待つものはありません。",
      genius: "このページが天才です。Dock は不要です。",
      empty: "まだターンはありません。AssistantDock は次のスライスです。",
    },
  },
  email: {
    en: {
      title: "Email",
      lede: "Thread list + reader. Writes go through the moat.",
      mine: "Mailbox threads for this Corporate workspace.",
      needs: "No pending email approvals on this page yet.",
      genius: "Summarize, triage, or draft a reply — mint only, never send alone.",
      empty: "No mailbox linked in this desktop shell yet.",
    },
    ja: {
      title: "メール",
      lede: "スレッド一覧とリーダー。送信は必ず moat 経由。",
      mine: "この Corporate ワークスペースのメール。",
      needs: "このページに保留のメール承認はありません。",
      genius: "要約・仕分け・下書き。mint のみ — 単独送信はしません。",
      empty: "このデスクトップシェルではまだメールボックス未接続です。",
    },
  },
  calendar: {
    en: {
      title: "Calendar",
      lede: "Week grid + event drawer.",
      mine: "Events visible in this workspace.",
      needs: "No calendar drafts awaiting seal.",
      genius: "Create or update events — moat-gated writes only.",
      empty: "No calendar connected in this desktop shell yet.",
    },
    ja: {
      title: "カレンダー",
      lede: "週グリッドとイベントドロワー。",
      mine: "このワークスペースの予定。",
      needs: "承認待ちのカレンダー下書きはありません。",
      genius: "予定の作成・更新 — 書き込みは moat のみ。",
      empty: "このデスクトップシェルではまだカレンダー未接続です。",
    },
  },
  meetings: {
    en: {
      title: "Meetings",
      lede: "Today / upcoming / past + meeting workspace.",
      mine: "Recordings and minutes for this workspace.",
      needs: "No minutes waiting for writeback approval.",
      genius: "Generate minutes from a diarized transcript — commit via moat.",
      empty: "No meetings in this workspace yet.",
    },
    ja: {
      title: "会議",
      lede: "今日 / 予定 / 過去 + 会議ワークスペース。",
      mine: "このワークスペースの録音と議事録。",
      needs: "書き戻し承認待ちの議事録はありません。",
      genius: "話者分離済み書き起こしから議事録を生成 — moat で確定。",
      empty: "このワークスペースに会議はまだありません。",
    },
  },
  files: {
    en: {
      title: "Files",
      lede: "Upload → ingest → knowledge table.",
      mine: "Files owned by this workspace.",
      needs: "No failed ingests surfaced here yet.",
      genius: "Ask about a selected file once Brain is indexed.",
      empty: "No files in this workspace yet.",
    },
    ja: {
      title: "ファイル",
      lede: "アップロード → 取り込み → 知識テーブル。",
      mine: "このワークスペースのファイル。",
      needs: "失敗した取り込みはまだありません。",
      genius: "Brain に入ったファイルについて質問できます。",
      empty: "このワークスペースにファイルはまだありません。",
    },
  },
  brain: {
    en: {
      title: "Brain",
      lede: "Knowledge search — read-only by design.",
      mine: "Indexed chunks for this workspace.",
      needs: "Nothing to approve here (read-only).",
      genius: "Search with bbox-anchored citations when sources exist.",
      empty: "No indexed knowledge in this workspace yet.",
    },
    ja: {
      title: "Brain",
      lede: "知識検索 — 設計上読み取り専用。",
      mine: "このワークスペースの索引チャンク。",
      needs: "ここでの承認はありません（読み取り専用）。",
      genius: "ソースがあれば bbox 付き引用で検索します。",
      empty: "このワークスペースに索引知識はまだありません。",
    },
  },
  approvals: {
    en: {
      title: "Approvals",
      lede: "The human seal — all pending drafts.",
      mine: "Pending HMAC approvals for this workspace.",
      needs: "Queue is empty — nothing needs your seal.",
      genius: "No dock on Approvals. This page is human turf only.",
      empty: "No pending approvals.",
    },
    ja: {
      title: "承認",
      lede: "人の印 — 保留ドラフトすべて。",
      mine: "このワークスペースの HMAC 承認待ち。",
      needs: "キューは空です — 印が必要なものはありません。",
      genius: "Approvals に Dock はありません。ここは人の領域です。",
      empty: "保留の承認はありません。",
    },
  },
  grading: {
    en: {
      title: "Grading",
      lede: "Submissions + review cockpit (Education).",
      mine: "Submissions in this Education workspace.",
      needs: "No drafts awaiting grading_commit.",
      genius: "Draft grades — commit only through the moat.",
      empty: "No submissions yet.",
    },
    ja: {
      title: "採点",
      lede: "提出物とレビュー・コックピット（Education）。",
      mine: "この Education ワークスペースの提出物。",
      needs: "grading_commit 待ちの下書きはありません。",
      genius: "採点案を下書き — 確定は moat のみ。",
      empty: "提出物はまだありません。",
    },
  },
  exams: {
    en: {
      title: "Exams",
      lede: "Sources + records cockpit (Education).",
      mine: "Exam sources and published records.",
      needs: "No exam_publish drafts pending.",
      genius: "Author or revise exams — publish via moat.",
      empty: "No exam sources yet.",
    },
    ja: {
      title: "試験",
      lede: "ソースと記録コックピット（Education）。",
      mine: "試験ソースと公開済み記録。",
      needs: "exam_publish 待ちの下書きはありません。",
      genius: "試験の作成・改訂 — 公開は moat 経由。",
      empty: "試験ソースはまだありません。",
    },
  },
});

const I18N = Object.freeze({
  en: {
    eyebrow: "Local workspace",
    picker_lede: "Choose a workspace. Corporate and Education stay separate.",
    empty: "No workspaces yet.",
    switch: "Switch workspace",
    mine_h: "What is mine",
    needs_h: "What needs me",
    genius_h: "What the genius can do",
    status_attached: "Core attached",
    status_selected: "Workspace selected",
    opening: "Opening…",
    open_failed: "Open failed",
    refresh: "Refresh",
    workspaces_n: (n) =>
      n === 0
        ? "Create a workspace to begin."
        : `${n} workspace${n === 1 ? "" : "s"}`,
  },
  ja: {
    eyebrow: "ローカルワークスペース",
    picker_lede: "ワークスペースを選んでください。Corporate と Education は分離されます。",
    empty: "ワークスペースはまだありません。",
    switch: "切り替える",
    mine_h: "ここにあるもの",
    needs_h: "対応が必要なもの",
    genius_h: "天才に頼めること",
    status_attached: "Core 接続済み",
    status_selected: "ワークスペース選択済み",
    opening: "開いています…",
    open_failed: "開けませんでした",
    refresh: "更新",
    workspaces_n: (n) =>
      n === 0 ? "ワークスペースを作成してください。" : `${n} 件のワークスペース`,
  },
});

let locale = "en";
let activePage = "assistant";
let pageRenderGen = 0;
let current = { workspace_name: "", product: "corporate", core_attached: false };

function labelProduct(product) {
  return product === "education" ? "Education" : "Corporate";
}

function t() {
  return I18N[locale] || I18N.en;
}

function pageCopy(pageId) {
  const def = PAGE_DEFS[pageId] || PAGE_DEFS.assistant;
  return def[locale] || def.en;
}

function applyI18n() {
  document.documentElement.lang = locale;
  document.querySelectorAll("[data-i18n]").forEach((el) => {
    const key = el.getAttribute("data-i18n");
    const val = t()[key];
    if (typeof val === "string") el.textContent = val;
  });
  btnLocale.textContent = locale === "en" ? "JA" : "EN";
}

function showPicker() {
  pickerEl.hidden = false;
  openEl.hidden = true;
  openEl.classList.remove("visible");
  document.body.dataset.page = "";
}

function renderPageList(items) {
  const ul = document.createElement("ul");
  ul.className = "page-list";
  ul.setAttribute("role", "list");
  for (const it of items) {
    const li = document.createElement("li");
    li.className = "page-list-item";
    li.dataset.id = it.id;
    const title = document.createElement("div");
    title.className = "page-list-title";
    title.textContent = it.title;
    const meta = document.createElement("div");
    meta.className = "page-list-meta";
    const bits = [];
    if (it.subtitle) bits.push(it.subtitle);
    if (it.at) bits.push(it.at);
    meta.textContent = bits.join(" · ");
    li.appendChild(title);
    if (bits.length) li.appendChild(meta);
    if (it.badge) {
      const badge = document.createElement("span");
      badge.className = "page-list-badge";
      badge.textContent = it.badge;
      li.appendChild(badge);
    }
    ul.appendChild(li);
  }
  return ul;
}

function fillPageBody(items, source) {
  pageBody.innerHTML = "";
  if (Array.isArray(items) && items.length) {
    pageBody.appendChild(renderPageList(items));
    pageBody.dataset.source = source || "";
    return;
  }
  const empty = document.createElement("p");
  empty.className = "page-empty";
  empty.textContent = pageCopy(activePage).empty;
  pageBody.appendChild(empty);
  pageBody.dataset.source = source || "";
}

function loadPageList(pageId, gen) {
  if (!current.core_attached || !api?.pageList || !SYNC_PAGES.has(pageId)) return;
  void api
    .pageList({ page: pageId })
    .then((res) => {
      if (gen !== pageRenderGen || activePage !== pageId) return;
      if (!res?.ok) return;
      fillPageBody(res.items, res.source || "");
    })
    .catch(() => {
      /* keep honest empty */
    });
}

function renderPage(pageId) {
  const rail = RAILS[current.product] || RAILS.corporate;
  const id = rail.includes(pageId) ? pageId : rail[0];
  activePage = id;
  const copy = pageCopy(id);
  const gen = ++pageRenderGen;

  contentEl.dataset.page = id;
  document.body.dataset.page = id;
  pageTitle.textContent = copy.title;
  pageLede.textContent = copy.lede;
  briefMine.textContent = copy.mine;
  briefNeeds.textContent = copy.needs;
  briefGenius.textContent = copy.genius;
  pageBody.innerHTML = "";
  const empty = document.createElement("p");
  empty.className = "page-empty";
  empty.textContent = copy.empty;
  pageBody.appendChild(empty);

  if (btnPageRefresh) {
    btnPageRefresh.hidden = !(current.core_attached && SYNC_PAGES.has(id) && api?.pageSync);
    btnPageRefresh.textContent = t().refresh;
  }

  railEl.querySelectorAll(".rail-item").forEach((btn) => {
    if (btn.dataset.nav === id) btn.setAttribute("aria-current", "page");
    else btn.removeAttribute("aria-current");
  });

  if (window.shinraiDock) {
    window.shinraiDock.setPage(id, locale);
  }

  loadPageList(id, gen);
}

async function refreshActivePage() {
  if (!current.core_attached || !api?.pageSync || !SYNC_PAGES.has(activePage)) {
    return null;
  }
  const page = activePage;
  const gen = pageRenderGen;
  if (btnPageRefresh) btnPageRefresh.disabled = true;
  try {
    const sync = await api.pageSync({ page, mode: "live" });
    if (gen !== pageRenderGen || activePage !== page) return sync;
    await loadPageList(page, gen);
    // loadPageList is fire-and-forget; also pull once for UI prove
    const listed = await api.pageList({ page });
    if (gen === pageRenderGen && activePage === page && listed?.ok) {
      fillPageBody(listed.items, listed.source || "");
    }
    return sync;
  } catch (err) {
    return { ok: false, error: String(err?.message || err) };
  } finally {
    if (btnPageRefresh) btnPageRefresh.disabled = false;
  }
}

function renderRail(product) {
  const items = RAILS[product] || RAILS.corporate;
  const labels = RAIL_LABEL[locale] || RAIL_LABEL.en;
  railEl.innerHTML = "";
  railEl.dataset.product = product;
  for (const id of items) {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "rail-item";
    btn.textContent = labels[id] || id;
    btn.dataset.nav = id;
    btn.addEventListener("click", () => renderPage(id));
    railEl.appendChild(btn);
  }
}

function showOpen(snap) {
  current = {
    workspace_name: snap.workspace_name || "Workspace",
    product: snap.product === "education" ? "education" : "corporate",
    core_attached: Boolean(snap.core_attached),
  };
  pickerEl.hidden = true;
  openEl.hidden = false;
  openEl.classList.add("visible");
  openEl.dataset.product = current.product;

  openProduct.textContent = labelProduct(current.product);
  openWorkspaceEl.textContent = current.workspace_name;
  openStatus.textContent = current.core_attached
    ? t().status_attached
    : t().status_selected;

  applyI18n();
  btnSwitch.textContent = t().switch;
  openProduct.textContent = labelProduct(current.product);
  openWorkspaceEl.textContent = current.workspace_name;

  const rail = RAILS[current.product];
  if (!rail.includes(activePage)) activePage = rail[0];
  renderRail(current.product);
  renderPage(activePage);
  if (window.shinraiDock) {
    window.shinraiDock.wire();
    window.shinraiDock.setNavigateToAssistant(() => renderPage("assistant"));
    window.shinraiDock.setPage(activePage, locale);
  }
}

function renderList(workspaces) {
  listEl.innerHTML = "";
  emptyEl.hidden = workspaces.length > 0;
  for (const ws of workspaces) {
    const li = document.createElement("li");
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "row";
    btn.dataset.workspaceId = ws.id;
    btn.dataset.product = ws.product;
    btn.innerHTML = `<span class="row-name"></span><span class="row-meta"></span>`;
    btn.querySelector(".row-name").textContent = ws.name;
    btn.querySelector(".row-meta").textContent = ws.product;
    btn.addEventListener("click", () => void openWorkspace(ws.id));
    li.appendChild(btn);
    listEl.appendChild(li);
  }
}

async function refresh() {
  const snap = await api.snapshot();
  document.body.dataset.bootAction = snap.action;
  document.body.dataset.workspaceCount = String(snap.workspace_count);
  document.body.dataset.locale = locale;
  if (snap.action === "restore" && snap.workspace_id) {
    showOpen({
      workspace_name: snap.workspace_name,
      product: snap.product,
      core_attached: Boolean(snap.core_attached),
    });
    statusEl.textContent = "";
    return snap;
  }
  showPicker();
  applyI18n();
  renderList(snap.workspaces || []);
  statusEl.textContent = t().workspaces_n(snap.workspace_count || 0);
  return snap;
}

async function openWorkspace(id) {
  statusEl.textContent = t().opening;
  activePage = "assistant";
  const result = await api.openWorkspace(id);
  if (!result || result.ok === false) {
    statusEl.textContent = result?.error || t().open_failed;
    return;
  }
  showOpen({
    workspace_name: result.workspace?.name,
    product: result.workspace?.product,
    core_attached: Boolean(result.core_attached),
  });
}

btnSwitch.addEventListener("click", async () => {
  await api.closeWorkspace();
  await refresh();
});

btnLocale.addEventListener("click", () => {
  locale = locale === "en" ? "ja" : "en";
  document.body.dataset.locale = locale;
  if (!openEl.hidden) showOpen(current);
  else {
    applyI18n();
    statusEl.textContent = t().workspaces_n(
      Number(document.body.dataset.workspaceCount || 0)
    );
  }
});

btnPageRefresh?.addEventListener("click", () => {
  void refreshActivePage();
});

applyI18n();
refresh().catch((err) => {
  statusEl.textContent = String(err?.message || err);
});

window.__shinraiPicker = {
  refresh,
  openWorkspace,
  showPicker,
  showOpen,
  renderPage,
  refreshActivePage,
  getPage: () => activePage,
  getLocale: () => locale,
  setLocale: (loc) => {
    locale = loc === "ja" ? "ja" : "en";
    document.body.dataset.locale = locale;
    if (!openEl.hidden) showOpen(current);
    else applyI18n();
  },
  dock: () => window.shinraiDock,
};
