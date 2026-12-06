/* Product Factory Dashboard — project views: docs, research, mockups, tasks, agents, models, release; wizard; doctor. */
"use strict";

const P = () => S.project;
const fileUrl = (pid, path) => `/api/p/${pid}/file?path=${encodeURIComponent(path)}`;

// ================================================================ documents
let mermaidLoading = null;
function loadMermaid() {
  if (window.mermaid) return Promise.resolve();
  if (!mermaidLoading) mermaidLoading = new Promise(res => {
    const sc = document.createElement("script");
    sc.src = "/static/vendor/mermaid.min.js";
    sc.onload = () => { mermaid.initialize({ startOnLoad: false, theme: "neutral", fontFamily: "Inter, BnSans, sans-serif" }); res(); };
    document.body.appendChild(sc);
  });
  return mermaidLoading;
}

function renderMarkdown(text, changed) {
  // render block by block, so blocks that changed since the last visit can be marked
  const toks = marked.lexer(text || "");
  let line = 0;
  const ranges = changed || [];
  const out = [];
  let open = false;
  for (const tok of toks) {
    const n = (tok.raw.match(/\n/g) || []).length;
    const start = line, end = line + Math.max(1, n);
    line += n;
    let html;
    if (tok.type === "code" && (tok.lang || "").toLowerCase() === "mermaid") html = `<div class="mermaid">${esc(tok.text)}</div>`;
    else {
      const arr = [tok];
      arr.links = toks.links;
      html = marked.parser(arr);
    }
    const hit = tok.type !== "space" && ranges.some(([a, b]) => a < end && b > start);
    if (hit && !open) { out.push(`<div class="changed-tag">${t("changed_since")}</div>`); open = true; }
    if (!hit && tok.type !== "space") open = false;
    out.push(hit ? `<div class="changed">${html}</div>` : html);
  }
  return out.join("");
}

S.docState = { raw: false, quote: "" };
S.views.docs = {
  live: changed => changed.some(k => ["docs", "comments"].includes(k)) && !document.activeElement?.closest?.(".add"),
  async render(ov, r, live) {
    const pid = ov.id;
    const list = await api(`/api/p/${pid}/docs`);
    const files = list.files;
    if (!files.length) return `<div class="vbody"><div class="empty">${t("no_docs")}</div></div>`;
    const cur = r.rest || "docs/product/PRD.md";
    const curFile = files.find(f => f.path === cur) || files.find(f => f.name === "PRD.md") || files[0];
    const doc = await api(`/api/p/${pid}/doc?path=${encodeURIComponent(curFile.path)}`);
    if (!live) api(`/api/p/${pid}/doc/seen`, { path: curFile.path }).catch(() => {});
    let lastDir = null;
    const tree = files.map(f => {
      let grp = "";
      if (f.dir !== lastDir) { grp = f.dir ? `<div class="grp">${esc(f.dir)}/</div>` : ""; lastDir = f.dir; }
      const dot = (f.changed && f.path !== curFile.path) ? `<span class="chg"></span>` : "<span></span>";
      return `${grp}<a class="f ${f.path === curFile.path ? "on" : ""}" href="#/p/${pid}/docs/${f.path}"><span><span class="n">${esc(f.name)}</span><br><span class="u">${ago(f.mtime)}</span></span>${dot}</a>`;
    }).join("");
    const opn = list.comments.filter(c => c.status === "open").length;
    const comments = doc.comments.map(c => `<div class="cm"><div class="who"><span class="av">${S.lang === "bn" ? "তু" : "Y"}</span><b>${t("you")}</b><span class="muted">· ${ago(c.t)}</span>
        <a class="muted" style="margin-left:auto;font-size:12px" data-act="del-comment" data-id="${c.id}">${t("delete")}</a></div>
        ${c.quote ? `<div class="q">${esc(c.quote)}</div>` : ""}<div class="tx">${esc(c.text)}</div>
        <div class="stt ${c.status === "sent" ? "sent" : ""}"><span class="dot ${c.status === "sent" ? "" : "amber"}"></span>${t(c.status === "sent" ? "comment_sent" : "comment_goes_to", { role: roleName(c.role) })}</div></div>`).join("");
    const body = S.docState.raw ? `<div class="raw">${esc(doc.text)}</div>` : `<div class="doc" id="doc-body">${renderMarkdown(doc.text, doc.changed)}</div>`;
    S.after = () => {
      document.querySelectorAll("#doc-body .mermaid").length && loadMermaid().then(() => mermaid.run({ nodes: document.querySelectorAll("#doc-body .mermaid") }).catch(() => {}));
      const db = document.getElementById("doc-body");
      if (db) db.addEventListener("mouseup", () => {
        const s = String(window.getSelection() || "").trim();
        if (s.length > 2) { S.docState.quote = s.slice(0, 400); const q = document.getElementById("cm-quote"); if (q) { q.textContent = S.docState.quote; q.classList.remove("hidden"); } }
      });
      const ta = document.getElementById("cm-text");
      if (ta) ta.addEventListener("input", () => { S.dirty = !!ta.value.trim(); });
    };
    return `<div class="dgrid" style="height:100%"><nav class="tree" data-keep-scroll="tree"><div class="root">docs/product/</div>${tree}
        <div class="leg"><span class="chg" style="width:6px;height:6px;border-radius:50%;background:var(--amber-dot)"></span>${t("changed_recently")}</div></nav>
      <div class="docpane" data-keep-scroll="doc-${esc(curFile.path)}">
        <div class="docbar"><span class="muted" style="font-size:12.5px"><span class="mono">${esc(curFile.path)}</span> · ${ago(doc.mtime)}</span>
          <span class="row-flex"><span class="seg"><button class="${S.docState.raw ? "" : "on"}" data-act="doc-raw" data-v="0">${t("rendered")}</button><button class="${S.docState.raw ? "on" : ""}" data-act="doc-raw" data-v="1">${t("raw")}</button></span>
          <button class="btn sm" data-act="open-editor" data-path="${esc(curFile.path)}">${t("open_in_editor")}</button></span></div>
        ${body}</div>
      <aside class="cmts"><h4>${t("comments")} <span>${t("open_n", { n: num(opn) })}</span></h4>${comments}
        <div class="add"><div class="q hidden" id="cm-quote"></div><textarea id="cm-text" placeholder="${esc(t("comment_ph"))}"></textarea>
          <div class="ft"><span>${t("comment_goes_to", { role: roleName(roleForPath(curFile.path)) })}</span><button class="btn sm primary" data-act="add-comment" data-path="${esc(curFile.path)}">${t("comment_add")}</button></div></div>
      </aside></div>`;
  },
};
function roleForPath(p) {
  const m = [["research/", "analyst"], ["PRD.md", "pm"], ["IDEA.md", "pm"], ["DESIGN.md", "designer"], ["design/", "designer"], ["STACK.md", "architect"], ["ARCHITECTURE.md", "architect"], ["TASKS.md", "architect"], ["RELEASE.md", "release"], ["release/", "release"]];
  for (const [k, r] of m) if (p.includes(k)) return r;
  return "orchestrator";
}
ACT["doc-raw"] = el => { S.docState.raw = el.dataset.v === "1"; render(true); };
ACT["add-comment"] = async el => {
  const ta = document.getElementById("cm-text");
  if (!ta.value.trim()) return;
  await api(`/api/p/${P().id}/comments`, { path: el.dataset.path, text: ta.value, quote: S.docState.quote });
  S.docState.quote = "";
  S.dirty = false;
  render(true);
};
ACT["del-comment"] = async el => { await api(`/api/p/${P().id}/comments`, { delete: el.dataset.id }); render(true); };
ACT["open-editor"] = async el => { try { await api(`/api/p/${P().id}/open`, { path: el.dataset.path }); } catch (e) { toast(t("failed", { e: e.message }), "err"); } };

