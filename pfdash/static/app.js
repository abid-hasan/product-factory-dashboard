/* Product Factory Dashboard — core: helpers, router, live updates, home, project shell, project dashboard. */
"use strict";

const S = {
  lang: localStorage.getItem("pfd.lang") || "bn",
  settings: {},
  route: {},
  es: null,
  esKey: "",
  lastGroups: JSON.parse(localStorage.getItem("pfd.groups") || "{}"),
  busy: false,
  dirty: false,          // a form has unsaved input: live refresh waits
  doctor: null,
  views: {},             // registered project views (views.js)
};

// ---------------------------------------------------------------- helpers
function t(key, p) {
  let s = (I18N[S.lang] && I18N[S.lang][key]) ?? I18N.en[key] ?? key;
  if (p) for (const k in p) s = s.split("{" + k + "}").join(p[k]);
  return s;
}
function esc(s) {
  return String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}
const BN_DIGITS = "০১২৩৪৫৬৭৮৯";
function num(n) {
  const s = String(n ?? "");
  return S.lang === "bn" ? s.replace(/[0-9]/g, d => BN_DIGITS[+d]) : s;
}
function parseT(iso) {
  if (!iso) return null;
  const d = new Date(String(iso).replace(" ", "T"));
  return isNaN(d) ? null : d;
}
function hhmm(iso) {
  const d = parseT(iso);
  return d ? `${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}` : "";
}
function ago(iso) {
  const d = parseT(iso);
  if (!d) return "";
  const s = (Date.now() - d.getTime()) / 1000;
  if (s < 60) return t("just_now");
  if (s < 3600) return t("ago", { x: t("minutes", { n: num(Math.round(s / 60)) }) });
  if (s < 86400) return t("ago", { x: t("hours", { n: num(Math.round(s / 3600)) }) });
  if (s < 172800) return t("yesterday") + " " + num(hhmm(iso));
  return t("ago", { x: t("days", { n: num(Math.round(s / 86400)) }) });
}
function bnTime(d) {
  const h = d.getHours(), m = String(d.getMinutes()).padStart(2, "0");
  const part = h < 4 ? "রাত" : h < 6 ? "ভোর" : h < 12 ? "সকাল" : h < 15 ? "দুপুর" : h < 18 ? "বিকেল" : h < 20 ? "সন্ধ্যা" : "রাত";
  return `${part} ${num(((h + 11) % 12) + 1)}:${num(m)}`;
}
function clock(iso) {
  const d = parseT(iso);
  if (!d) return "";
  const today = new Date().toDateString() === d.toDateString();
  const loc = S.lang === "bn" ? "bn-BD" : "en-GB";
  const time = S.lang === "bn" ? bnTime(d) : d.toLocaleTimeString(loc, { hour: "numeric", minute: "2-digit" });
  return (today ? "" : d.toLocaleDateString(loc, { day: "numeric", month: "short" }) + " ") + time;
}
function dur(sec) {
  sec = Math.round(sec || 0);
  const h = Math.floor(sec / 3600), m = Math.round((sec % 3600) / 60);
  return h ? `${num(h)}${t("hour_short")} ${num(m)}${t("min_short")}` : `${num(m)}${t("min_short")}`;
}
function kfmt(n) {
  n = +n || 0;
  if (n >= 1e6) return (n / 1e6).toFixed(1) + "M";
  if (n >= 1e3) return Math.round(n / 1e3) + "k";
  return String(n);
}
function coClass(co) {
  return { Google: "g", OpenAI: "o", Anthropic: "a" }[co] || "o";
}
function coTag(co) {
  return co ? `<span class="co ${coClass(co)}">${esc(co)}</span>` : "";
}
function roleName(r) { return t("r_" + r); }
function md(text) {
  try { return marked.parse(text || "", { gfm: true, breaks: false }); } catch (e) { return `<pre>${esc(text)}</pre>`; }
}
function inlineMd(text) {
  try { return marked.parseInline(text || ""); } catch (e) { return esc(text); }
}
async function api(path, body) {
  const opt = body === undefined ? {} : { method: "POST", headers: { "Content-Type": "application/json", "X-PFD": "1" }, body: JSON.stringify(body) };
  const r = await fetch(path, opt);
  let data = null;
  try { data = await r.json(); } catch (e) { /* not json */ }
  if (!r.ok) throw new Error((data && data.error) || r.statusText);
  return data;
}
function toast(msg, kind) {
  const w = document.getElementById("toasts");
  const el = document.createElement("div");
  el.className = "toast " + (kind || "");
  el.textContent = msg;
  w.appendChild(el);
  setTimeout(() => el.remove(), kind === "err" ? 7000 : 3500);
}
const svgCheck = `<svg width="9" height="9" viewBox="0 0 9 9"><path d="M1.5 4.6l2 2 4-4.6" stroke="#fff" stroke-width="1.5" fill="none"/></svg>`;
const svgPlus = `<svg width="12" height="12" viewBox="0 0 12 12"><path d="M6 1v10M1 6h10" stroke="currentColor" stroke-width="1.6"/></svg>`;
const svgPause = `<svg width="10" height="11" viewBox="0 0 10 11"><rect x="1" y="1" width="2.6" height="9" fill="currentColor"/><rect x="6.4" y="1" width="2.6" height="9" fill="currentColor"/></svg>`;
const svgStop = `<svg width="10" height="10" viewBox="0 0 10 10"><rect x="1" y="1" width="8" height="8" fill="currentColor"/></svg>`;
const svgPlay = `<svg width="10" height="11" viewBox="0 0 10 11"><path d="M1.5 1v9l7.5-4.5z" fill="currentColor"/></svg>`;

