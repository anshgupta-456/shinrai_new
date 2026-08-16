/**
 * AssistantDock — DESIGN-LANGUAGE §3/§5/§6.
 * Page-scoped dock; no dock on Approvals or Assistant (Assistant IS the genius).
 * Core-attached turns stream Hermes message.delta into the assistant bubble.
 */
(function initShinraiDock(global) {
  const NO_DOCK_PAGES = new Set(["assistant", "approvals"]);

  const CHIPS = Object.freeze({
    email: {
      en: [
        { label: "Triage inbox", prompt: "Triage my unread threads." },
        { label: "Draft reply", prompt: "Draft a polite reply to the selected thread." },
      ],
      ja: [
        { label: "仕分け", prompt: "未読メールを仕分けしてください。" },
        { label: "返信下書き", prompt: "選択スレッドへの丁寧な返信案を下書きしてください。" },
      ],
    },
    calendar: {
      en: [
        { label: "Summarize week", prompt: "Summarize this week’s events." },
        { label: "Draft event", prompt: "Draft a new calendar event." },
      ],
      ja: [
        { label: "週の要約", prompt: "今週の予定を要約してください。" },
        { label: "予定案", prompt: "新しい予定の下書きを作ってください。" },
      ],
    },
    meetings: {
      en: [
        { label: "Draft minutes", prompt: "Draft minutes from the selected meeting." },
        { label: "Action items", prompt: "List action items from the transcript." },
      ],
      ja: [
        { label: "議事録案", prompt: "選択した会議の議事録案を作ってください。" },
        { label: "アクション", prompt: "書き起こしからアクション項目を挙げてください。" },
      ],
    },
    files: {
      en: [
        { label: "Summarize file", prompt: "Summarize the selected file." },
        { label: "Find in files", prompt: "What files mention this topic?" },
      ],
      ja: [
        { label: "ファイル要約", prompt: "選択ファイルを要約してください。" },
        { label: "ファイル検索", prompt: "この話題に触れるファイルはどれですか？" },
      ],
    },
    brain: {
      en: [
        { label: "Search knowledge", prompt: "Search the knowledge base for this question." },
        { label: "Cite sources", prompt: "Answer with bbox citations only." },
      ],
      ja: [
        { label: "知識検索", prompt: "この質問で知識ベースを検索してください。" },
        { label: "出典付き", prompt: "bbox 引用だけで答えてください。" },
      ],
    },
    grading: {
      en: [
        { label: "Draft grade", prompt: "Draft a grade for the selected submission." },
        { label: "Rubric check", prompt: "Check the draft against the rubric." },
      ],
      ja: [
        { label: "採点案", prompt: "選択提出の採点案を下書きしてください。" },
        { label: "ルーブリック", prompt: "下書きをルーブリックに照らしてください。" },
      ],
    },
    exams: {
      en: [
        { label: "Draft exam", prompt: "Draft exam questions from the source." },
        { label: "Difficulty mix", prompt: "Balance easy / standard / hard items." },
      ],
      ja: [
        { label: "試験案", prompt: "ソースから試験問題案を作ってください。" },
        { label: "難易度", prompt: "易・標準・難のバランスを整えてください。" },
      ],
    },
  });

  const COPY = Object.freeze({
    en: {
      open: "Open assistant dock",
      close: "Close dock",
      placeholder: "Ask about this page…",
      wide: "Wide",
      side: "Side",
      deferred:
        "Recorded for this page dock. Core agent turns wire when the genius runtime is attached — nothing was sent.",
      history_empty: "No prior dock chats for this page.",
      title: (page) => `Dock · ${page}`,
    },
    ja: {
      open: "アシスタント Dock を開く",
      close: "閉じる",
      placeholder: "このページについて聞く…",
      wide: "広げる",
      side: "横",
      deferred:
        "このページの Dock に記録しました。天才ランタイム接続後に agent ターンが動きます — まだ送信していません。",
      history_empty: "このページの過去 Dock 会話はありません。",
      title: (page) => `Dock · ${page}`,
    },
  });

  /** @type {Map<string, { id: string, turns: {role:string,content:string}[] }>} */
  const sessions = new Map();

  let open = false;
  let wide = false;
  let menuOpen = false;
  let page = "email";
  let locale = "en";
  let navigateToAssistant = () => {};

  function t() {
    return COPY[locale] || COPY.en;
  }

  function isDockPage(id) {
    return Boolean(id) && !NO_DOCK_PAGES.has(id);
  }

  function sessionFor(pageId) {
    if (!sessions.has(pageId)) {
      sessions.set(pageId, {
        id: `dock-${pageId}`,
        turns: [],
      });
    }
    return sessions.get(pageId);
  }

  function els() {
    return {
      launcher: document.getElementById("btn-dock"),
      dock: document.getElementById("dock"),
      title: document.getElementById("dock-title"),
      chips: document.getElementById("dock-chips"),
      turns: document.getElementById("dock-turns"),
      form: document.getElementById("dock-composer"),
      input: document.getElementById("dock-input"),
      wideBtn: document.getElementById("dock-wide"),
      menuBtn: document.getElementById("dock-menu"),
      history: document.getElementById("dock-history"),
      continueBtn: document.getElementById("dock-continue"),
      closeBtn: document.getElementById("dock-close"),
    };
  }

  function renderTurns() {
    const { turns: turnsEl } = els();
    if (!turnsEl) return;
    const sess = sessionFor(page);
    turnsEl.innerHTML = "";
    for (const turn of sess.turns) {
      const div = document.createElement("div");
      div.className = `dock-turn dock-turn-${turn.role}`;
      div.textContent = turn.content;
      turnsEl.appendChild(div);
    }
    turnsEl.scrollTop = turnsEl.scrollHeight;
  }

  function renderChips() {
    const { chips } = els();
    if (!chips) return;
    chips.innerHTML = "";
    const set = (CHIPS[page] && (CHIPS[page][locale] || CHIPS[page].en)) || [];
    for (const chip of set.slice(0, 2)) {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "dock-chip";
      btn.textContent = chip.label;
      btn.addEventListener("click", () => {
        const { input } = els();
        if (input) {
          input.value = chip.prompt;
          input.focus();
        }
      });
      chips.appendChild(btn);
    }
  }

  function syncChrome() {
    const e = els();
    if (!e.launcher || !e.dock) return;
    const allow = isDockPage(page);
    e.launcher.hidden = !allow;
    e.launcher.setAttribute("aria-label", t().open);
    e.launcher.setAttribute("aria-pressed", open && allow ? "true" : "false");
    if (!allow && open) setOpen(false);
    e.dock.hidden = !(open && allow);
    e.dock.classList.toggle("dock-wide", wide);
    e.dock.dataset.page = page;
    document.body.dataset.dockOpen = open && allow ? "1" : "0";
    document.body.dataset.dockPage = allow ? page : "";
    if (e.title) e.title.textContent = t().title(page);
    if (e.input) e.input.placeholder = t().placeholder;
    if (e.wideBtn) {
      e.wideBtn.textContent = wide ? t().side : t().wide;
      e.wideBtn.setAttribute("aria-pressed", wide ? "true" : "false");
    }
    if (e.closeBtn) e.closeBtn.setAttribute("aria-label", t().close);
    if (e.history) {
      e.history.hidden = !menuOpen;
      if (menuOpen) {
        const sess = sessionFor(page);
        e.history.textContent =
          sess.turns.length === 0
            ? t().history_empty
            : `${sess.id} · ${sess.turns.length} turns`;
      }
    }
    if (e.menuBtn) e.menuBtn.setAttribute("aria-expanded", menuOpen ? "true" : "false");
    renderChips();
    renderTurns();
  }

  function setOpen(next) {
    open = Boolean(next);
    if (!open) menuOpen = false;
    syncChrome();
  }

  function setPage(nextPage, nextLocale) {
    if (nextLocale) locale = nextLocale === "ja" ? "ja" : "en";
    page = String(nextPage || "assistant");
    if (!isDockPage(page) && open) open = false;
    syncChrome();
  }

  function submitAsk(text) {
    const ask = String(text || "").trim();
    if (!ask || !isDockPage(page)) return Promise.resolve(null);
    const sess = sessionFor(page);
    sess.turns.push({ role: "user", content: ask });
    const { input } = els();
    if (input) input.value = "";
    renderTurns();

    const api = global.shinraiShell;
    const finishLocal = () => {
      sess.turns.push({ role: "assistant", content: t().deferred });
      renderTurns();
      return { ok: true, core: false };
    };

    if (!api?.dockTurn || !api?.snapshot) {
      return Promise.resolve(finishLocal());
    }

    return api
      .snapshot()
      .then((snap) => {
        if (!snap?.core_attached) return finishLocal();

        let unsub = null;
        let streamTurn = null;
        let uiDeltas = 0;
        if (typeof api.onDockDelta === "function") {
          streamTurn = { role: "assistant", content: "", streaming: true };
          sess.turns.push(streamTurn);
          renderTurns();
          unsub = api.onDockDelta((ev) => {
            if (ev?.chat_id && ev.chat_id !== sess.id) return;
            const piece = String(ev?.delta || "");
            if (!piece) return;
            uiDeltas += 1;
            streamTurn.content += piece;
            renderTurns();
          });
        }

        return api
          .dockTurn({
            page,
            prompt: ask,
            chat_id: sess.id,
            product: snap.product || undefined,
          })
          .then((res) => {
            if (typeof unsub === "function") {
              try {
                unsub();
              } catch {
                /* ignore */
              }
            }
            if (!res || res.ok === false || !res.reply) {
              const errText = res?.error
                ? `Core dock turn failed: ${res.error}`
                : t().deferred;
              if (streamTurn) {
                streamTurn.content = errText;
                delete streamTurn.streaming;
              } else {
                sess.turns.push({ role: "assistant", content: errText });
              }
              renderTurns();
              return { ok: false, core: true, error: res?.error, ui_deltas: uiDeltas };
            }
            if (streamTurn) {
              streamTurn.content = res.reply;
              delete streamTurn.streaming;
            } else {
              sess.turns.push({ role: "assistant", content: res.reply });
            }
            renderTurns();
            return { ...res, ui_deltas: uiDeltas };
          })
          .catch((err) => {
            if (typeof unsub === "function") {
              try {
                unsub();
              } catch {
                /* ignore */
              }
            }
            if (streamTurn) {
              sess.turns.pop();
            }
            throw err;
          });
      })
      .catch(() => finishLocal());
  }

  function wire() {
    const e = els();
    if (!e.launcher || e.launcher.dataset.wired === "1") return;
    e.launcher.dataset.wired = "1";

    e.launcher.addEventListener("click", () => {
      if (!isDockPage(page)) return;
      setOpen(!open);
    });
    e.closeBtn?.addEventListener("click", () => setOpen(false));
    e.wideBtn?.addEventListener("click", () => {
      wide = !wide;
      syncChrome();
    });
    e.menuBtn?.addEventListener("click", () => {
      menuOpen = !menuOpen;
      syncChrome();
    });
    e.continueBtn?.addEventListener("click", () => {
      setOpen(false);
      navigateToAssistant();
    });
    e.form?.addEventListener("submit", (ev) => {
      ev.preventDefault();
      void submitAsk(e.input?.value);
    });
    e.input?.addEventListener("keydown", (ev) => {
      if (ev.key === "Enter" && !ev.shiftKey) {
        ev.preventDefault();
        void submitAsk(e.input.value);
      }
    });
  }

  global.shinraiDock = {
    wire,
    setPage,
    setOpen,
    isOpen: () => open,
    isDockPage,
    submitAsk,
    setNavigateToAssistant(fn) {
      navigateToAssistant = typeof fn === "function" ? fn : () => {};
    },
  };
})(window);