// ================================================================ research
S.views.research = {
  live: changed => changed.includes("docs"),
  async render(ov) {
    const pid = ov.id;
    const d = await api(`/api/p/${pid}/research`);
    S.research = d;
    if (!d.rows.length) {
      const legacy = ov.pipeline?.idea_lab?.every(s => s.status === "skipped");
      return `<div class="vhead"><div><h1>${t("research_title")}</h1><p>${t("research_sub")}</p></div></div>
        <div class="vbody"><div class="empty">${legacy ? t("skipped_old") + ` · <a href="#/p/${pid}/docs/docs/product/RESEARCH.md">RESEARCH.md</a>` : t("no_research")}</div></div>`;
    }
    const panel = d.panel || {};
    const models = panel.models_answered || [];
    const byId = d.votes || {};
    const ch = d.choices || {};
    const col = (row, ...names) => { for (const n of names) { const k = Object.keys(row).find(x => x.toLowerCase().startsWith(n.toLowerCase())); if (k) return row[k]; } return ""; };
    const rows = d.rows.map(row => {
      const id = col(row, "Id");
      const v = byId[id] || {};
      const votes = models.map(m => { const vv = (v.votes || {})[m]; const sc = vv ? { must: 3, should: 2, could: 1, skip: 0 }[vv.verdict] : null; return `<i class="${sc == null ? "" : "v" + sc}" title="${esc(m + ": " + (vv ? vv.verdict + " — " + vv.why : "-"))}"></i>`; }).join("");
      const choice = ch[id] || "";
      const pri = (col(row, "Priority") || "").toLowerCase().replace(/[^a-z]/g, "");
      return `<tr class="${choice === "drop" ? "drop" : ""}"><td class="id">${esc(col(row, "Rank"))}</td><td class="id">${esc(id)}</td>
        <td><div class="fn">${inlineMd(col(row, "Feature"))}</div><div class="fd">${inlineMd(col(row, "What the user"))}</div></td>
        <td><span class="grp-tag">${esc(col(row, "Group"))}</span></td>
        <td>${esc(col(row, "Panel"))}${models.length ? `<div class="votes">${votes}</div>` : ""}${v.split ? `<div class="warn-line" style="font-size:11.5px">split</div>` : ""}</td>
        <td>${esc(col(row, "Free"))}</td><td class="mono">${esc(col(row, "Effort"))}</td><td><span class="pri ${pri}">${esc(col(row, "Priority"))}</span></td>
        <td><div class="pick" data-id="${esc(id)}">${["P0", "P1", "drop"].map(c => `<button class="${choice === c ? "on " + (c === "P1" ? "p1" : c === "drop" ? "drop" : "") : ""}" data-act="pick" data-id="${esc(id)}" data-v="${c}">${c === "drop" ? t("drop") : c}</button>`).join("")}</div></td></tr>`;
    }).join("");
    const splits = (panel.features || []).filter(f => f.split).slice(0, 8);
    const missing = (panel.missing || []).slice(0, 8);
    const plans = d.plans || [];
    return `<div class="vhead"><div><h1>${t("research_title")}</h1><p>${t("research_sub")}</p></div>
        <div class="row-flex">${d.report ? `<a class="btn" href="#/p/${pid}/docs/docs/product/research/REPORT.md">${t("open_report")}</a>` : ""}<a class="btn" href="#/p/${pid}/docs/docs/product/research/FEATURES.md">FEATURES.md</a></div></div>
      <div class="two"><div class="vbody"><p class="note" style="margin-bottom:10px">${t("choice_hint")}</p>
        <table class="feat"><thead><tr><th>${t("col_rank")}</th><th>Id</th><th>${t("col_feature")}</th><th>${t("col_group")}</th><th>${t("col_votes")}</th><th>${t("col_tier")}</th><th>${t("col_effort")}</th><th>${t("col_priority")}</th><th>${t("col_choice")}</th></tr></thead><tbody>${rows}</tbody></table></div>
      <aside class="side">
        ${models.length ? `<div class="blk"><h4>${t("panel_models")} <span class="muted" style="font-weight:400">${num(models.length)}/${num((panel.models_asked || []).length)}</span></h4><ul class="ulist">${models.map(m => `<li><span class="mono">${esc(m)}</span></li>`).join("")}</ul></div>` : ""}
        ${splits.length ? `<div class="blk"><h4>${t("disagreements")}</h4>${splits.map(f => `<div style="padding:6px 0;border-bottom:1px solid var(--rule-2);font-size:13px"><b>${esc(f.id)}</b> ${esc(f.name)}<div class="muted" style="font-size:12px">${Object.entries(f.votes || {}).map(([m, v]) => `${esc(m)}: ${esc(v.verdict)}`).join(" · ")}</div></div>`).join("")}</div>` : ""}
        ${missing.length ? `<div class="blk"><h4>${t("missing_named")}</h4>${missing.map(x => `<div style="padding:6px 0;border-bottom:1px solid var(--rule-2);font-size:13px"><b>${esc(x.mentions[0].name)}</b> <span class="muted">×${num(x.count)}</span><div class="muted" style="font-size:12px">${esc(x.mentions[0].why)}</div></div>`).join("")}</div>` : ""}
        ${plans.length ? `<div class="blk"><h4>${t("plans_title")}</h4><table class="plain">${plans.map(p => `<tr><td>${esc(p.Plan)}</td><td class="mono">${esc(p.Price)}</td></tr>`).join("")}</table></div>` : ""}
      </aside></div>`;
  },
};
ACT.pick = async el => {
  const ch = { ...(S.research?.choices || {}) };
  ch[el.dataset.id] = ch[el.dataset.id] === el.dataset.v ? "" : el.dataset.v;
  const r = await api(`/api/p/${P().id}/research`, { choices: ch });
  S.research.choices = r.choices;
  toast(t("choices_saved"));
  render(true);
};

// ================================================================ mockups
S.views.mockups = {
  live: changed => changed.includes("docs"),
  async render(ov) {
    const pid = ov.id;
    const d = await api(`/api/p/${pid}/mockups`);
    S.mockData = d;
    const rev = d.reviews || {};
    const card = m => {
      const phone = m.w && m.w < 700;
      const r = rev[m.path] || {};
      return `<div class="mk"><div class="frame ${phone ? "" : "desk"} ${m.dark ? "dark" : ""}" data-act="zoom" data-src="${fileUrl(pid, m.path)}"><img src="${fileUrl(pid, m.path)}" loading="lazy" alt="${esc(m.name)}"></div>
        <div class="cap"><span><span class="nm">${esc(m.name)}</span> <span class="muted">${m.dark ? t("dark") : t("light")}</span></span>
          <span class="rev"><button class="btn xs ${r.verdict === "ok" ? "primary" : ""}" data-act="mk-ok" data-path="${esc(m.path)}">${t("looks_ok")}</button>
          <button class="btn xs ${r.verdict === "change" ? "outline" : ""}" data-act="mk-change" data-path="${esc(m.path)}">${t("needs_change")}</button></span></div>
        ${r.comment ? `<div class="note">${esc(r.comment)}</div>` : ""}
        ${d.qa.length ? `<a style="font-size:12.5px" data-act="mk-compare" data-path="${esc(m.path)}">${t("compare")}</a>` : ""}</div>`;
    };
    let body;
    if (!d.items.length) body = `<div class="empty">${t("no_mockups")}</div>`;
    else if (d.options.length > 1) {
      body = d.options.map(o => `<h3 class="sec" style="margin:18px 0 10px">${esc(o)} ${rev._chosen_option === o ? `<span class="status">${t("chosen")}</span>` : `<button class="btn sm" data-act="mk-option" data-o="${esc(o)}">${t("choose_option")}</button>`}</h3>
        <div class="gal">${d.items.filter(m => m.option === o).map(card).join("")}</div>`).join("");
    } else body = `<div class="gal">${d.items.map(card).join("")}</div>`;
    const qa = d.qa.length ? `<h3 class="sec" style="margin:30px 0 10px">${t("qa_shots")} <span class="n">${num(d.qa.length)}</span></h3>
      <div class="shots">${d.qa.slice(0, 40).map(q => `<div><img src="${fileUrl(pid, q.path)}" loading="lazy" data-act="zoom" data-src="${fileUrl(pid, q.path)}" title="${esc(q.task + " · " + q.name)}"><div class="note">${esc(q.task)} · ${esc(q.name).slice(0, 30)}</div></div>`).join("")}</div>` : "";
    return `<div class="vhead"><div><h1>${t("mockups_title")}</h1><p>${t("mockups_sub")}</p></div>${d.icon ? `<img src="${fileUrl(pid, d.icon)}" style="width:56px;height:56px">` : ""}</div>
      <div class="vbody">${body}${qa}</div>`;
  },
};
ACT["mk-ok"] = async el => { await api(`/api/p/${P().id}/mockups`, { path: el.dataset.path, verdict: "ok" }); render(true); };
ACT["mk-change"] = async el => {
  const c = prompt(t("change_ph"));
  if (!c) return;
  await api(`/api/p/${P().id}/mockups`, { path: el.dataset.path, verdict: "change", comment: c });
  render(true);
};
ACT["mk-option"] = async el => { await api(`/api/p/${P().id}/mockups`, { choose_option: el.dataset.o }); render(true); };
ACT["mk-compare"] = el => {
  const d = S.mockData;
  const name = el.dataset.path.split("/").pop().replace(/\.png$/, "").replace(/^\d+-/, "").toLowerCase();
  const qa = d.qa.find(q => q.name.toLowerCase().includes(name)) || d.qa[0];
  const pid = P().id;
  const box = document.createElement("div");
  box.className = "lightbox";
  box.innerHTML = `<div class="pair"><div><div class="lab">Mockup</div><img src="${fileUrl(pid, el.dataset.path)}"></div><div><div class="lab">QA · ${esc(qa.task)} · ${esc(qa.name)}</div><img src="${fileUrl(pid, qa.path)}"></div></div>`;
  box.onclick = () => box.remove();
  document.body.appendChild(box);
};

