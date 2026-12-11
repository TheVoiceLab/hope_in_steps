/* Skills dashboard: skill list on the left, details on the right.
   Settings and progress are kept in this browser's localStorage until there is a backend. */
(() => {
  "use strict";

  const STORE_KEY = "his.dashboard.v2";
  const GRADES = ["Pre-K", "K", "1", "2", "3", "4", "5", "6"];
  const SUPPORT_LEVELS = [
    ["light", "Light support"],
    ["moderate", "Moderate support"],
    ["substantial", "Substantial support"],
  ];

  // Skills and their course targets come from /data/skills.json:
  // skills[] -> targets[] (a book or a plan) -> skills[] the target covers.
  const DATA_URL = "/data/skills.json";
  const ICONS = {
    math: '<path d="M5 12h14M12 5v14"/><rect x="3" y="3" width="18" height="18" rx="4"/>',
    reading: '<path d="M4 5a2 2 0 0 1 2-2h5v18H6a2 2 0 0 1-2-2z"/><path d="M20 5a2 2 0 0 0-2-2h-5v18h5a2 2 0 0 0 2-2z"/>',
    language: '<path d="M4 7V5h16v2M9 19h6M12 5v14"/>',
    writing: '<path d="M4 20h4L19 9a2.8 2.8 0 0 0-4-4L4 16z"/><path d="M13.5 6.5l4 4"/>',
    science: '<path d="M9 3h6M10 3v6L4.5 18.5A1.7 1.7 0 0 0 6 21h12a1.7 1.7 0 0 0 1.5-2.5L14 9V3"/><path d="M7 15h10"/>',
    drawing: '<path d="M12 3a9 9 0 1 0 0 18c1.1 0 1.6-.8 1.6-1.6 0-.5-.2-.9-.5-1.2-.3-.3-.5-.7-.5-1.2 0-.9.7-1.6 1.6-1.6H16a5 5 0 0 0 5-5c0-4.1-4-7.4-9-7.4z"/><circle cx="7.5" cy="11" r="1"/><circle cx="10.5" cy="7.5" r="1"/><circle cx="15" cy="7.5" r="1"/>',
    default: '<circle cx="12" cy="12" r="8"/>',
  };
  const BOOKS = {};   // target id -> target, shaped the way the renderers below use it
  const SKILLS = [];  // top-level skills, each with the ids of its targets
  let MASTERY_RULE = "";

  function toTarget(t) {
    return {
      title: t.title,
      sub: t.subtitle || "",
      publisher: t.publisher || "",
      cover: t.cover || null,
      total: (t.units && t.units.count) || 0,
      unit: (t.units && t.units.label) || "pages",
      planned: t.status === "planned",
      grade: t.grade ?? null,
      kind: t.kind || (t.type === "plan" ? "Plan" : "Workbook"),
      type: t.type || "book",
      description: t.description || "",
      source: t.source || "",
      skills: Array.isArray(t.skills) && t.skills.length ? t.skills : null,
      hasPages: Boolean(t.file),
      intro: t.intro || null,
    };
  }

  function loadData(json) {
    MASTERY_RULE = (json.masteryRule && json.masteryRule.text) || "";
    for (const sk of json.skills || []) {
      const ids = [];
      for (const t of sk.targets || []) {
        BOOKS[t.id] = toTarget(t);
        ids.push(t.id);
      }
      SKILLS.push({
        id: sk.id, name: sk.name, summary: sk.summary || "", about: sk.about || "",
        icon: ICONS[sk.icon] || ICONS.default, books: ids, library: [],
      });
    }
    // Library: more books and plans a parent can pick with the search box. Each names the skill it belongs to.
    for (const t of json.library || []) {
      const sk = SKILLS.find((s) => s.id === t.skill);
      if (!sk || BOOKS[t.id]) continue;
      BOOKS[t.id] = toTarget(t);
      sk.library.push(t.id);
    }
  }
  // Every book or plan a parent can choose for a skill.
  const options = (skill) => [...skill.books, ...skill.library].filter((id) => !BOOKS[id].planned);

  const SUPPORTS = [
    ["readAloud", "Read aloud"],
    ["visuals", "Picture supports"],
    ["steps", "One step at a time"],
    ["noTimer", "No timer"],
    ["breaks", "Movement breaks"],
  ];

  const DEFAULT_SETTINGS = { startAt: 1, perSession: 5, minutes: 15, difficulty: "adaptive",
    supports: { readAloud: true, visuals: true, steps: true, noTimer: true, breaks: false } };

  // ---------- storage ----------
  function load() {
    try { return JSON.parse(localStorage.getItem(STORE_KEY)) || {}; } catch { return {}; }
  }
  function save(state) {
    try { localStorage.setItem(STORE_KEY, JSON.stringify(state)); } catch { /* storage full or blocked */ }
  }
  // state = { children: [{ id, name, grade, support }], active: childId, data: { [childId]: { settings, progress } } }
  const state = load();
  state.children = Array.isArray(state.children) ? state.children : [];
  state.data = state.data || {};
  if (!state.children.some((c) => c.id === state.active)) state.active = state.children[0]?.id || null;

  function child() { return state.children.find((c) => c.id === state.active) || null; }
  function childData() {
    const d = (state.data[state.active] = state.data[state.active] || {});
    d.settings = d.settings || {};
    d.progress = d.progress || {};
    return d;
  }

  function settingsFor(skill) {
    const saved = childData().settings[skill.id] || {};
    const allowed = options(skill);
    const book = allowed.includes(saved.book) ? saved.book : allowed[0];
    return { ...DEFAULT_SETTINGS, ...saved, book, supports: { ...DEFAULT_SETTINGS.supports, ...(saved.supports || {}) } };
  }
  function progressFor(bookId) {
    return { done: 0, correct: 0, attempted: 0, sessions: 0, last: null, ...(childData().progress[bookId] || {}) };
  }
  const pct = (done, total) => (total ? Math.round((done / total) * 100) : 0);

  // ---------- tiny DOM helper ----------
  function el(tag, attrs = {}, ...children) {
    const node = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs)) {
      if (v === false || v == null) continue;
      if (k === "class") node.className = v;
      else if (k === "html") node.innerHTML = v; // only used for the fixed icon SVG markup above
      else if (k.startsWith("on")) node.addEventListener(k.slice(2), v);
      else node.setAttribute(k, v === true ? "" : v);
    }
    for (const c of children.flat(Infinity)) if (c != null && c !== false) node.append(c);
    return node;
  }
  const icon = (paths) => el("span", { class: "skill-icon", "aria-hidden": "true", html: `<svg viewBox="0 0 24 24">${paths}</svg>` });
  const bar = (value, cls = "bar") => el("span", { class: cls, role: "img", "aria-label": `${value}% complete` }, el("span", { style: `width:${value}%` }));

  // ---------- skill list ----------
  const listEl = document.getElementById("skill-list");
  const detailEl = document.getElementById("detail");
  let current = null;

  // Mastery state of each skill in a target: "mastered", "practicing" or "new".
  function skillStates(id) {
    const b = BOOKS[id];
    const saved = progressFor(id).skills || {};
    return (b.skills || []).map((_, i) => (saved[i] === "mastered" || saved[i] === "practicing" ? saved[i] : "new"));
  }
  // The goal of a target is mastering its skills, so progress = skills mastered / skills in the map.
  // Targets without a skill map fall back to units done. A target is completed when every skill is mastered.
  function targetStatus(id) {
    const b = BOOKS[id];
    const p = progressFor(id);
    let mastered = 0, practicing = 0, totalSkills = 0, value;
    if (b.skills) {
      const states = skillStates(id);
      totalSkills = states.length;
      mastered = states.filter((s) => s === "mastered").length;
      practicing = states.filter((s) => s === "practicing").length;
      value = pct(mastered, totalSkills);
    } else {
      value = pct(p.done, b.total);
    }
    const started = mastered + practicing > 0 || p.done > 0 || p.sessions > 0;
    const done = b.skills ? mastered === totalSkills : b.total && p.done >= b.total;
    const base = { value, mastered, practicing, totalSkills };
    if (done) return { ...base, key: "done", value: 100, label: "Mastered" };
    if (started) return { ...base, key: "active", label: `In progress · ${value}%` };
    return { ...base, key: "new", value: 0, label: "Not started" };
  }

  function summarize(ids) {
    const statuses = ids.map(targetStatus);
    const started = statuses.filter((t) => t.key !== "new").length;
    const completed = statuses.filter((t) => t.key === "done").length;
    const mastered = statuses.reduce((n, t) => n + t.mastered, 0);
    const totalSkills = statuses.reduce((n, t) => n + t.totalSkills, 0);
    // Average of target percentages, so a long book doesn't outweigh a short one.
    const value = ids.length ? Math.round(statuses.reduce((n, t) => n + t.value, 0) / ids.length) : 0;
    return { total: ids.length, started, completed, inProgress: started - completed, mastered, totalSkills, value };
  }
  function skillSummary(skill) { return summarize(options(skill)); }



  function renderList() {
    listEl.replaceChildren(...SKILLS.map((skill) => {
      const sum = skillSummary(skill);
      const value = sum.value;
      return el("li", {},
        el("button", {
          class: "skill-btn", type: "button", "aria-current": String(skill.id === current),
          onclick: () => showSkill(skill.id),
        },
          icon(skill.icon),
          el("span", {},
            el("span", { class: "skill-name" }, skill.name),
            el("span", { class: "skill-summary" }, skill.summary),
            el("span", { class: "skill-counts" },
              el("span", {}, el("b", {}, `${sum.started}/${sum.total}`), " started"),
              el("span", {}, el("b", {}, String(sum.completed)), " mastered"),
              sum.totalSkills ? el("span", {}, el("b", {}, `${sum.mastered}/${sum.totalSkills}`), " skills") : null),
            el("span", { class: "skill-meta" }, bar(value), `${value}%`),
          ),
        ));
    }));
  }

  // ---------- detail panel ----------
  function renderDetail(skill) {
    const s = settingsFor(skill);
    const book = BOOKS[s.book];
    const p = progressFor(s.book);
    const value = pct(p.done, book.total);
    const accuracy = p.attempted ? `${Math.round((p.correct / p.attempted) * 100)}%` : "–";
    const last = p.last ? new Date(p.last).toLocaleDateString() : "Not started";
    const notice = el("div", { class: "notice", hidden: true });
    const summary = skillSummary(skill);

    const picker = targetPicker(skill, s.book);

    const kid = child();

    // Top 3 books for this skill, shown as wide cards across the full width.
    const topCards = el("div", { class: "top-books" }, topBooks(skill, s.book, kid).map((id) => wideCard(skill, id, id === s.book)));

    // Selected target: every skill the book needs, with its mastery state.
    const sel = targetStatus(s.book);
    const states = skillStates(s.book);
    const STATE_LABEL = { mastered: "Mastered", practicing: "Practicing", new: "Not started" };
    let lastGroup = null;
    const skillTrack = book.skills
      ? el("ol", { class: "skill-track" }, book.skills.map((sk, i) => {
          const header = sk.group !== lastGroup ? el("li", { class: "track-group", "aria-hidden": "true" }, sk.group) : null;
          lastGroup = sk.group;
          // sk.pages is one range {start,end} or a list of ranges, e.g. the weeks that practise a skill.
          const pages = book.hasPages && sk.pages ? [].concat(sk.pages).filter((r) => r && r.start) : [];
          const where = pages.length ? pageLabel(pages) : "";
          const log = chapterLog(s.book, i);
          const meta = [
            log.start ? `Started ${shortDate(log.start)}` : "",
            states[i] === "practicing" && log.progress ? `${log.progress}%` : "",
            log.completed ? `Completed ${shortDate(log.completed)}` : "",
          ].filter(Boolean).join(" · ");
          const body = [
            el("span", { class: "dot", "aria-hidden": "true" }),
            el("span", { class: "track-name" }, sk.name,
              sk.description ? el("span", { class: "track-desc" }, sk.description) : null,
              meta ? el("span", { class: "track-meta" }, meta) : null,
              el("span", { class: "track-pages" }, where ? `${where} · Open` : "Open to record progress")),
            el("span", { class: "track-state" }, STATE_LABEL[states[i]])];
          // Every chapter opens its panel: progress form at the top, its PDF pages (if linked) below.
          const item = el("button", { type: "button", class: "track-open",
            "aria-label": `${sk.name}: ${STATE_LABEL[states[i]]}. Open to record progress${where ? ` and view ${where}` : ""}`,
            onclick: () => openPages(s.book, book, sk.name, pages, i) }, body);
          return [header, el("li", { class: `track-item is-${states[i]} has-btn` }, item)];
        }))
      : el("p", { class: "notice" }, "We haven't mapped the skills in this target yet. Until we do, progress is measured by " +
          `${book.unit} practiced (${p.done} of ${book.total}).`);

    // "Download introduction" saves the book's front pages, up to the first chapter, as a PDF.
    const startBtn = book.hasPages && book.intro
      ? downloadLink(s.book, book, "Introduction", book.intro, "start-btn")
      : el("p", { class: "section-note" }, "The pages of this book aren't linked yet.");

    detailEl.replaceChildren(
      el("div", { class: "detail-head" },
        el("div", {},
          el("h2", {}, skill.name),
          el("p", {}, skill.about),
          el("p", { class: "section-note" },
            `${summary.total} ${summary.total === 1 ? "course target" : "course targets"} · ${summary.started} started · ${summary.completed} mastered. ` +
            "A course target is a mainstream workbook, benchmark exam or everyday task the child learns to complete " +
            "independently, without prompts from an adult."))),

      // Full width: the top 3 books, with a search box for any other book or plan.
      el("section", { class: "section" },
        el("div", { class: "top-head" },
          el("div", {},
            el("h3", {}, "Top books"),
            el("p", { class: "section-note" }, `Pick one as ${kid.name}'s course target, or search all ${summary.total}.`)),
          picker),
        topCards),

      // Selected book or plan. Left: about it, start it and customize it. Right: its progress.
      el("div", { class: "targets-layout section" },
        el("div", { class: "targets-pane" },
          el("article", { class: "target-info" },
            el("span", { class: "book-kind" }, `Course target · ${book.kind}`),
            el("h4", {}, `${book.title}, ${book.sub}`),
            book.description ? el("p", { class: "target-desc" }, book.description) : null,
            startBtn,
            notice)),
        el("section", { class: "target-skills", "aria-labelledby": "target-skills-title" },
            el("h3", { id: "target-skills-title" }, "Progress"),
            el("p", { class: "goal" },
              el("b", {}, "Goal: "),
              book.skills
                ? `master the ${book.skills.length} skills this ${book.type === "plan" ? "plan" : "book"} covers, not finish every page. ` +
                  `${kid.name} can skip what they already know and spend more time where they need it.`
                : `work toward completing this ${book.type === "plan" ? "plan" : "book"} independently.`),
            el("div", { class: "mini-stats" },
              book.skills
                ? [mini(`${sel.mastered} / ${sel.totalSkills}`, "mastered"), mini(String(sel.practicing), "practicing")]
                : mini(`${p.done} / ${book.total}`, `${book.unit} practiced`),
              mini(accuracy, "accuracy"),
              mini(String(p.sessions), "sessions"),
              mini(last, "last session")),
            book.skills ? track(states, "lg") : el("div", { class: "progress-line" }, bar(value, "bar lg"), `${value}%`),
            skillTrack,
            book.skills ? el("p", { class: "section-note rule" }, MASTERY_RULE) : null,
            book.source ? el("p", { class: "source" }, `Skill list from: ${book.source}.`) : null)),
    );
  }

  // Pick the three books to feature for a skill: the one in use first, then the skill's main targets,
  // then books the child has started, then books at the child's grade, then the rest.
  function topBooks(skill, selectedId, kid) {
    const all = options(skill);
    const rank = (id) => {
      const b = BOOKS[id];
      return (id === selectedId ? 0 : 10)
        + (skill.books.includes(id) ? 0 : 4)
        + (targetStatus(id).key !== "new" ? 0 : 2)
        + (kid && b.grade === kid.grade ? 0 : 1)
        + (b.skills ? 0 : 0.5);
    };
    return [...all].sort((a, b) => rank(a) - rank(b) || all.indexOf(a) - all.indexOf(b)).slice(0, 3);
  }

  // Wide book card: cover on the left, details on the right. Clicking it makes it the course target.
  function wideCard(skill, id, selected) {
    const b = BOOKS[id];
    const st = targetStatus(id);
    const coverEl = b.cover
      ? el("img", { src: b.cover, alt: "", width: "320", height: "416", loading: "lazy",
          // If the image file is missing, swap in the Hope In Steps default cover.
          onerror: (e) => e.currentTarget.replaceWith(defaultCover(b)) })
      : defaultCover(b);
    return el("button", {
      class: "wide-card", type: "button", "aria-pressed": String(selected),
      "aria-label": `${b.title}, ${b.sub}${selected ? " (selected)" : ""}`,
      onclick: () => { if (!selected) updateSettings(skill, { book: id, startAt: 1 }); },
    },
      el("span", { class: "cover-wrap wc-cover" }, coverEl, el("span", { class: `status status-${st.key}` }, st.label)),
      el("span", { class: "wc-meta" },
        el("span", { class: "book-kind" }, b.kind),
        el("span", { class: "wc-title" }, b.title),
        el("span", { class: "book-sub" }, [b.sub, b.publisher].filter(Boolean).join(" · ")),
        b.description ? el("span", { class: "wc-desc" }, b.description) : null,
        b.skills
          ? [el("span", { class: "mastery-count" }, el("b", {}, `${st.mastered} / ${st.totalSkills}`), " skills mastered"),
             track(skillStates(id))]
          : el("span", { class: "mastery-count muted" }, "Skill map not built yet"),
        selected ? el("span", { class: "wc-selected" }, "Current course target") : null));
  }

  // Type-to-search picker (ARIA combobox) over every book and plan available for a skill.
  function targetPicker(skill, selectedId) {
    const ids = options(skill);
    const listId = `tp-list-${skill.id}`;
    const searchText = (b) => [b.title, b.sub, b.kind, b.publisher, b.grade ? `grade ${b.grade}` : ""].join(" ").toLowerCase();
    const input = el("input", {
      type: "text", id: "tp-input", class: "tp-input", role: "combobox", autocomplete: "off",
      "aria-autocomplete": "list", "aria-expanded": "false", "aria-controls": listId,
      placeholder: `Search ${ids.length} books and plans`,
    });
    const list = el("ul", { id: listId, class: "tp-list", role: "listbox", "aria-label": "Books and plans", hidden: true });
    let matches = [];
    let active = -1;

    function optionEl(id, i) {
      const b = BOOKS[id];
      const st = targetStatus(id);
      return el("li", {
        id: `${listId}-${i}`, role: "option", class: "tp-option", "aria-selected": "false",
        // mousedown (not click) so the input doesn't lose focus and close the list first.
        onmousedown: (e) => { e.preventDefault(); pick(id); },
      },
        b.cover
          ? el("img", { src: b.cover, alt: "", width: "30", height: "39", loading: "lazy" })
          : el("span", { class: "tp-thumb", "aria-hidden": "true" }, el("img", { src: "/images/logo-footprint.svg", alt: "" })),
        el("span", { class: "tp-text" },
          el("b", {}, b.title),
          el("span", {}, [b.sub, b.kind, b.skills ? `${b.skills.length} skills` : "skill map coming"].filter(Boolean).join(" · "))),
        id === selectedId ? el("span", { class: "tp-tag is-current" }, "Selected")
          : st.key !== "new" ? el("span", { class: `tp-tag is-${st.key}` }, st.label) : null);
    }
    function setActive(i) {
      active = i;
      list.querySelectorAll('[role="option"]').forEach((o, j) => o.setAttribute("aria-selected", String(j === i)));
      if (i >= 0) {
        input.setAttribute("aria-activedescendant", `${listId}-${i}`);
        list.querySelector(`#${CSS.escape(`${listId}-${i}`)}`)?.scrollIntoView({ block: "nearest" });
      } else {
        input.removeAttribute("aria-activedescendant");
      }
    }
    function open(show) {
      list.hidden = !show;
      input.setAttribute("aria-expanded", String(show));
      if (!show) input.removeAttribute("aria-activedescendant");
    }
    function update() {
      const terms = input.value.trim().toLowerCase().split(/\s+/).filter(Boolean);
      matches = ids.filter((id) => terms.every((term) => searchText(BOOKS[id]).includes(term)));
      list.replaceChildren(...(matches.length
        ? matches.map(optionEl)
        : [el("li", { class: "tp-empty", role: "presentation" }, "No book or plan matches that.")]));
      open(true);
      setActive(matches.length ? 0 : -1);
    }
    function pick(id) {
      open(false);
      if (id !== selectedId) updateSettings(skill, { book: id, startAt: 1 });
    }
    input.addEventListener("focus", update);
    input.addEventListener("input", update);
    input.addEventListener("blur", () => open(false));
    input.addEventListener("keydown", (e) => {
      if (e.key === "ArrowDown") { e.preventDefault(); if (list.hidden) update(); else if (matches.length) setActive((active + 1) % matches.length); }
      else if (e.key === "ArrowUp") { e.preventDefault(); if (matches.length) setActive((active - 1 + matches.length) % matches.length); }
      else if (e.key === "Enter") { if (!list.hidden && active >= 0) { e.preventDefault(); pick(matches[active]); } }
      else if (e.key === "Escape") { open(false); }
    });

    return el("div", { class: "tp" },
      el("label", { for: "tp-input", class: "tp-label" }, "Choose a book or plan"),
      el("div", { class: "tp-box" },
        el("span", { class: "tp-icon", "aria-hidden": "true", html: '<svg viewBox="0 0 24 24"><circle cx="11" cy="11" r="7"/><path d="M20 20l-3.5-3.5"/></svg>' }),
        input, list),
      el("span", { class: "hint" }, `Type a title, grade or publisher. ${ids.length} available for ${skill.name.toLowerCase()}.`));
  }

  // "Pages 7–45", "Week 1" or "Weeks 7, 13, 19, 25".
  const partName = (r) => (r.week ? `Week ${r.week}` : `Pages ${r.start}–${r.end}`);
  function pageLabel(ranges) {
    if (ranges.length === 1) return partName(ranges[0]);
    return ranges.every((r) => r.week)
      ? `Weeks ${ranges.map((r) => r.week).join(", ")}`
      : `${ranges.length} sections`;
  }

  // ---------- chapter records ----------
  // progress[bookId].skills[i] = "new" | "practicing" | "mastered" (drives the mastery counts);
  // progress[bookId].log[i] = { start, progress, completed, notes } (the details a parent enters).
  const ISO_DATE = /^\d{4}-\d{2}-\d{2}$/;
  function chapterLog(bookId, i) {
    const log = (progressFor(bookId).log || {})[i] || {};
    return {
      start: ISO_DATE.test(log.start || "") ? log.start : "",
      completed: ISO_DATE.test(log.completed || "") ? log.completed : "",
      progress: Math.min(100, Math.max(0, Number(log.progress) || 0)),
      notes: typeof log.notes === "string" ? log.notes : "",
    };
  }
  // "2025-05-03" -> "3 May 2025" in the parent's locale, without time zone shifts.
  function shortDate(iso) {
    const [y, m, d] = iso.split("-").map(Number);
    return new Date(y, m - 1, d).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" });
  }
  function todayIso() {
    const t = new Date();
    return `${t.getFullYear()}-${String(t.getMonth() + 1).padStart(2, "0")}-${String(t.getDate()).padStart(2, "0")}`;
  }

  const chapterForm = document.getElementById("chapter-form");
  const cf = chapterForm.elements;
  const progressOut = document.getElementById("cf-progress-out");
  let editing = null; // { bookId, index } of the chapter open in the panel
  let unlockPdf = null; // shows the chapter's pages once progress is saved

  function fillChapterForm(bookId, i) {
    const log = chapterLog(bookId, i);
    cf.status.value = skillStates(bookId)[i];
    cf.start.value = log.start;
    cf.progress.value = cf.status.value === "mastered" ? 100 : log.progress;
    cf.completed.value = log.completed;
    cf.notes.value = log.notes;
    progressOut.value = `${cf.progress.value}%`;
    document.getElementById("cf-error").textContent = "";
    document.getElementById("cf-saved").textContent = "";
  }

  // Keep the fields consistent with each other as the parent edits them.
  cf.progress.addEventListener("input", () => {
    progressOut.value = `${cf.progress.value}%`;
    if (cf.status.value === "new" && Number(cf.progress.value) > 0) cf.status.value = "practicing";
  });
  cf.start.addEventListener("change", () => {
    if (cf.start.value && cf.status.value === "new") cf.status.value = "practicing";
  });
  cf.completed.addEventListener("change", () => {
    if (cf.completed.value) { cf.status.value = "mastered"; cf.progress.value = 100; progressOut.value = "100%"; }
  });
  cf.status.addEventListener("change", () => {
    if (cf.status.value === "mastered") {
      cf.progress.value = 100; progressOut.value = "100%";
      if (!cf.completed.value) cf.completed.value = todayIso();
      if (!cf.start.value) cf.start.value = cf.completed.value;
    } else {
      cf.completed.value = "";
      if (cf.status.value === "practicing" && !cf.start.value) cf.start.value = todayIso();
    }
  });

  chapterForm.addEventListener("submit", (e) => {
    e.preventDefault();
    if (!editing) return;
    const errorEl = document.getElementById("cf-error");
    const status = ["new", "practicing", "mastered"].includes(cf.status.value) ? cf.status.value : "new";
    const start = ISO_DATE.test(cf.start.value) ? cf.start.value : "";
    const completed = status === "mastered" && ISO_DATE.test(cf.completed.value) ? cf.completed.value : "";
    if (start && completed && completed < start) { errorEl.textContent = "The completed date can't be before the start date."; return; }
    errorEl.textContent = "";
    const { bookId, index } = editing;
    const all = childData().progress;
    const p = (all[bookId] = { ...progressFor(bookId) });
    p.skills = { ...(p.skills || {}), [index]: status };
    p.log = { ...(p.log || {}), [index]: {
      start, completed,
      progress: status === "mastered" ? 100 : Math.min(100, Math.max(0, Number(cf.progress.value) || 0)),
      notes: cf.notes.value.trim().slice(0, 500),
    } };
    p.last = new Date().toISOString();
    save(state);
    renderList();
    renderDetail(findSkill(current));
    document.getElementById("cf-saved").textContent = "Saved";
    // Saving unlocks the download buttons for this chapter's pages.
    if (unlockPdf) { unlockPdf(); unlockPdf = null; }
  });

  // Chapter panel: the progress form at the top, then buttons to download the chapter's pages.
  // `pages` is one range or a list (e.g. weeks); each range gets its own download button.
  function openPages(bookId, book, label, pages, chapterIndex = null) {
    const ranges = [].concat(pages || []).filter((r) => r && r.start);
    const dlg = document.getElementById("pdf-dialog");
    document.getElementById("pdf-title").textContent = label;
    document.getElementById("pdf-book").textContent = `${book.title}, ${book.sub}`;

    editing = chapterIndex == null ? null : { bookId, index: chapterIndex };
    chapterForm.hidden = !editing;
    if (editing) fillChapterForm(bookId, chapterIndex);

    const noteEl = document.getElementById("pdf-dl-note");
    const listEl2 = document.getElementById("pdf-dl-list");
    unlockPdf = null;
    if (!ranges.length) {
      noteEl.textContent = "The pages for this chapter aren't linked yet.";
      listEl2.replaceChildren();
    } else {
      // One download button per range (e.g. per week). Disabled until progress is saved.
      const buttons = ranges.map((r) => downloadLink(bookId, book, label, r));
      const setLocked = (locked) => {
        buttons.forEach((b) => b.setAttribute("aria-disabled", String(locked)));
        noteEl.textContent = locked
          ? "Save the progress above to download this chapter's pages."
          : `Download the pages for ${label.toLowerCase()} (PDF).`;
      };
      listEl2.replaceChildren(...buttons);
      setLocked(Boolean(editing));
      if (editing) unlockPdf = () => { setLocked(false); buttons[0].focus(); };
    }
    dlg.showModal();
    dlg.scrollTop = 0;
  }

  // Link that downloads pages start..end as a PDF file named after the book and chapter.
  function bookPagesUrl(bookId, r, name) {
    const q = new URLSearchParams({ start: r.start, end: r.end, download: "true", name });
    return `/api/books/${encodeURIComponent(bookId)}/pages?${q}`;
  }
  function downloadLink(bookId, book, label, r, cls = "dl-btn") {
    const name = [book.title, book.sub, label, r.week ? `Week ${r.week}` : ""].filter(Boolean).join(" - ");
    const a = el("a", { class: cls, href: bookPagesUrl(bookId, r, name), download: "" },
      el("span", { "aria-hidden": "true", html: '<svg viewBox="0 0 24 24"><path d="M12 4v11M7 10l5 5 5-5M5 20h14"/></svg>' }),
      el("span", {}, `Download ${r.week ? `Week ${r.week}` : label}`, el("small", {}, ` · pages ${r.start}–${r.end}`)));
    // A locked link can't be followed.
    a.addEventListener("click", (e) => { if (a.getAttribute("aria-disabled") === "true") e.preventDefault(); });
    return a;
  }
  document.getElementById("pdf-close").addEventListener("click", () => document.getElementById("pdf-dialog").close());

  // Segmented progress track: one segment per skill, coloured by mastery state.
  function track(states, size = "") {
    const m = states.filter((s) => s === "mastered").length;
    const pr = states.filter((s) => s === "practicing").length;
    return el("span", { class: `track ${size}`, role: "img",
      "aria-label": `${m} of ${states.length} skills mastered, ${pr} practicing` },
      states.map((st) => el("span", { class: `seg is-${st}` })));
  }

  // Hope In Steps default cover for targets that have no cover image.
  function defaultCover(b) {
    return el("div", { class: "default-cover", role: "img", "aria-label": `${b.title} (no cover image)` },
      el("img", { src: "/images/logo-footprint.svg", alt: "", width: "64", height: "64" }),
      el("span", { class: "dc-title" }, b.title),
      el("span", { class: "dc-brand" }, "Hope In Steps"));
  }
  function mini(value, label) {
    return el("span", { class: "mini" }, el("b", {}, value), el("span", {}, label));
  }
  function stat(value, label) {
    return el("div", { class: "stat" }, el("b", {}, value), el("span", {}, label));
  }

  function updateSettings(skill, changes, message) {
    childData().settings[skill.id] = { ...settingsFor(skill), ...changes };
    save(state);
    renderList();
    renderDetail(skill);
    const msg = message && document.getElementById("saved-msg");
    if (msg) msg.textContent = message;
  }

  function findSkill(id) { return SKILLS.find((s) => s.id === id) || SKILLS[0]; }
  function showSkill(id) {
    const skill = findSkill(id);
    current = skill.id;
    if (location.hash !== `#${skill.id}`) history.replaceState(null, "", `#${skill.id}`);
    render();
  }

  // ---------- children ----------
  const switcherEl = document.getElementById("child-switcher");
  const skillsTitleEl = document.getElementById("skills-title");
  const dialog = document.getElementById("child-dialog");
  const childForm = document.getElementById("child-form");
  let editingId = null;

  const gradeLabel = (g) => (g === "Pre-K" || g === "K" ? g : `Grade ${g}`);
  const initial = (name) => (name.trim()[0] || "?").toUpperCase();
  const newId = () => (crypto.randomUUID ? crypto.randomUUID() : `c${Date.now()}${Math.random().toString(16).slice(2)}`);

  function renderSwitcher() {
    const c = child();
    if (!c) { switcherEl.replaceChildren(); return; }
    const selectEl = el("select", {
      id: "child-select", "aria-label": "Switch child",
      onchange: (e) => { state.active = e.target.value; save(state); render(); },
    }, state.children.map((k) => el("option", { value: k.id, selected: k.id === c.id }, `${k.name} · ${gradeLabel(k.grade)}`)));
    switcherEl.replaceChildren(
      el("span", { class: "avatar", "aria-hidden": "true" }, initial(c.name)),
      selectEl,
      el("button", { class: "icon-btn", type: "button", title: `Edit ${c.name}`, "aria-label": `Edit ${c.name}`, onclick: () => openChildDialog(c.id),
        html: '<svg viewBox="0 0 24 24"><path d="M4 20h4L19 9a2.8 2.8 0 0 0-4-4L4 16z"/></svg>' }),
      el("button", { class: "icon-btn add", type: "button", title: "Add a child", "aria-label": "Add a child", onclick: () => openChildDialog(null),
        html: '<svg viewBox="0 0 24 24"><path d="M12 5v14M5 12h14"/></svg>' }),
    );
  }

  function openChildDialog(id) {
    editingId = id;
    const c = state.children.find((k) => k.id === id);
    childForm.reset();
    document.getElementById("child-dialog-title").textContent = c ? `Edit ${c.name}` : "Add a child";
    document.getElementById("child-submit").textContent = c ? "Save" : "Add child";
    document.getElementById("child-remove").hidden = !c;
    document.getElementById("child-cancel").hidden = state.children.length === 0;
    childForm.elements.name.value = c ? c.name : "";
    childForm.elements.grade.value = c ? c.grade : "1";
    childForm.elements.support.value = c ? c.support : "moderate";
    document.getElementById("child-error").textContent = "";
    dialog.showModal();
    childForm.elements.name.focus();
  }

  childForm.addEventListener("submit", (e) => {
    e.preventDefault();
    const name = childForm.elements.name.value.trim().replace(/\s+/g, " ");
    const grade = childForm.elements.grade.value;
    const support = childForm.elements.support.value;
    const errorEl = document.getElementById("child-error");
    if (!name) { errorEl.textContent = "Enter a nickname."; return; }
    if (state.children.some((k) => k.id !== editingId && k.name.toLowerCase() === name.toLowerCase())) {
      errorEl.textContent = "You already have a child with that nickname."; return;
    }
    if (!GRADES.includes(grade) || !SUPPORT_LEVELS.some(([k]) => k === support)) return;
    if (editingId) {
      Object.assign(state.children.find((k) => k.id === editingId), { name, grade, support });
    } else {
      const c = { id: newId(), name, grade, support };
      state.children.push(c);
      state.active = c.id;
    }
    save(state);
    dialog.close();
    render();
  });

  document.getElementById("child-cancel").addEventListener("click", () => dialog.close());
  document.getElementById("child-remove").addEventListener("click", () => {
    const c = state.children.find((k) => k.id === editingId);
    if (!c || !confirm(`Remove ${c.name}? Their course targets and progress on this device will be deleted.`)) return;
    state.children = state.children.filter((k) => k.id !== c.id);
    delete state.data[c.id];
    if (state.active === c.id) state.active = state.children[0]?.id || null;
    save(state);
    dialog.close();
    render();
  });
  // The first child is required, so Esc can't dismiss the dialog when none exist yet.
  dialog.addEventListener("cancel", (e) => { if (state.children.length === 0) e.preventDefault(); });

  function renderEmpty() {
    skillsTitleEl.textContent = "Skills";
    listEl.replaceChildren();
    detailEl.replaceChildren(
      el("div", { class: "empty" },
        el("h2", {}, "Add your first child"),
        el("p", {}, "Each child gets their own course targets and progress. You can add more children and switch between them at any time."),
        el("button", { class: "start-btn", type: "button", onclick: () => openChildDialog(null) }, "Add a child")));
  }

  function render() {
    renderSwitcher();
    const c = child();
    if (!c) { renderEmpty(); return; }
    skillsTitleEl.textContent = `Skills for ${c.name}`;
    const skill = findSkill(current);
    renderList();
    renderDetail(skill);
  }

  // Populate the grade and support dropdowns once.
  childForm.elements.grade.replaceChildren(...GRADES.map((g) => el("option", { value: g }, gradeLabel(g))));
  childForm.elements.support.replaceChildren(...SUPPORT_LEVELS.map(([v, label]) => el("option", { value: v }, label)));

  window.addEventListener("hashchange", () => showSkill(location.hash.slice(1)));
  fetch(DATA_URL, { cache: "no-cache" })
    .then((r) => { if (!r.ok) throw new Error(`HTTP ${r.status}`); return r.json(); })
    .then((json) => {
      loadData(json);
      if (!SKILLS.length) throw new Error("no skills in data file");
      current = findSkill(location.hash.slice(1)).id;
      render();
      if (!child()) openChildDialog(null);
    })
    .catch((err) => {
      console.error("Could not load skills data:", err);
      detailEl.replaceChildren(el("p", { class: "notice" }, "The skills list couldn't be loaded. Refresh the page to try again."));
    });
})();