function langSwitch() {
  return `<span class="lang"><a data-act="lang" data-l="bn" class="${S.lang === "bn" ? "cur" : ""}">বাংলা</a><span class="sep">|</span><a data-act="lang" data-l="en" class="${S.lang === "en" ? "cur" : ""}">EN</a></span>`;
}
function statusPill(st, phase) {
  if (!st) return "";
  const cls = { needs: "amber", running: "", stopped: "grey", done: "", new: "grey" }[st.group] || "grey";
  let label = t("s_" + st.code);
  if (st.group === "running" && st.code === "running" && phase) label = phase === "build" ? t("phase_build_running") : `${t("ph_" + phase)} · ${t("s_running")}`;
  if (st.code === "error") return `<span class="status red"><span class="dot red"></span>${esc(label)}</span>`;
  const dot = st.group === "running" ? `<span class="dot pulse"></span>` : st.group === "needs" ? `<span class="dot amber"></span>` : st.group === "done" ? `<span class="dot"></span>` : `<span class="dot faint"></span>`;
  return `<span class="status ${cls}">${dot}${esc(label)}</span>`;
}

// ---------------------------------------------------------------- actions (event delegation)
const ACT = {};
document.addEventListener("click", ev => {
  const el = ev.target.closest("[data-act]");
  if (!el || el.disabled) return;
  const fn = ACT[el.dataset.act];
  if (fn) { ev.preventDefault(); fn(el, ev); }
});
ACT.lang = el => {
  S.lang = el.dataset.l;
  localStorage.setItem("pfd.lang", S.lang);
  document.documentElement.lang = S.lang;
  api("/api/settings", { language: S.lang }).catch(() => {});
  render();
};
ACT.go = el => { location.hash = el.dataset.href; };