// ================================================================ task board
S.views.tasks = {
  live: () => !document.querySelector(".drawer") && !S.dragging,
  async render(ov, r) {
    const pid = ov.id;
    const d = await api(`/api/p/${pid}/tasks`);
    S.taskData = d;
    const col = tk => {
      if (tk.status === "in-progress") return tk.id === d.current && ["gates", "review+qa"].includes(d.stage) ? "review" : "coder";
      return { todo: "todo", done: "done", blocked: "blocked", skipped: "skipped" }[tk.status] || "todo";
    };
    const cols = { todo: [], coder: [], review: [], done: [], blocked: [], skipped: [] };
    for (const tk of d.tasks) cols[col(tk)].push(tk);
    const card = tk => `<div class="tcard ${tk.priority === "P1" ? "p1" : ""} ${tk.id === d.current && tk.status === "in-progress" ? "cur" : ""}" data-act="task" data-id="${esc(tk.id)}" ${tk.status === "todo" ? `draggable="true" data-drag="${esc(tk.id)}"` : ""}>
        <span class="tid">${esc(tk.id)}</span>${tk.size ? `<span class="sz">${esc(tk.size)}</span>` : ""}<div class="tt">${esc(tk.title)}</div>
        <div class="mt">${tk.priority ? `<span>${esc(tk.priority)}</span>` : ""}${tk.component ? `<span>${esc(tk.component)}</span>` : ""}${tk.id === d.current && tk.status === "in-progress" && d.round ? `<span>${t("rounds")} ${num(d.round)}</span>` : ""}
        ${tk.status === "todo" && tk.priority === "P1" ? `<a data-act="promote" data-id="${esc(tk.id)}">${t("promote")}</a>` : ""}</div></div>`;
    const colHtml = (k, label) => `<div class="col" data-col="${k}"><h4>${label}<span>${num(cols[k].length)}</span></h4>${cols[k].map(card).join("") || `<div class="note">-</div>`}</div>`;
    S.after = () => { bindDrag(); if (r.rest) openTask(r.rest); };
    return `<div class="vhead"><div><h1>${t("tasks_title")}</h1><p>${t("drag_hint")}</p></div>
        <div class="row-flex"><a class="btn" href="#/p/${pid}/docs/docs/product/TASKS.md">TASKS.md</a></div></div>
      <div class="board">${colHtml("todo", t("c_todo"))}${colHtml("coder", t("c_coder"))}${colHtml("review", t("c_review"))}${colHtml("done", t("c_done"))}
        <div class="side-col">${colHtml("blocked", t("c_blocked"))}<div class="sub">${colHtml("skipped", t("c_skipped"))}</div></div></div>`;
  },
};
function bindDrag() {
  document.querySelectorAll("[data-drag]").forEach(el => {
    el.addEventListener("dragstart", e => { S.dragging = el.dataset.drag; el.classList.add("drag"); e.dataTransfer.setData("text/plain", el.dataset.drag); });
    el.addEventListener("dragend", () => { S.dragging = null; el.classList.remove("drag"); document.querySelectorAll(".over,.merge-over").forEach(x => x.classList.remove("over", "merge-over")); });
    el.addEventListener("dragover", e => {
      if (!S.dragging || S.dragging === el.dataset.drag) return;
      e.preventDefault();
      const rc = el.getBoundingClientRect();
      const merge = e.clientY > rc.top + rc.height * 0.35;
      el.classList.toggle("merge-over", merge);
      el.classList.toggle("over", !merge);
    });
    el.addEventListener("dragleave", () => el.classList.remove("over", "merge-over"));
    el.addEventListener("drop", async e => {
      e.preventDefault();
      const src = S.dragging;
      const merge = el.classList.contains("merge-over");
      el.classList.remove("over", "merge-over");
      S.dragging = null;
      if (!src || src === el.dataset.drag) return;
      try {
        if (merge) {
          if (!confirm(t("merge_confirm", { a: el.dataset.drag, b: src }))) return;
          await api(`/api/p/${P().id}/tasks`, { action: "merge", id: el.dataset.drag, drop: src });
        } else await api(`/api/p/${P().id}/tasks`, { action: "move", id: src, before: el.dataset.drag });
        render(true);
      } catch (err) { toast(t("failed", { e: err.message }), "err"); }
    });
  });
}
ACT.promote = async (el, ev) => {
  ev.stopPropagation();
  try { await api(`/api/p/${P().id}/tasks`, { action: "promote", id: el.dataset.id }); render(true); }
  catch (e) { toast(t("failed", { e: e.message }), "err"); }
};
ACT.task = el => openTask(el.dataset.id);
ACT["close-drawer"] = () => { document.querySelector(".drawer")?.remove(); };

function diffHtml(diff) {
  if (!diff) return `<div class="note">${t("no_diff")}</div>`;
  return `<div class="diff">${diff.split("\n").slice(0, 4000).map(l => {
    const c = l.startsWith("diff --git") ? "f" : l.startsWith("@@") ? "h" : l.startsWith("+") && !l.startsWith("+++") ? "a" : l.startsWith("-") && !l.startsWith("---") ? "d" : "";
    return `<div class="${c}">${esc(l) || " "}</div>`;
  }).join("")}</div>`;
}

async function openTask(id) {
  const pid = P().id;
  const d = await api(`/api/p/${pid}/task?id=${encodeURIComponent(id)}`);
  const tk = d.task;
  document.querySelector(".drawer")?.remove();
  const f = tk.fields || {};
  const qa = f["QA steps"] || "";
  const el = document.createElement("div");
  el.className = "drawer";
  el.innerHTML = `<div class="dh"><div><span class="tid">${esc(tk.id)}</span> <span class="sz">${esc(tk.size)}</span> <span class="status ${tk.status === "done" ? "" : tk.status === "blocked" ? "red" : "grey"}">${esc(tk.status)}</span>
      <h2>${esc(tk.title)}</h2><div class="note">${esc(tk.feature)} · ${t("component")}: ${esc(tk.component || "-")} · ${t("depends")}: ${esc(tk.depends.join(", ") || "-")}</div></div>
      <button class="btn sm" data-act="close-drawer">✕</button></div>
    <div class="db">
      ${tk.what ? `<h4>${t("what")}</h4><div class="mdtext">${md(tk.what)}</div>` : ""}
      <h4>${t("acceptance")}</h4><ul class="mdtext">${tk.acceptance.map(a => `<li>${inlineMd(a)}</li>`).join("")}</ul>
      ${qa ? `<h4>${t("qa_steps")}</h4><div class="pre">${esc(qa)}</div>` : ""}
      ${tk.notes ? `<h4>${t("notes")}</h4><div class="mdtext">${inlineMd(tk.notes)}</div>` : ""}
      ${d.commit ? `<h4>${t("commit")}</h4><div class="pre">${esc(d.stat)}</div>` : (d.stat ? `<h4>${t("diff")}</h4><div class="pre">${esc(d.stat)}</div>` : "")}
      ${d.reports.length ? `<h4>${t("review_report")}</h4>${d.reports.map(r => `<details><summary style="cursor:pointer;font-size:13px;margin:4px 0">${esc(r.name)}</summary><div class="pre">${esc(r.text)}</div></details>`).join("")}` : ""}
      ${d.events.length ? `<h4>${t("rounds")}</h4><ul class="log">${d.events.map(e => `<li><span class="t">${esc(hhmm(e.t))}</span><span>${esc(e.type.replace("task_", ""))} ${esc(e.stage || "")} ${e.round ? "· " + t("rounds") + " " + num(e.round) : ""} ${esc(e.verdict || e.reason || "")}</span></li>`).join("")}</ul>` : ""}
      ${d.shots.length ? `<h4>${t("screens")}</h4><div class="shots">${d.shots.map(s => `<img src="${fileUrl(pid, s)}" loading="lazy" data-act="zoom" data-src="${fileUrl(pid, s)}" title="${esc(s.split("/").pop())}">`).join("")}</div>` : ""}
      <h4>${t("diff")}</h4>${diffHtml(d.diff)}
    </div>`;
  document.body.appendChild(el);
}

// ================================================================ agents
S.views.agents = {
  live: () => true,
  async render(ov, r) {
    const pid = ov.id;
    const d = await api(`/api/p/${pid}/agents`);
    const sel = r.rest || (d.agents.find(a => a.status === "running") || {}).key || "";
    const rows = [];
    const seen = new Set();
    for (const a of d.agents) { seen.add(a.key); rows.push({ key: a.key, role: a.role, model: a.model_name || a.model, company: a.company, task: a.task, status: a.status, t: a.started, seconds: a.seconds }); }
    const table = rows.sort((a, b) => String(b.t).localeCompare(String(a.t))).map(a => `<tr class="${a.key === sel ? "sel" : ""}" data-act="go" data-href="#/p/${pid}/agents/${encodeURIComponent(a.key)}">
        <td>${a.status === "running" ? `<span class="dot pulse"></span>` : a.status === "interrupted" ? `<span class="dot amber"></span>` : a.status === "failed" ? `<span class="dot red"></span>` : `<span class="dot faint"></span>`}</td>
        <td>${roleName(a.role)}</td><td>${esc(a.model || "")} ${coTag(a.company)}</td><td class="tid">${esc(a.task || "")}</td><td class="muted">${esc(hhmm(a.t))}</td><td class="mono">${a.seconds ? dur(a.seconds) : ""}</td></tr>`).join("");
    let logHtml = `<div class="empty">${t("pick_agent")}</div>`;
    if (sel) {
      const lg = await api(`/api/p/${pid}/agent-log?key=${encodeURIComponent(sel)}`);
      logHtml = `<div class="alog" id="alog" data-keep-scroll="alog">${lg.lines.map(l => `<div class="${l.kind}">${esc(l.text)}</div>`).join("") || "-"}</div>`;
      S.after = () => { const a = document.getElementById("alog"); if (a && !S.alogUser) a.scrollTop = a.scrollHeight; };
    }
    return `<div class="vhead"><div><h1>${t("agents_title")}</h1><p>${t("agents_sub")}</p></div></div>
      <div class="two"><div class="vbody">
        <h3 class="sec">${t("live_log")} ${sel ? `<span class="n mono">${esc(sel)}</span>` : ""}</h3><div style="margin-top:8px">${logHtml}</div>
        <h3 class="sec" style="margin-top:24px">${t("history")}</h3>
        <table class="hist" style="margin-top:6px"><thead><tr><th></th><th>${t("th_role")}</th><th>${t("th_model")}</th><th>${t("task_word")}</th><th></th><th>${t("time")}</th></tr></thead><tbody>${table || `<tr><td colspan="6" class="muted">-</td></tr>`}</tbody></table>
        <h3 class="sec" style="margin-top:24px">${t("decisions")}</h3><div class="doc" style="padding:0;max-width:none">${d.decisions ? md(d.decisions) : "-"}</div>
      </div><aside class="side"><div class="blk"><h4>${t("orch_log")}</h4>${logList(d.log, 60)}</div>
        <div class="blk"><h4>${t("tokens_time_by_role")}</h4>${usageBars({ usage: d.usage })}</div>
        <div class="blk"><h4>${t("engine_log")} <a data-act="engine-log" style="font-weight:500;font-size:12.5px">${t("open")}</a></h4></div></aside></div>`;
  },
};
ACT["engine-log"] = async () => {
  const d = await api(`/api/p/${P().id}/engine-log`);
  const box = document.createElement("div");
  box.className = "lightbox";
  box.innerHTML = `<div class="pre" style="background:var(--sheet);max-width:1100px;max-height:85vh;width:90vw">${esc(d.text || "-")}</div>`;
  box.onclick = e => { if (e.target === box) box.remove(); };
  document.body.appendChild(box);
};

// ================================================================ models
S.modelUI = { preset: "default" };
const ROLE_ORDER = ["pm", "designer", "architect", "coder", "coder-light", "reviewer", "reviewer-deep", "qa", "release", "scout", "analyst"];
const WHY_BN = [["your choice", "তোমার পছন্দ"], ["smartest", "সবচেয়ে বুদ্ধিমান"], ["best at agentic coding", "এজেন্টিক কোডিংয়ে সেরা"],
  ["best at tool use", "টুল ব্যবহারে সেরা"], ["cheapest that fits the role", "রোলের জন্য যথেষ্ট, সবচেয়ে সস্তা"], ["cheapest", "সবচেয়ে সস্তা"],
  ["highest AI index", "সবচেয়ে বেশি AI index"], [" for its tier", " (এই স্তরে)"], [" available", ""], [", from another company than the coder", ", কোডারের কোম্পানি না"],
  ["another company, so not every role is one company", "অন্য কোম্পানি, যাতে সব রোল এক কোম্পানির না হয়"]];