// ---------------------------------------------------------------- router + live updates
function parseRoute() {
  const parts = location.hash.replace(/^#\/?/, "").split("/").filter(Boolean).map(decodeURIComponent);
  if (!parts.length) return { name: "home" };
  if (parts[0] === "doctor") return { name: "doctor" };
  if (parts[0] === "new") return { name: "wizard", pid: parts[1] };
  if (parts[0] === "p") return { name: "project", pid: parts[1], view: parts[2] || "dashboard", rest: parts.slice(3).join("/") };
  return { name: "home" };
}
window.addEventListener("hashchange", () => { S.dirty = false; render(); });

function connectStream(pid) {
  const key = pid || "home";
  if (S.esKey === key && S.es) return;
  if (S.es) S.es.close();
  S.esKey = key;
  S.es = new EventSource("/api/stream" + (pid ? "?p=" + encodeURIComponent(pid) : ""));
  let timer = null;
  S.es.addEventListener("change", e => {
    clearTimeout(timer);
    timer = setTimeout(() => liveRefresh(JSON.parse(e.data || "[]")), 500);
  });
}
function liveRefresh(changed) {
  if (S.dirty || S.busy) return;
  const r = S.route;
  if (r.name === "home") return render(true);
  if (r.name === "project") {
    const v = S.views[r.view];
    if (v && v.live && v.live(changed) === false) return;
    return render(true);
  }
}

async function render(live) {
  const r = parseRoute();
  S.route = r;
  const app = document.getElementById("app");
  const scrollers = [...document.querySelectorAll("[data-keep-scroll]")].map(el => [el.dataset.keepScroll, el.scrollTop]);
  try {
    if (!live && !app.innerHTML) app.innerHTML = `<div class="empty" style="padding:40px">${t("loading")}</div>`;
    let html;
    if (r.name === "home") { connectStream(null); html = await viewHome(); }
    else if (r.name === "doctor") { connectStream(null); html = await viewDoctor(); }
    else if (r.name === "wizard") { connectStream(null); if (live) return; html = await viewWizard(r.pid); }
    else { connectStream(r.pid); html = await viewProject(r, live); }
    if (html == null) return;
    app.innerHTML = html;
    for (const [k, top] of scrollers) {
      const el = document.querySelector(`[data-keep-scroll="${k}"]`);
      if (el) el.scrollTop = top;
    }
    if (S.after) { const f = S.after; S.after = null; f(); }
  } catch (e) {
    console.error(e);
    if (!live) app.innerHTML = `<div class="page"><div class="callout red" style="margin:40px"><div><div class="k">Error</div><div class="t">${esc(e.message)}</div></div><div class="a"><a class="btn" href="#/">${t("all_projects")}</a></div></div></div>`;
  }
}

// ---------------------------------------------------------------- notifications
function notifyChanges(cards, partial) {
  const seen = S.lastGroups;
  const next = partial ? { ...seen } : {};
  for (const c of cards) {
    const g = c.status ? c.status.group + ":" + c.status.code : "";
    next[c.id] = g;
    if (seen[c.id] !== undefined && seen[c.id] !== g && S.settings.notify !== false && "Notification" in window && Notification.permission === "granted") {
      let msg = null;
      if (c.status.group === "needs") msg = c.status.code === "error" ? t("notif_error", { name: c.name }) : t("notif_needs", { name: c.name });
      else if (c.status.group === "done") msg = t("notif_done", { name: c.name });
      if (msg) {
        const n = new Notification("Product Factory", { body: msg + (c.status.code !== "error" ? " — " + t("s_" + c.status.code) : ""), tag: c.id });
        n.onclick = () => { window.focus(); location.hash = "#/p/" + c.id; };
      }
    }
  }
  S.lastGroups = next;
  localStorage.setItem("pfd.groups", JSON.stringify(next));
}

// ---------------------------------------------------------------- home
function topBar(extra) {
  const d = S.doctor;
  const doc = d ? `<a class="doctor" href="#/doctor"><span class="dot ${d.ok ? "" : "amber"}"></span>${d.ok ? t("doctor_ok", { tools: num(d.tools), models: num(d.models) }) : t("doctor_bad")}</a>` : "";
  return `<header class="top"><a class="wordmark" href="#/">Product Factory <span>${t("app_sub")}</span></a>
    <div class="right">${doc}${langSwitch()}${extra ?? `<a class="btn primary" data-act="new-project">${svgPlus}${t("new_project")}</a>`}</div></header>`;
}

ACT["new-project"] = async () => {
  const path = prompt(t("add_folder_prompt"), "~/workspace/");
  if (!path) return;
  try {
    const r = await api("/api/projects", { path, create: true });
    location.hash = r.kind === "project" ? "#/p/" + r.id : "#/new/" + r.id;
  } catch (e) { toast(t("failed", { e: e.message }), "err"); }
};
ACT.forget = async el => {
  await api(`/api/p/${el.dataset.pid}/forget`, {});
  render(true);
};
ACT.control = async el => {
  const action = el.dataset.action;
  if (action === "stop" && !confirm(t("confirm_stop"))) return;
  el.disabled = true;
  try {
    await api(`/api/p/${el.dataset.pid}/control`, { action, task: el.dataset.task, text: el.dataset.textFrom ? document.getElementById(el.dataset.textFrom).value : undefined });
    render(true);
  } catch (e) { toast(t("failed", { e: e.message }), "err"); el.disabled = false; }
};

function stepsMini(c) {
  const all = [...(c.pipeline?.idea_lab || []), ...(c.pipeline?.product_factory || [])];
  return `<div class="steps-mini">${all.map(s => `<i class="${s.status === "done" || s.status === "skipped" ? "" : s.status === "current" ? "cur" : "todo"}"></i>`).join("")}</div>`;
}

async function viewHome() {
  const data = await api("/api/home");
  S.settings = data.settings;
  S.doctor = data.doctor;
  if (data.settings.language && !localStorage.getItem("pfd.lang")) S.lang = data.settings.language;
  notifyChanges(data.projects);
  const groups = { needs: [], running: [], stopped: [], done: [], new: [] };
  for (const c of data.projects) (groups[c.status?.group] || groups.stopped).push(c);
  const now = new Date();
  const loc = S.lang === "bn" ? "bn-BD" : "en-GB";
  const dateLine = now.toLocaleDateString(loc, { weekday: "long", day: "numeric", month: "long" }) + " · " + clock(now.toISOString());
  const sub = [t("projects_count", { n: num(data.projects.length) })];
  if (groups.needs.length) sub.push(t("needs_count", { n: num(groups.needs.length) }));
  if (groups.running.length) sub.push(t("running_count", { n: num(groups.running.length) }));

  const sec = (key, cls, rows) => rows.length ? `<div class="hsec ${cls}"><h3 class="sec">${t("g_" + key)} <span class="n">${num(rows.length)}</span></h3>${rows.join("")}</div>` : "";
  const counts = c => c.counts && c.counts.total ? `<span>${t("tasks_n", { d: num(c.counts.done), t: num(c.counts.total) })}</span>` : "";
  const needRows = groups.needs.map(c => `<div class="prow"><div>
      <a class="name" href="#/p/${c.id}">${esc(c.name)}</a>
      <div class="line">${esc(t("s_" + c.status.code))}${c.status.message ? " · " + esc(c.status.message).slice(0, 160) : ""}</div>
      <div class="meta"><span>${ago(c.last_update)}</span><span>${t("phase_word", { p: t("ph_" + c.phase) })}</span>${counts(c)}<span>${esc((c.platforms || []).join(", "))}</span></div>
    </div><div class="acts"><a class="btn primary" href="#/p/${c.id}">${c.status.code === "checkpoint" ? t("see_and_ok") : t("open")}</a></div></div>`);
  const runRows = groups.running.map(c => {
    const pct = c.counts.total ? Math.round(100 * c.counts.done / c.counts.total) : 0;
    const cur = c.current_task && c.current_task !== "-" ? `<dt>${t("now")}</dt><dd><span class="tid">${esc(c.current_task)}</span> ${esc(c.current_title || "")}${c.stage && c.stage !== "-" ? ` <span class="muted">· ${t("st_" + c.stage)}</span>` : ""}</dd>` : "";
    const ag = c.agent ? `<dt>${roleName(c.agent.role)}</dt><dd>${esc(c.agent.model_name || "")} &nbsp;${coTag(c.agent.company)}</dd>` : "";
    return `<div class="runcard"><div>
        <div class="row-flex" style="align-items:baseline;gap:12px"><a class="serif name" style="font-size:21px;font-weight:600;color:var(--ink)" href="#/p/${c.id}">${esc(c.name)}</a>${statusPill(c.status, c.phase)}</div>
        ${stepsMini(c)}
        <dl class="facts">${cur}${ag}<dt>${t("stack")}</dt><dd>${esc((c.stack || [])[0] || "-")}${c.platforms?.length ? " · " + esc(c.platforms.join(", ")) : ""}</dd></dl>
      </div><div>
        ${c.counts.total ? `<div class="big-num">${num(c.counts.done)}<span>/${num(c.counts.total)} ${t("task_word")}</span></div><div class="bar" style="margin-top:12px"><i style="width:${pct}%"></i></div>` : `<div class="serif" style="font-size:20px;font-weight:600">${t("ph_" + c.phase)}</div>`}
        ${c.eta?.finish ? `<div style="font-size:13.5px;margin-top:10px;color:var(--ink-2)">${t("eta_finish")} <b style="color:var(--ink)">${clock(c.eta.finish)}</b></div>` : ""}
        <div style="margin-top:12px"><a class="btn sm" href="#/p/${c.id}">${t("open_dashboard")}</a></div>
      </div></div>`;
  });
  const stopRows = groups.stopped.map(c => `<div class="prow"><div>
      <a class="name" href="#/p/${c.id}">${esc(c.name)}</a>
      <div class="line">${t("stopped_at", { when: ago(c.status.since || c.last_update) })}${c.status.code === "interrupted" ? " (" + t("s_interrupted").replace(/^.*?\(/, "").replace(/\)$/, "") + ")" : ""}${c.current_task && c.current_task !== "-" ? ` · ${t("was_doing", { task: `<span class="tid">${esc(c.current_task)}</span>`, stage: t("st_" + c.stage) || "" })}` : ` · ${t("phase_word", { p: t("ph_" + c.phase) })}`}</div>
    </div><div class="acts">${counts(c) ? `<span class="muted" style="font-size:13px">${counts(c).replace(/<\/?span>/g, "")}</span>` : ""}<button class="btn outline" data-act="control" data-action="continue" data-pid="${c.id}">${t("continue")}</button></div></div>`);
  const doneRows = groups.done.map(c => `<div class="prow"><div style="display:flex;align-items:baseline;gap:14px;flex-wrap:wrap">
      <a class="name" href="#/p/${c.id}">${esc(c.name)}</a><div class="line" style="margin:0">${t("release_ready")} · ${num(c.counts.done)}/${num(c.counts.total)} · ${clock(c.last_update)}</div>
    </div><a style="font-size:13.5px;font-weight:500" href="#/p/${c.id}/release">${t("see_release")}</a></div>`);
  const newRows = groups.new.map(c => `<div class="prow"><div>
      <a class="name" href="#/new/${c.id}">${esc(c.name)}</a>
      <div class="line">${esc(t("s_" + c.status.code))}</div><div class="meta"><span class="mono">${esc(c.path)}</span></div>
    </div><div class="acts"><a class="muted" style="font-size:12.5px" data-act="forget" data-pid="${c.id}">${t("remove_from_list")}</a>${c.kind !== "missing" ? `<a class="btn sm" href="#/new/${c.id}">${t("open")}</a>` : ""}</div></div>`);

  // aside: today's numbers and recent activity across projects
  const feed = (data.projects || []).filter(c => c.last_update).sort((a, b) => String(b.last_update).localeCompare(String(a.last_update))).slice(0, 6)
    .map(c => `<li><span class="t">${esc(hhmm(c.last_update) || "")}</span><span><span class="p">${esc(c.name)}</span> · ${esc(t("s_" + (c.status?.code || "stopped")))}</span></li>`).join("");
  const port = location.port;
  const totals = data.projects.reduce((a, c) => { if (c.counts) { a.done += c.counts.done; a.blocked += c.counts.blocked; } return a; }, { done: 0, blocked: 0 });
  const tools = S.doctor ? "" : "";
  return `${topBar()}<div class="page"><div class="home-body"><div>
      <div class="greet"><div class="date">${esc(dateLine)}</div><h1>${t("all_projects")}</h1><p>${sub.join(" ")}</p></div>
      ${data.projects.length ? "" : `<div class="hsec"><div class="empty">${t("no_projects")}<br>${t("no_projects_hint")}</div></div>`}
      ${sec("needs", "needs", needRows)}${sec("running", "running", runRows)}${sec("stopped", "", stopRows)}${sec("done", "", doneRows)}${sec("new", "", newRows)}
    </div><aside class="aside">
      <div class="blk"><h4>${t("today")} <span>${t("across_projects")}</span></h4><div class="stats">
        <div><div class="v">${num(totals.done)}</div><div class="k">${t("stat_tasks_done")}</div></div>
        <div><div class="v">${num(totals.blocked)}</div><div class="k">${t("stat_blocked")}</div></div></div></div>
      ${feed ? `<div class="blk"><h4>${t("recent")} <span>${t("all_projects")}</span></h4><ul class="feed">${feed}</ul></div>` : ""}
      <div class="blk"><h4>${t("on_this_computer")} <span class="mono" style="font-size:11.5px">127.0.0.1:${esc(port)}</span></h4><ul class="tools">${Object.entries(data.doctor?.clis || {}).map(([k, ok]) => `<li><span class="mono">${k}</span><span class="muted">${ok ? "" : t("not_found")}</span><span class="${ok ? "check" : "faint"}">${ok ? "✓" : "–"}</span></li>`).join("")}
        ${data.doctor?.gh_user ? `<li><span class="mono">gh</span><span class="muted">${esc(data.doctor.gh_user)}</span><span class="check">✓</span></li>` : ""}</ul>
        <div class="note" style="margin-top:4px"><a href="#/doctor">${t("doctor_title")} →</a></div></div>
      <div class="blk"><h4>${t("from_terminal")}</h4><div class="cli"><span class="muted">$</span> cd ~/workspace/new-app<br><span class="muted">$</span> product-factory-dashboard .</div>
        <p class="note" style="margin-top:8px">${t("terminal_hint")}</p></div>
    </aside></div></div>${tools}`;
}

// ---------------------------------------------------------------- project shell
const NAV = ["dashboard", "research", "docs", "mockups", "tasks", "agents", "models", "release"];

async function viewProject(r, live) {
  const ov = await api(`/api/p/${r.pid}`);
  if (ov.kind !== "project") { location.hash = "#/new/" + r.pid; return null; }
  S.project = ov;
  notifyChanges([ov], true);
  if (!S.doctor) api("/api/home").then(d => { S.doctor = d.doctor; }).catch(() => {});
  const v = S.views[r.view] || S.views.dashboard;
  const body = await v.render(ov, r, live);
  if (body == null) return null;
  const c = ov.counts || {};
  const navCount = {
    research: ov.pipeline?.idea_lab?.filter(s => s.status === "done").length || "",
    tasks: c.total || "",
    agents: (ov.agents || []).filter(a => a.status === "running").length || "",
  };
  const needs = ov.status?.group === "needs";
  const nav = NAV.map(k => `<li class="${r.view === k ? "on" : ""}"><a href="#/p/${r.pid}/${k}">${t("nav_" + k)}<span class="c ${k === "dashboard" && needs ? "amber" : ""}">${k === "dashboard" && needs ? "●" : num(navCount[k] || "")}</span></a></li>`).join("");
  const crumbs = `<a href="#/">${t("all_projects")}</a><span class="s">/</span><a href="#/p/${r.pid}">${esc(ov.name)}</a><span class="s">/</span><span class="cur">${t("nav_" + (S.views[r.view] ? r.view : "dashboard"))}</span>`;
  const d = S.doctor;
  return `<div class="shell"><aside class="pnav">
      <a class="wm" href="#/">Product Factory <span>${t("app_sub")}</span></a>
      <a class="back" href="#/">← ${t("all_projects")}</a>
      <div class="proj"><div class="pn">${esc(ov.name)}</div><div class="ps">${statusPill(ov.status, ov.phase)}</div>
        ${c.total ? `<div class="ps" style="margin-top:4px">${t("tasks_n", { d: num(c.done), t: num(c.total) })}</div>` : ""}</div>
      <ul>${nav}</ul>
      <div class="foot"><a class="doctor" href="#/doctor"><span class="dot ${d && !d.ok ? "amber" : ""}"></span>${t("doctor_short_ok")}</a><br><span class="mono">127.0.0.1:${esc(location.port)}</span></div>
    </aside><div class="main">
      <div class="tbar"><div class="crumbs">${crumbs}</div><div class="right"><span class="doctor">${ov.last_update ? t("last_update", { t: num(hhmm(ov.last_update.replace(" ", "T"))) }) : ""}</span>${langSwitch()}</div></div>
      <div class="view" data-keep-scroll="view-${r.view}">${body}</div>
    </div></div>`;
}

// ---------------------------------------------------------------- project dashboard view
function track(steps, prefix, waiting) {
  return `<div class="track">${steps.map(s => {
    const cls = s.status === "current" ? (waiting ? "cur wait" : "cur") : s.status;
    return `<div class="st ${cls}"><div class="nd">${s.status === "done" ? svgCheck : ""}</div><div class="lb">${t(prefix + s.key)}</div>${s.sub ? `<div class="sub">${num(s.sub)}</div>` : ""}</div>`;
  }).join("")}</div>`;
}

function controls(ov) {
  const pid = ov.id;
  const eng = ov.engine || {};
  const st = ov.status || {};
  const running = eng.alive;
  const atCheckpoint = ov.phase === "checkpoint" && !ov.approved;
  const b = [];
  if (running) {
    b.push(`<button class="btn" data-act="control" data-action="pause" data-pid="${pid}" ${eng.pause_requested ? "disabled" : ""}>${svgPause}${t("pause")}</button>`);
    b.push(`<button class="btn danger" data-act="control" data-action="stop" data-pid="${pid}">${svgStop}${t("stop")}</button>`);
  } else if (st.code === "terminal") {
    b.push(`<button class="btn" disabled>${svgPlay}${t("continue")}</button>`);
  } else if (ov.phase !== "finished" && !atCheckpoint) {
    b.push(`<button class="btn primary" data-act="control" data-action="continue" data-pid="${pid}">${svgPlay}${t(ov.state && ov.phase === "intake" && !ov.engine?.updated ? "start" : "continue")}</button>`);
  }
  b.push(`<button class="btn ${atCheckpoint ? "primary" : ""}" ${atCheckpoint ? `data-act="control" data-action="approve" data-pid="${pid}"` : "disabled"}>${t("approve")}</button>`);
  return b.join("");
}

function banner(ov) {
  const st = ov.status || {};
  const eng = ov.engine || {};
  const pid = ov.id;
  if (ov.phase === "checkpoint" && !ov.approved) return checkpointPanel(ov);
  if (st.code === "error") return `<div class="callout red"><div><div class="k">${t("error_title")}</div><div class="t">${esc(eng.message || "")}</div><div class="d">${t("continue_hint")}</div></div>
      <div class="a"><button class="btn" data-act="control" data-action="dismiss-error" data-pid="${pid}">${t("dismiss")}</button><button class="btn primary" data-act="control" data-action="continue" data-pid="${pid}">${t("continue")}</button></div></div>`;
  if (st.code === "quota") return `<div class="callout"><div><div class="k">${t("quota_title")}</div><div class="t">${esc(eng.message || "")}</div><div class="d">${t("continue_hint")}</div></div>
      <div class="a"><button class="btn primary" data-act="control" data-action="continue" data-pid="${pid}">${t("continue")}</button></div></div>`;
  if (st.code === "research-feedback") return `<div class="callout"><div style="width:100%"><div class="k">${t("s_research-feedback")}</div><div class="d">${esc(eng.message || "")}</div>
      <textarea id="rf-text" style="width:100%;margin-top:8px;height:60px" placeholder="${esc(t("cp_change_ph"))}"></textarea></div>
      <div class="a"><a class="btn" href="#/p/${pid}/research">${t("nav_research")}</a><button class="btn primary" data-act="control" data-action="research-ok" data-pid="${pid}" data-text-from="rf-text">${t("continue")}</button></div></div>`;
  if (st.code === "queued") return `<div class="callout green"><div><div class="k">${t("queued_title")}</div><div class="d">${t("queued_hint")}</div></div><div></div></div>`;
  if (st.code === "terminal") return `<div class="callout green"><div><div class="k">${t("terminal_title")}</div><div class="d">${t("terminal_hint2")}</div></div><div></div></div>`;
  if (st.group === "stopped" && ov.phase !== "finished") {
    const ph = t("ph_" + ov.phase);
    const task = ov.current_task && ov.current_task !== "-" ? ` · ${ov.current_task} ${t("st_" + ov.stage) || ""}${ov.round ? " · " + t("rounds") + " " + num(ov.round) : ""}` : "";
    const mid = (ov.agents || []).filter(a => a.status === "interrupted").map(a => `${roleName(a.role)} (${a.model_name || a.model})`).join(", ");
    return `<div class="callout"><div><div class="k">${t("stopped_title")}</div>
        <div class="t">${esc(t("stopped_where", { phase: ph, task, when: ago(st.since || ov.last_update) }))}</div>
        ${mid ? `<div class="d">${esc(t("stopped_agents", { agents: mid }))}</div>` : ""}
        <div class="d">${t("continue_hint")}</div></div>
      <div class="a">${ov.current_task && ov.current_task !== "-" ? `<button class="btn" data-act="control" data-action="restart-task" data-task="${esc(ov.current_task)}" data-pid="${pid}">${t("restart_task")}</button>` : ""}
        <button class="btn primary" data-act="control" data-action="continue" data-pid="${pid}">${t("continue")}</button></div></div>`;
  }
  return "";
}

function checkpointPanel(ov) {
  const cp = ov.checkpoint || {};
  const pid = ov.id;
  const L = S.lang === "bn" ? "bn" : "en";
  const pick = v => (v && typeof v === "object" && !Array.isArray(v)) ? (v[L] ?? v.en ?? v.bn) : v;
  const list = a => (pick(a) || []).map(x => `<li>${inlineMd(x)}</li>`).join("");
  const shots = (cp.mockups || []).map(p => `<img src="/api/p/${pid}/file?path=${encodeURIComponent(p)}" data-act="zoom" data-src="/api/p/${pid}/file?path=${encodeURIComponent(p)}" loading="lazy">`).join("");
  const owner = cp.owner || (ov.summary?.repo || "").split("/")[0] || "GitHub";
  return `<div class="cp"><h2>${t("cp_title")}</h2>
    <div class="cols"><div>
      ${cp.bullets ? `<ul>${list(cp.bullets)}</ul>` : `<p class="note">${t("loading")}</p>`}
      ${cp.problems && pick(cp.problems)?.length ? `<h3 class="sec" style="margin-top:14px">${t("cp_problems")}</h3><ul>${list(cp.problems)}</ul>` : ""}
      ${cp.next ? `<h3 class="sec" style="margin-top:14px">${t("cp_next")}</h3><ul>${list(cp.next)}</ul>` : ""}
    </div><div>
      ${cp.stack ? `<h3 class="sec">${t("cp_stack")}</h3><ul>${list(cp.stack)}</ul>` : ""}
      ${cp.missing_tools && cp.missing_tools.length ? `<h3 class="sec" style="margin-top:12px">${t("cp_missing_tools")}</h3><ul>${cp.missing_tools.map(x => `<li class="warn-line">${esc(x)}</li>`).join("")}</ul>` : ""}
      ${cp.size ? `<h3 class="sec" style="margin-top:12px">${t("cp_size")}</h3><p style="font-size:14px">${inlineMd(pick(cp.size))}</p>` : ""}
      <h3 class="sec" style="margin-top:12px">${t("cp_docs")}</h3>
      <p style="font-size:14px"><a href="#/p/${pid}/docs/docs/product/PRD.md">PRD.md</a> · <a href="#/p/${pid}/docs/docs/product/DESIGN.md">DESIGN.md</a> · <a href="#/p/${pid}/docs/docs/product/STACK.md">STACK.md</a> · <a href="#/p/${pid}/mockups">${t("nav_mockups")}</a></p>
    </div></div>
    ${shots ? `<h3 class="sec" style="margin-top:14px">${t("cp_mockups")}</h3><div class="shots">${shots}</div>` : ""}
    <div class="actions"><textarea id="cp-change" placeholder="${esc(t("cp_change_ph"))}"></textarea>
      <div style="display:flex;flex-direction:column;gap:8px;align-items:stretch">
        <button class="btn primary" data-act="control" data-action="approve" data-pid="${pid}">${t("approve")}</button>
        <button class="btn" data-act="control" data-action="change" data-pid="${pid}" data-text-from="cp-change">${t("change_it")}</button></div></div>
    <p class="note" style="margin-top:8px">${esc(t("cp_approve_line", { owner }))}</p></div>`;
}

ACT.zoom = el => {
  const box = document.createElement("div");
  box.className = "lightbox";
  box.innerHTML = `<img src="${el.dataset.src}">`;
  box.onclick = () => box.remove();
  document.body.appendChild(box);
};

function summaryCard(ov) {
  const s = ov.summary || {};
  const pid = ov.id;
  const allP = ["android", "ios", "macos", "windows", "linux", "web", "api", "cli"];
  const shown = allP.filter(p => (s.platforms || []).includes(p) || ["android", "ios", "macos", "windows", "linux", "web"].includes(p));
  const plats = shown.map(p => (s.platforms || []).includes(p) ? `<span><span class="check">✓</span> ${t("p_" + p).replace(/ \(.*\)/, "")}</span>` : `<span class="no">${t("p_" + p).replace(/ \(.*\)/, "")}</span>`).join("");
  const rev = s.revenue || {};
  let revHtml = "";
  if (rev.model) {
    const plans = ["monthly", "yearly", "lifetime"].filter(k => rev[k]).map(k => t("sub_" + k) + (rev[k + "_price"] ? " " + esc(rev[k + "_price"]) : ""));
    revHtml = `<b>${t("rev_" + rev.model)}</b>${plans.length ? "<br>" + plans.join(" · ") : ""}`;
  } else if (rev.text) revHtml = esc(rev.text);
  const plan = s.plan || {};
  const cos = {};
  const cat = S.catalogById || {};
  for (const r of Object.values(plan.roles || {})) {
    const co = (cat[r.model] || {}).company || guessCompany(r.model);
    cos[co] = (cos[co] || 0) + 1;
  }
  const planHtml = Object.keys(cos).length ? Object.entries(cos).map(([co, n]) => `<span class="co ${coClass(co)}">${esc(co)} ${num(n)}</span>`).join(" ") : `<span class="muted">-</span>`;
  const editLink = k => `<a href="#" data-act="edit-summary" data-k="${k}">${t("edit")}</a>`;
  return `<h3 class="sec">${t("summary")}</h3><div class="dl">
    <div><div class="k">${t("platforms")}${editLink("platforms")}</div><div class="plats">${plats}</div></div>
    <div><div class="k">${t("revenue")}${editLink("revenue")}</div><div class="v">${revHtml || "-"}</div></div>
    <div><div class="k">${t("stack")}<a href="#/p/${pid}/docs/docs/product/STACK.md">${t("open")}</a></div><div class="v">${(s.stack || []).map(esc).join("<br>") || esc(s.stack_wish || "-")}</div></div>
    <div><div class="k">${t("languages")}${editLink("languages")}</div><div class="v">${esc((s.languages || []).join(", ") || "-")}</div></div>
    ${s.data ? `<div><div class="k">${t("data_where")}</div><div class="v">${esc(s.data === "server" ? t("data_server") : s.data === "device" ? t("data_device") : String(s.data).slice(0, 140))}</div></div>` : ""}
    <div><div class="k">${t("model_plan")}<a href="#/p/${pid}/models">${t("edit")}</a></div><div class="v" style="display:flex;gap:6px;flex-wrap:wrap;margin-top:5px">${planHtml}</div></div>
  </div>`;
}
function guessCompany(id) {
  id = String(id || "");
  return id.startsWith("claude") ? "Anthropic" : id.startsWith("gpt") ? "OpenAI" : id.startsWith("gemini") ? "Google" : "?";
}

ACT["edit-summary"] = async el => {
  const k = el.dataset.k;
  const ov = S.project;
  const s = ov.summary || {};
  let body = null;
  if (k === "platforms") {
    const v = prompt(t("platforms") + " (android, ios, macos, windows, linux, web, api, cli)", (s.platforms || []).join(", "));
    if (v == null) return;
    body = { platforms: v.split(/[\s,]+/).map(x => x.trim().toLowerCase()).filter(Boolean) };
  } else if (k === "languages") {
    const v = prompt(t("languages") + " (bn, en, ar…)", (s.languages || []).join(", "));
    if (v == null) return;
    body = { languages: v.split(/[\s,]+/).filter(Boolean) };
  } else if (k === "revenue") {
    const v = prompt(t("revenue") + " (subscription | paid | ads | free)", s.revenue?.model || "subscription");
    if (v == null) return;
    body = { revenue: { ...(s.revenue || {}), model: v.trim() } };
  }
  if (!body) return;
  try { await api(`/api/p/${ov.id}/summary`, body); toast(t("saved")); render(true); }
  catch (e) { toast(t("failed", { e: e.message }), "err"); }
};

function agentCards(ov) {
  const running = (ov.agents || []).filter(a => a.status === "running");
  if (!running.length) return `<div class="empty">${t("no_agents")}</div>`;
  return running.map(a => {
    const mins = Math.max(0, Math.round((Date.now() - (parseT(a.started)?.getTime() || Date.now())) / 60000));
    return `<div class="agent"><div class="h"><span class="role">${roleName(a.role)}</span><span class="model">${esc(a.model_name || a.model || "")}</span>${coTag(a.company)}
        <span class="tm"><span class="dot pulse"></span>${t("running_for", { m: num(mins) })}</span></div>
      <div class="task">${a.task ? `<span class="tid">${esc(a.task)}</span>` : ""}${esc(a.title || a.what || "")}</div>
      ${a.last ? `<div class="term"><span class="muted">${t("last_cmd")}</span>  ${esc(a.last)}</div>` : ""}
      <div style="margin-top:6px"><a href="#/p/${ov.id}/agents/${encodeURIComponent(a.key)}" style="font-size:12.5px">${t("live_log")} →</a></div></div>`;
  }).join("");
}

function progressBlock(ov) {
  const c = ov.counts || {};
  if (!c.total) return `<h3 class="sec">${t("progress")}</h3><div class="empty">${t("ph_" + ov.phase)}</div>`;
  const pct = k => (100 * (c[k] || 0) / c.total) + "%";
  return `<h3 class="sec">${t("progress")}</h3>
    <div class="nums"><div><div class="v">${num(c.done)}</div><div class="k">${t("done")}</div></div>
      <div><div class="v">${num(c["in-progress"])}</div><div class="k">${t("in_progress")}</div></div>
      <div><div class="v">${num(c.todo)}</div><div class="k">${t("left")}</div></div>
      <div><div class="v ${c.blocked ? "" : "zero"}">${num(c.blocked)}</div><div class="k">${t("blocked")}</div></div></div>
    <div class="stackbar"><i style="width:${pct("done")};background:var(--accent)"></i><i style="width:${pct("in-progress")};background:var(--amber-dot)"></i><i style="width:${pct("blocked")};background:var(--red)"></i></div>
    <div class="eta">${ov.eta?.avg_min ? `<span>${t("avg_per_task", { m: num(ov.eta.avg_min) })}</span>` : "<span></span>"}${ov.eta?.finish ? `<span>${t("eta_finish")} <b class="serif" style="font-size:15px">${clock(ov.eta.finish)}</b></span>` : ""}</div>`;
}

function logList(lines, limit) {
  if (!lines || !lines.length) return `<div class="empty">-</div>`;
  return `<ul class="log">${lines.slice(0, limit || 8).map(l => `<li class="${esc(l.level || "")}"><span class="t">${esc(hhmm(l.t))}</span><span>${inlineMd(S.lang === "bn" && l.text_bn ? l.text_bn : l.text)}</span></li>`).join("")}</ul>`;
}

function usageBars(ov) {
  const roles = ov.usage?.roles || {};
  const rows = Object.entries(roles).sort((a, b) => b[1].seconds - a[1].seconds);
  if (!rows.length) return `<div class="empty">${t("no_usage")}</div>`;
  const maxT = Math.max(1, ...rows.map(r => r[1].tokens));
  const maxS = Math.max(1, ...rows.map(r => r[1].seconds));
  return rows.map(([r, u]) => `<div class="hb"><span>${roleName(r)}</span><span class="tr"><i style="width:${(100 * u.tokens / maxT).toFixed(1)}%"></i><b style="width:${(100 * u.seconds / maxS).toFixed(1)}%"></b></span><span class="n">${kfmt(u.tokens)} · ${dur(u.seconds)}</span></div>`).join("") +
    `<div class="legend"><span><i style="background:var(--accent)"></i>${t("tokens")}</span><span><i style="background:var(--faint)"></i>${t("time")}</span></div>`;
}

S.views.dashboard = {
  live: () => true,
  async render(ov) {
    const pid = ov.id;
    if (!S.catalogById) api("/api/models/catalog").then(c => { S.catalogById = Object.fromEntries(c.catalog.models.map(m => [m.id, m])); }).catch(() => {});
    const il = ov.pipeline?.idea_lab || [];
    const pf = ov.pipeline?.product_factory || [];
    const ilDone = il.every(s => s.status === "done" || s.status === "skipped");
    const ilSkipped = il.every(s => s.status === "skipped");
    const waiting = ov.status?.group === "needs";
    const pfIdx = pf.findIndex(s => s.status === "current");
    const running = (ov.agents || []).filter(a => a.status === "running");
    return `<div class="phead"><div><h1>${esc(ov.name)} ${statusPill(ov.status, ov.phase)}</h1><div class="path">${esc(ov.path.replace(/^\/Users\/[^/]+/, "~"))}</div></div>
        <div class="ctl">${controls(ov)}</div></div>
      ${banner(ov)}
      <div class="pipe">
        <div class="pg"><div class="gl">Idea Lab <span>${ilSkipped ? t("skipped_old") : ilDone ? t("done") : ""}</span></div>${track(il, "il_", waiting && ov.phase === "research")}</div>
        <div class="pg"><div class="gl">Product Factory <span>${pfIdx >= 0 ? t("step_of", { i: num(pfIdx + 1), n: num(pf.length) }) : ""}</span></div>${track(pf, "ph_", waiting)}</div>
      </div>
      <div class="dash">
        <section>${summaryCard(ov)}</section>
        <section><h3 class="sec">${t("running_now")} <span class="n">${t("agents_n", { n: num(running.length) })}</span></h3>${agentCards(ov)}
          <div style="margin-top:22px;padding-top:16px;border-top:1px solid var(--rule)"><h3 class="sec">${t("tokens_time_by_role")} <span class="n">${t("this_project")}</span></h3>${usageBars(ov)}</div></section>
        <section>${progressBlock(ov)}
          <h3 class="sec" style="margin-top:22px">${t("orch_log")}<a class="r" href="#/p/${pid}/agents">${t("open")}</a></h3>${logList(ov.log, 8)}
          ${ov.next?.length ? `<h3 class="sec" style="margin-top:18px">${t("up_next")} <span class="n">${num(ov.counts.todo)} ${t("task_word")}</span></h3>
            <ul class="log next">${ov.next.map(n => `<li><span class="t tid">${esc(n.id)}</span><span>${esc(n.title)}${n.size ? `<span class="sz">${esc(n.size)}</span>` : ""}</span></li>`).join("")}</ul>` : ""}
        </section></div>`;
  },
};

// ---------------------------------------------------------------- boot
(async function boot() {
  document.documentElement.lang = S.lang;
  try { const s = await api("/api/settings"); S.settings = s; if (!localStorage.getItem("pfd.lang") && s.language) S.lang = s.language; } catch (e) { /* first run */ }
  await loadViews();
  render();
})();

function loadViews() {
  return new Promise(res => {
    const sc = document.createElement("script");
    sc.src = "/static/views.js";
    sc.onload = res;
    sc.onerror = res;
    document.body.appendChild(sc);
  });
}