function whyText(w) {
  if (S.lang !== "bn" || !w) return w || "";
  let s = w;
  for (const [en, bn] of WHY_BN) s = s.split(en).join(bn);
  return s;
}
function planTable(plan, cat, avail, editable) {
  const byId = Object.fromEntries(cat.models.map(m => [m.id, m]));
  const warn = S.modelWarn || [];
  const badRoles = new Set(warn.filter(w => w.role).map(w => w.role));
  const opts = sel => cat.models.filter(m => avail.includes(m.id) || m.id === sel).map(m => `<option value="${m.id}" ${m.id === sel ? "selected" : ""}>${esc(m.name)} · ${esc(m.company)}${avail.includes(m.id) ? "" : " (n/a)"}</option>`).join("");
  return `<table class="roles"><thead><tr><th>${t("th_role")}</th><th>${t("th_model")}</th><th>${t("th_company")}</th><th>${t("th_index")}</th><th>${t("th_why")}</th></tr></thead><tbody>
    ${Object.entries(plan.roles).sort((a, b) => ROLE_ORDER.indexOf(a[0]) - ROLE_ORDER.indexOf(b[0])).map(([k, r]) => { const m = byId[r.model] || {}; return `<tr class="${badRoles.has(k) ? "bad" : ""}"><td class="rl">${roleName(k)}</td>
      <td>${editable ? `<select data-role="${k}" class="role-sel">${opts(r.model)}</select>` : esc(m.name || r.model)}</td>
      <td>${coTag(m.company)}</td><td><span class="idx">${esc(m.aa ?? "")}<span class="bar"><i style="width:${Math.min(100, (m.aa || 0) * 1.4)}%"></i></span></span></td>
      <td class="why">${esc(whyText(r.why))}${m.cli ? ` <span class="mono">${t("runs_via", { cli: m.cli })}</span>` : ""}</td></tr>`; }).join("")}</tbody></table>`;
}
function warnHtml(warn) {
  if (!warn.length) return "";
  return `<div class="inline-warn">${warn.map(w => `<div>${esc(w.code === "same-company" ? t("w_same", { role: roleName(w.role), co: w.company }) : w.code === "unavailable" ? t("w_unavailable", { role: roleName(w.role), model: w.model }) : t("w_" + w.code, { co: w.company }))}</div>`).join("")}</div>`;
}
function rulesStrip(plan, cat) {
  const byId = Object.fromEntries(cat.models.map(m => [m.id, m]));
  const cos = new Set(Object.values(plan.roles).map(r => (byId[r.model] || {}).company));
  if (byId[plan.orchestrator]) cos.add(byId[plan.orchestrator].company);
  const same = (S.modelWarn || []).some(w => w.code === "same-company");
  return `<div class="rules"><span class="lbl">${t("rules")}</span><span>${same ? "✗" : `<span class="check">✓</span>`} ${t("rule_diff_co")}</span><span><span class="check">✓</span> ${t("rule_n_co", { n: num(cos.size) })}</span></div>`;
}
async function modelsBlock(plan, editable) {
  const c = S.catalog || (S.catalog = await api("/api/models/catalog"));
  const byId = Object.fromEntries(c.catalog.models.map(m => [m.id, m]));
  const o = byId[plan.orchestrator] || {};
  const choices = (c.orchestrators || []).filter(x => x.installed || x.model === plan.orchestrator);
  const sel = editable && choices.length
    ? `<select class="orch-sel">${choices.map(x => `<option value="${x.tool}" ${x.model === plan.orchestrator ? "selected" : ""}>${esc(x.name)} · ${esc(x.company)} (${x.tool})${x.available ? "" : " (n/a)"}</option>`).join("")}</select> ${coTag(o.company)}`
    : `${esc(o.name || plan.orchestrator)} ${coTag(o.company)}`;
  return `<div id="models-block"><div class="orch"><div class="rl">${t("r_orchestrator")}<small>${t("orchestrator_row")}</small></div><div class="mdl">${sel}</div>
      <div class="why">${t("orch_why")}${S.route.name === "project" ? `<br><span class="mono">${t("orch_next")}</span>` : ""}</div></div>
    ${planTable(plan, c.catalog, c.available.models || [], editable)}${rulesStrip(plan, c.catalog)}<div id="plan-warn">${warnHtml(S.modelWarn || [])}</div></div>`;
}
async function recheckPlan(tool) {
  const d = await api("/api/models/check", { plan: S.modelPlan, tool });
  S.modelPlan = d.plan;
  S.modelWarn = d.warnings;
  S.dirty = true;
}
async function onRoleChange(sel, after) {
  const plan = S.modelPlan;
  document.querySelectorAll(".role-sel").forEach(s => {
    const r = plan.roles[s.dataset.role];
    if (r && r.model !== s.value) { r.why = S.lang === "bn" ? "তোমার পছন্দ" : "your choice"; r.model = s.value; }
  });
  await recheckPlan();
  if (after) after();
}
document.addEventListener("change", async e => {
  if (!e.target.classList?.contains("orch-sel")) return;
  await recheckPlan(e.target.value);
  const box = document.getElementById("models-block");
  if (box) box.outerHTML = await modelsBlock(S.modelPlan, true);
});
document.addEventListener("change", e => {
  if (e.target.classList?.contains("role-sel")) onRoleChange(e.target, () => { const w = document.getElementById("plan-warn"); if (w) w.innerHTML = warnHtml(S.modelWarn); document.querySelectorAll("table.roles tr").forEach(tr => { const s = tr.querySelector(".role-sel"); if (s) tr.classList.toggle("bad", S.modelWarn.some(w => w.role === s.dataset.role)); }); });
});

S.views.models = {
  live: changed => !S.dirty && changed.includes("models"),
  async render(ov) {
    const pid = ov.id;
    S.catalog = await api("/api/models/catalog");
    const d = await api(`/api/p/${pid}/models`);
    if (!S.dirty || !S.modelPlan || S.modelPlanPid !== pid) { S.modelPlan = d.plan; S.modelWarn = d.warnings; S.modelPlanPid = pid; }
    const c = S.catalog;
    const presets = ["default", "cheap", "best"].map(p => `<button class="${S.modelUI.preset === p ? "on" : ""}" data-act="preset" data-p="${p}">${t("preset_" + p)}</button>`).join("") +
      Object.keys(c.presets.saved || {}).map(p => `<button class="${S.modelUI.preset === p ? "on" : ""}" data-act="preset" data-p="${esc(p)}">${esc(p)}</button>`).join("");
    const clis = c.available.clis || {};
    const cos = {};
    for (const [co, s] of Object.entries(d.usage.companies || {})) cos[co] = s;
    const totalS = Object.values(cos).reduce((a, b) => a + b, 0);
    const usage = totalS ? `<div class="usage">${Object.entries(cos).map(([co, s]) => `<i style="width:${100 * s / totalS}%;background:var(--${coClass(co)})"></i>`).join("")}</div>
      <ul class="ulist">${Object.entries(cos).map(([co, s]) => `<li>${coTag(co)}<span class="mono">${Math.round(100 * s / totalS)}%</span></li>`).join("")}</ul>` : `<div class="empty">${t("no_usage")}</div>`;
    const rf = c.refresh;
    return `<div class="mhead"><div><h1>${t("models_title")}</h1><p>${t("models_sub")}</p></div>
        <div class="r"><div class="seg">${presets}</div></div></div>
      <div class="mbody"><div class="mmain">${S.modelPlan._draft ? `<p class="note" style="margin-bottom:10px">${t("draft_note")}</p>` : ""}${await modelsBlock(S.modelPlan, true)}
        <div class="row-flex" style="margin-top:18px"><button class="btn primary" data-act="save-plan">${t("save_plan")}</button><button class="btn" data-act="plan-default">${t("set_default")}</button><button class="btn ghost" data-act="plan-preset">${t("save_preset")}</button></div></div>
      <aside class="maside">
        <div class="blk"><h4>${t("detected_tools")} <a data-act="recheck">${t("recheck")}</a></h4><ul class="tl">
          ${["claude", "codex", "agy"].map(k => `<li><span class="mono">${k}</span><span class="muted">${clis[k] ? (c.available.models || []).filter(id => (c.catalog.models.find(m => m.id === id) || {}).cli === k).length + " " + t("available_models").split(" ")[0] : t("not_found")}</span><span class="${clis[k] ? "check" : "faint"}">${clis[k] ? "✓" : "–"}</span></li>`).join("")}</ul>
          <div class="note" style="margin-top:6px">${rf.running ? t("checking") + `<div class="pre" style="margin-top:6px;max-height:140px">${esc(rf.log.slice(-8).join("\n"))}</div>` : c.available.checked ? t("checked_at", { t: c.available.checked }) : ""}</div></div>
        <div class="blk"><h4>${t("usage_by_company")}</h4>${usage}</div>
        <div class="blk"><h4>${t("available_models")} <span class="muted" style="font-weight:400">${num((c.available.models || []).length)}</span></h4><ul class="ulist">${(c.available.models || []).map(id => { const m = c.catalog.models.find(x => x.id === id) || {}; return `<li><span>${esc(m.name || id)}</span>${coTag(m.company)}</li>`; }).join("")}</ul></div>
      </aside></div>`;
  },
};
ACT.preset = async el => {
  S.modelUI.preset = el.dataset.p;
  const d = await api("/api/models/draft", { preset: el.dataset.p, tool: S.modelPlan?.tool });
  S.modelPlan = d.plan;
  S.modelWarn = d.warnings;
  S.dirty = true;
  if (S.route.name === "wizard") return wizRender();
  render(true).then(() => { S.dirty = true; });
};
ACT["save-plan"] = async () => {
  await onRoleChange();
  if (S.modelPlan) delete S.modelPlan._draft;
  await api(`/api/p/${P().id}/models`, { plan: S.modelPlan });
  S.dirty = false;
  toast(t("plan_saved"));
  render(true);
};
ACT["plan-default"] = async () => { await onRoleChange(); await api("/api/models/presets", { plan: S.modelPlan, as_default: true }); toast(t("default_saved")); };
ACT["plan-preset"] = async () => {
  const name = prompt(t("preset_name_prompt"));
  if (!name) return;
  await onRoleChange();
  await api("/api/models/presets", { plan: S.modelPlan, name });
  S.catalog = null;
  toast(t("saved"));
  render(true);
};
ACT.recheck = async () => {
  await api("/api/models/refresh", {});
  toast(t("checking"));
  const poll = setInterval(async () => {
    const c = await api("/api/models/catalog");
    S.catalog = c;
    if (S.route.view === "models" && !S.dirty) render(true);
    if (!c.refresh.running) clearInterval(poll);
  }, 4000);
};

// ================================================================ release
S.views.release = {
  live: changed => changed.includes("docs"),
  async render(ov) {
    const pid = ov.id;
    const d = await api(`/api/p/${pid}/release`);
    if (!d.exists) return `<div class="vhead"><div><h1>${t("release_title")}</h1><p>${t("release_sub")}</p></div></div><div class="vbody"><div class="empty">${t("no_release")}</div></div>`;
    const bySec = {};
    for (const c of d.checks) (bySec[c.section] = bySec[c.section] || []).push(c);
    const checks = Object.entries(bySec).map(([s, items]) => `<div class="rl-sec"><h4>${esc(s)}</h4>${items.map(c => `<div class="rl-check ${c.done ? "done" : ""}"><span class="bx">${c.done ? "✓" : ""}</span><span>${inlineMd(c.text)}</span></div>`).join("")}</div>`).join("");
    const you = d.you.map(y => `<li style="margin:6px 0"><b>${esc(y.section)}:</b> ${inlineMd(y.text)}</li>`).join("");
    const iap = d.iap.length ? `<table class="plain"><thead><tr>${Object.keys(d.iap[0]).map(k => `<th>${esc(k)}</th>`).join("")}</tr></thead><tbody>${d.iap.map(r => `<tr>${Object.values(r).map(v => `<td>${inlineMd(v)}</td>`).join("")}</tr>`).join("")}</tbody></table>` : "";
    return `<div class="vhead"><div><h1>${t("release_title")}</h1><p>${t("release_sub")}</p></div><a class="btn" href="#/p/${pid}/docs/release/RELEASE.md">RELEASE.md</a></div>
      <div class="two"><div class="vbody">${you ? `<h3 class="sec">${t("your_todo")}</h3><ul style="padding-left:18px;font-size:14px">${you}</ul>` : ""}
        <h3 class="sec" style="margin-top:20px">${t("checklist")}</h3>${checks}
        ${iap ? `<h3 class="sec" style="margin-top:20px">${t("iap")}</h3>${iap}` : ""}
        ${d.screenshots.length ? `<h3 class="sec" style="margin-top:20px">${t("store_shots")}</h3><div class="shots">${d.screenshots.map(s => `<img src="${fileUrl(pid, s)}" loading="lazy" data-act="zoom" data-src="${fileUrl(pid, s)}">`).join("")}</div>` : ""}
      </div><aside class="side"><div class="blk"><h4>${t("builds")}</h4>${d.builds.length ? `<table class="plain">${d.builds.map(b => `<tr><td class="mono" style="word-break:break-all">${esc(b.path.replace("release/builds/", ""))}</td><td class="muted">${(b.size / 1048576).toFixed(1)} MB</td></tr>`).join("")}</table>` : `<div class="empty">-</div>`}</div>
        <div class="blk"><h4>${t("stores")}</h4>${d.stores.map(s => `<div style="padding:4px 0">${esc(s)}</div>`).join("") || "-"}</div></aside></div>`;
  },
};

// ================================================================ wizard
const PLATS = ["android", "ios", "macos", "windows", "linux", "web", "api", "cli"];
const LANGS = ["bn", "en", "ar", "ur", "hi", "id", "ms", "tr"];
const W = { step: 0, data: null, pid: null, suggesting: false, kind: null, confirmForeign: false };
const WSTEPS = ["idea", "platforms", "revenue", "details", "models", "review"];

async function viewWizard(pid) {
  if (W.pid !== pid) {
    W.pid = pid; W.step = 0; W.confirmForeign = false;
    W.data = { idea: "", name: "", repo: "", package: "", platforms: [], platform_reasons: {}, revenue: { model: "subscription", monthly: true, yearly: true, lifetime: true },
      languages: [S.lang === "bn" ? "bn" : "en", S.lang === "bn" ? "en" : ""].filter(Boolean), data: "device", stack_wish: "", time_budget: "", must_have: "", must_not: "", competitors: "", research_path: "" };
  }
  const home = await api("/api/home");
  S.doctor = home.doctor;
  const proj = home.projects.find(p => p.id === pid);
  if (!proj) return `${topBar("")}<div class="page"><div class="callout red" style="margin:40px"><div><div class="t">?</div></div><div></div></div></div>`;
  if (proj.kind === "project" && proj.phase !== "intake") { location.hash = "#/p/" + pid; return null; }
  W.kind = proj.kind;
  W.path = proj.path;
  S.after = wizBind;
  return wizShell();
}
function wizShell() {
  const steps = WSTEPS.map((s, i) => `<li class="${i === W.step ? "on" : i < W.step ? "done" : ""}" data-act="wz-go" data-i="${i}">${num(i + 1)}. ${t("wz_s_" + s)}</li>`).join("");
  return `${topBar("")}<div class="page"><div class="wiz"><div><ul class="wsteps">${steps}</ul><p class="note" style="margin-top:18px">${esc(t("wz_folder", { path: (W.path || "").replace(/^\/Users\/[^/]+/, "~") }))}</p></div>
    <div class="wpane" id="wpane">${wizPane()}</div></div></div>`;
}
function wizRender() {
  const p = document.getElementById("wpane");
  if (!p) return render();
  document.querySelector(".wsteps").outerHTML = `<ul class="wsteps">${WSTEPS.map((s, i) => `<li class="${i === W.step ? "on" : i < W.step ? "done" : ""}" data-act="wz-go" data-i="${i}">${num(i + 1)}. ${t("wz_s_" + s)}</li>`).join("")}</ul>`;
  p.innerHTML = wizPane();
  wizBind();
}
function wizBind() {
  S.dirty = true;
  document.querySelectorAll("#wpane [data-f]").forEach(el => el.addEventListener("input", () => {
    const k = el.dataset.f;
    W.data[k] = el.value;
  }));
}
function wizPane() {
  const d = W.data;
  const nav = (nextLabel, nextAct) => `<div class="wnav"><button class="btn" data-act="wz-back" ${W.step === 0 ? "disabled" : ""}>← ${t("back")}</button><button class="btn primary" data-act="${nextAct || "wz-next"}">${nextLabel || t("next")} →</button></div>`;
  const foreign = W.kind === "foreign" && !W.confirmForeign ? `<div class="callout" style="margin:0 0 18px"><div><div class="t">${t("wz_foreign")}</div></div><div class="a"><button class="btn" data-act="wz-foreign">${t("wz_foreign_yes")}</button></div></div>` : "";
  switch (WSTEPS[W.step]) {
    case "idea":
      return `${foreign}<h1>${t("wz_title")}</h1><p class="lead">${t("wz_idea_lead")}</p>
        <div class="fld"><label>${t("wz_s_idea")}</label><textarea class="idea" data-f="idea" placeholder="${esc(t("wz_idea_ph"))}">${esc(d.idea)}</textarea></div>
        <div class="fld"><label>${t("wz_competitors")}</label><input class="wide" data-f="competitors" value="${esc(d.competitors)}"></div>
        <div class="fld"><label>${t("wz_research")}</label><input class="wide mono" data-f="research_path" value="${esc(d.research_path)}" placeholder="~/Documents/research.md"><div class="hint">${t("wz_research_hint")}</div></div>
        ${W.suggesting ? `<div class="thinking"><span class="dot pulse"></span>${t("wz_reading")}</div>` : ""}
        ${nav()}`;
    case "platforms":
      return `<h1>${t("wz_s_platforms")}</h1><p class="lead">${t("wz_plat_lead")}${d._suggested ? " " + t("wz_suggested") : ""}</p>
        <div class="fld optgrid">${PLATS.map(p => `<label class="opt ${d.platforms.includes(p) ? "on" : ""}"><input type="checkbox" data-act="wz-plat" data-p="${p}" ${d.platforms.includes(p) ? "checked" : ""}><span class="t">${t("p_" + p)}</span><span class="r">${esc(d.platform_reasons[p] || "")}</span></label>`).join("")}</div>
        <div class="fld" style="display:grid;grid-template-columns:1fr 1fr 1fr;gap:16px">
          <div><label>${t("wz_name")}</label><input class="wide" data-f="name" value="${esc(d.name)}"></div>
          <div><label>${t("wz_repo")}</label><input class="wide mono" data-f="repo" value="${esc(d.repo)}"></div>
          <div><label>${t("wz_package")}</label><input class="wide mono" data-f="package" value="${esc(d.package)}"></div></div>
        ${nav()}`;
    case "revenue": {
      const r = d.revenue;
      const opt = (m, label) => `<label class="opt ${r.model === m ? "on" : ""}"><input type="radio" name="rev" data-act="wz-rev" data-m="${m}" ${r.model === m ? "checked" : ""}><span class="t">${label}</span>${m === "subscription" ? `<span class="r">${r.reason ? esc(r.reason) : ""}</span>` : `<span class="r"></span>`}</label>`;
      return `<h1>${t("wz_s_revenue")}</h1><p class="lead">${t("wz_rev_lead")}</p>
        <div class="fld optgrid">${opt("subscription", t("rev_sub_label"))}${opt("paid", t("rev_paid_label"))}${opt("ads", t("rev_ads_label"))}${opt("free", t("rev_free_label"))}</div>
        ${r.model === "subscription" ? `<div class="fld"><span class="lbl">Premium</span><div class="row-flex" style="gap:22px">${["monthly", "yearly", "lifetime"].map(k => `<label class="chk"><input type="checkbox" data-act="wz-sub" data-k="${k}" ${r[k] ? "checked" : ""}>${t("sub_" + k)}</label>`).join("")}</div></div>` : ""}
        ${nav()}`;
    }
    case "details":
      return `<h1>${t("wz_s_details")}</h1><p class="lead">${t("wz_details_lead")}</p>
        <div class="fld"><span class="lbl">${t("wz_langs")}</span><div class="chips">${[...new Set([...LANGS, ...d.languages])].map(l => `<span class="chip ${d.languages.includes(l) ? "on" : ""}" data-act="wz-lang" data-l="${l}">${esc(l)}</span>`).join("")}
          <input style="width:150px;height:26px" id="wz-more-lang" placeholder="${esc(t("wz_more_lang"))}"><button class="btn xs" data-act="wz-add-lang">+</button></div><div class="hint">${t("wz_langs_hint")}</div></div>
        <div class="fld"><span class="lbl">${t("wz_data")}</span><div class="row-flex" style="gap:22px">
          <label class="chk"><input type="radio" name="data" data-act="wz-data" data-v="device" ${d.data === "device" ? "checked" : ""}>${t("data_device")}</label>
          <label class="chk"><input type="radio" name="data" data-act="wz-data" data-v="server" ${d.data === "server" ? "checked" : ""}>${t("data_server")}</label></div></div>
        <div class="fld"><label>${t("wz_stack")}</label><input class="wide" data-f="stack_wish" value="${esc(d.stack_wish)}" placeholder="${esc(t("wz_stack_ph"))}"></div>
        <div class="fld" style="display:grid;grid-template-columns:1fr 1fr;gap:16px"><div><label>${t("wz_must")}</label><input class="wide" data-f="must_have" value="${esc(d.must_have)}"></div><div><label>${t("wz_mustnot")}</label><input class="wide" data-f="must_not" value="${esc(d.must_not)}"></div></div>
        <div class="fld"><label>${t("wz_budget")}</label><input style="width:260px" data-f="time_budget" value="${esc(d.time_budget)}" placeholder="${esc(t("wz_budget_ph"))}"></div>
        ${nav()}`;
    case "models":
      if (!S.modelPlan || S.modelPlanPid !== "wizard") {
        api("/api/models/draft", {}).then(r => { S.modelPlan = r.plan; S.modelWarn = r.warnings; S.modelPlanPid = "wizard"; wizRender(); });
        return `<h1>${t("wz_s_models")}</h1><div class="thinking"><span class="dot pulse"></span>${t("loading")}</div>`;
      }
      setTimeout(async () => { const b = document.getElementById("wz-models"); if (b) b.innerHTML = await modelsBlock(S.modelPlan, true); }, 0);
      const noModels = !(S.catalog?.available?.models || []).length;
      if (!S.catalog) api("/api/models/catalog").then(c => { S.catalog = c; if (!(c.available.models || []).length) wizRender(); });
      return `<h1>${t("wz_s_models")}</h1><p class="lead">${t("wz_models_lead")}</p>
        ${S.catalog && noModels ? `<div class="inline-warn">${S.catalog.refresh.running ? t("checking") : t("no_models_yet")} <a data-act="recheck">${t("recheck")}</a></div>` : ""}
        <div class="row-flex" style="margin-top:14px"><div class="seg">${["default", "cheap", "best"].map(p => `<button class="${S.modelUI.preset === p ? "on" : ""}" data-act="preset" data-p="${p}">${t("preset_" + p)}</button>`).join("")}</div></div>
        <div id="wz-models" style="margin-top:14px"></div>
        <label class="chk" style="margin-top:14px"><input type="checkbox" id="wz-save-default">${t("wz_save_default")}</label>
        ${nav()}`;
    case "review": {
      const r = d.revenue;
      return `<h1>${t("wz_s_review")}</h1><p class="lead">${t("wz_review_lead")}</p>
        <div class="review"><dl>
          <dt>${t("wz_s_idea")}</dt><dd>${esc(d.idea)}</dd>
          <dt>${t("wz_name")}</dt><dd>${esc(d.name)} <span class="mono muted">${esc(d.repo)} ${esc(d.package)}</span></dd>
          <dt>${t("platforms")}</dt><dd>${esc(d.platforms.map(p => t("p_" + p)).join(", "))}</dd>
          <dt>${t("revenue")}</dt><dd>${t("rev_" + r.model)}${r.model === "subscription" ? " · " + ["monthly", "yearly", "lifetime"].filter(k => r[k]).map(k => t("sub_" + k)).join(", ") : ""}</dd>
          <dt>${t("languages")}</dt><dd>${esc(d.languages.join(", "))}</dd>
          <dt>${t("data_where")}</dt><dd>${d.data === "server" ? t("data_server") : t("data_device")}</dd>
          ${d.stack_wish ? `<dt>${t("stack")}</dt><dd>${esc(d.stack_wish)}</dd>` : ""}
          ${d.time_budget ? `<dt>${t("time_budget")}</dt><dd>${esc(d.time_budget)}</dd>` : ""}
          ${d.research_path ? `<dt>${t("wz_research")}</dt><dd class="mono">${esc(d.research_path)}</dd>` : ""}
          <dt>${t("model_plan")}</dt><dd>${S.modelPlan ? Object.entries(S.modelPlan.roles).map(([k, v]) => `${roleName(k)}: ${esc(v.model)}`).join(" · ") : "-"}</dd>
        </dl></div>
        <label class="chk" style="margin-top:18px"><input type="checkbox" id="wz-dry" ${d.dry_run ? "checked" : ""}>${t("wz_dry")}</label><div class="hint note">${t("wz_dry_hint")}</div>
        ${nav(t("wz_start"), "wz-start")}`;
    }
  }
  return "";
}
ACT["wz-foreign"] = () => { W.confirmForeign = true; wizRender(); };
ACT["wz-go"] = el => { const i = +el.dataset.i; if (i <= W.step || W.data.idea.trim()) { W.step = i; wizRender(); } };
ACT["wz-back"] = () => { W.step = Math.max(0, W.step - 1); wizRender(); };
ACT["wz-next"] = async () => {
  const d = W.data;
  if (W.step === 0) {
    if (W.kind === "foreign" && !W.confirmForeign) return toast(t("wz_foreign"), "warn");
    if (!d.idea.trim()) return toast(t("wz_need_idea"), "warn");
    if (!d._suggested || d._suggested !== d.idea) {
      W.suggesting = true; wizRender();
      try {
        const { job } = await api("/api/suggest", { idea: d.idea, lang: S.lang });
        let res = null;
        for (let i = 0; i < 90 && !res; i++) {
          await new Promise(r => setTimeout(r, 1500));
          const p = await api("/api/suggest?job=" + job);
          if (p.done) res = p.result || {};
        }
        if (res) applySuggest(res);
      } catch (e) { toast(t("failed", { e: e.message }), "err"); }
      W.suggesting = false;
      d._suggested = d.idea;
    }
  }
  if (W.step === 1 && !d.platforms.length) return toast(t("wz_need_platform"), "warn");
  W.step = Math.min(WSTEPS.length - 1, W.step + 1);
  wizRender();
};
function applySuggest(res) {
  const d = W.data;
  d.name = d.name || res.name || "";
  const slug = (d.name || "app").toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "");
  d.repo = d.repo || slug;
  const owner = (res.accounts?.gh_owner || "owner").toLowerCase().replace(/[^a-z0-9]/g, "");
  d.package = d.package || `com.${owner}.${slug.replace(/-/g, "")}`;
  d.pitch = res.pitch || ""; d.users = res.users || "";
  d.platforms = PLATS.filter(p => res.platforms?.[p]?.[0]);
  d.platform_reasons = Object.fromEntries(PLATS.map(p => [p, res.platforms?.[p]?.[1] || ""]));
  if (res.revenue) d.revenue = { model: res.revenue.model || "subscription", monthly: res.revenue.monthly !== false, yearly: res.revenue.yearly !== false, lifetime: res.revenue.lifetime !== false, reason: res.revenue.reason || "" };
  if (res.languages?.length) d.languages = res.languages;
  if (res.data) d.data = res.data;
}
ACT["wz-plat"] = (el, ev) => {
  const p = el.dataset.p;
  const d = W.data;
  d.platforms = d.platforms.includes(p) ? d.platforms.filter(x => x !== p) : [...d.platforms, p];
  if (p === "api" && d.platforms.includes("api")) d.data = "server";
  wizRender();
};
ACT["wz-rev"] = el => { W.data.revenue.model = el.dataset.m; wizRender(); };
ACT["wz-sub"] = el => { W.data.revenue[el.dataset.k] = !W.data.revenue[el.dataset.k]; wizRender(); };
ACT["wz-lang"] = el => { const l = el.dataset.l; const d = W.data; d.languages = d.languages.includes(l) ? d.languages.filter(x => x !== l) : [...d.languages, l]; wizRender(); };
ACT["wz-add-lang"] = () => { const v = document.getElementById("wz-more-lang").value.trim().toLowerCase(); if (v && !W.data.languages.includes(v)) W.data.languages.push(v); wizRender(); };
ACT["wz-data"] = el => { W.data.data = el.dataset.v; if (el.dataset.v === "server" && !W.data.platforms.includes("api")) W.data.platforms.push("api"); wizRender(); };
ACT["wz-start"] = async el => {
  el.disabled = true;
  const d = { ...W.data };
  delete d._suggested;
  if (S.modelPlan && S.modelPlanPid === "wizard") {
    document.querySelectorAll(".role-sel").forEach(s => { if (S.modelPlan.roles[s.dataset.role]) S.modelPlan.roles[s.dataset.role].model = s.value; });
    d.plan = S.modelPlan;
  }
  d.save_default = !!document.getElementById("wz-save-default")?.checked;
  d.confirm_foreign = W.confirmForeign;
  d.dry_run = !!document.getElementById("wz-dry")?.checked;
  d.user_lang = S.lang;
  try {
    await api(`/api/p/${W.pid}/intake`, d);
    S.dirty = false;
    const pid = W.pid;
    W.pid = null;
    S.modelPlanPid = null;
    location.hash = "#/p/" + pid;
  } catch (e) { toast(t("failed", { e: e.message }), "err"); el.disabled = false; }
};

// ================================================================ doctor + settings
async function viewDoctor() {
  const d = await api("/api/doctor");
  const s = await api("/api/settings");
  S.settings = s;
  const ok = b => b ? `<span class="check">✓</span>` : `<span class="err-line">✗</span>`;
  const perm = "Notification" in window ? Notification.permission : "denied";
  return `${topBar()}<div class="page"><div class="vhead" style="padding:24px 56px 16px"><div><h1>${t("doctor_title")}</h1><p>${t("doctor_sub")}</p></div><button class="btn" data-act="doctor-refresh">${t("recheck")}</button></div>
    <div class="dgrid2"><div>
      <h3 class="sec">${t("tools_word")}</h3><table class="plain">${Object.entries(d.clis).map(([k, v]) => `<tr><td>${ok(v.installed)}</td><td class="mono">${k}</td><td class="muted">${esc(v.version || (v.installed ? "" : t("not_found")))}</td></tr>`).join("")}</table>
      <h3 class="sec" style="margin-top:20px">${t("skills_word")}</h3><table class="plain">${Object.entries(d.skills).map(([k, v]) => `<tr><td>${ok(!!v.path)}</td><td>${esc(k)} <span class="muted">${esc(v.version)}</span></td><td>${v.source === "bundled" ? t("skill_bundled") : `<span class="mono" style="word-break:break-all">${esc(v.path || t("not_found"))}</span>`}</td></tr>`).join("")}</table>
      <h3 class="sec" style="margin-top:20px">${t("computer")}</h3><table class="plain">
        <tr><td>${ok(!!d.git)}</td><td>git</td><td>${esc(d.git || t("git_missing"))}</td></tr>
        <tr><td>${ok(!!d.gh_user)}</td><td>GitHub (gh)</td><td>${esc(d.gh_user || t("not_signed_in"))}</td></tr>
        <tr><td>${ok(d.git_identity)}</td><td>git identity</td><td></td></tr>
        <tr><td>${ok(d.chrome)}</td><td>Chrome</td><td></td></tr>
        <tr><td>${ok(true)}</td><td>Python</td><td>${esc(d.python)}</td></tr></table>
    </div><div>
      <h3 class="sec">${t("available_models")} <span class="n">${num(d.models.length)}/${num(d.catalog_models)}</span></h3>
      <p class="note">${d.models_checked ? t("checked_at", { t: d.models_checked }) : ""} · <a href="#" data-act="recheck">${t("recheck")}</a></p>
      <ul class="ulist" style="margin-top:6px">${d.models.map(m => `<li class="mono">${esc(m)}</li>`).join("")}</ul>
      <h3 class="sec" style="margin-top:24px">${t("settings")}</h3><table class="plain">
        <tr><td>${t("ui_language")}</td><td>${langSwitch()}</td></tr>
        <tr><td>${t("orchestrator_tool")}</td><td><select data-setting="tool">${["claude", "codex", "agy"].map(x => `<option ${s.tool === x ? "selected" : ""}>${x}</option>`).join("")}</select></td></tr>
        <tr><td>${t("notifications")}</td><td>${perm === "granted" ? t("notif_on") : perm === "denied" ? t("notif_blocked") : `<button class="btn sm" data-act="notif">${t("notif_enable")}</button>`}</td></tr>
        <tr><td class="muted">${t("auto_continue")}</td><td><input type="checkbox" disabled></td></tr></table>
    </div></div></div>`;
}
ACT["doctor-refresh"] = async () => { await api("/api/doctor", { force: true }); render(true); };
ACT.notif = async () => { await Notification.requestPermission(); render(true); };
document.addEventListener("change", async e => {
  const k = e.target.dataset?.setting;
  if (!k) return;
  await api("/api/settings", { [k]: e.target.value });
  toast(t("saved"));
});
