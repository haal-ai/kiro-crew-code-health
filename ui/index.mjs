// Code Health — dashboard page.
//
// HOST CONTRACT: the dashboard imports this module and renders its DEFAULT
// EXPORT as a React component. The component owns one <div> and runs the
// imperative `mount` builder into it. Colours come from the dashboard's own
// theme variables, so the page follows light and dark mode.
import { useRef, useEffect } from "react";
import { jsx as _jsx } from "react/jsx-runtime";

const API = "/api/apps/code-health";

const CSS = `
.ch { color: var(--text); font-family: var(--font-body, inherit); padding: 20px 24px 60px; max-width: 1150px; }
.ch h1 { font-size: 20px; margin: 0 0 4px; color: var(--text-strong); }
.ch h2 { font-size: 15px; margin: 0 0 10px; color: var(--text-strong); }
.ch .sub { color: var(--muted); margin: 0 0 18px; font-size: 13px; }
.ch .card { background: var(--card); color: var(--card-fg, var(--text)); border: 1px solid var(--border); border-radius: var(--radius-lg, 10px); padding: 16px; margin-bottom: 16px; }
.ch label { display: block; font-size: 12px; color: var(--muted); margin: 8px 0 3px; }
.ch input[type=text], .ch input[type=number], .ch textarea, .ch select { width: 100%; box-sizing: border-box; background: var(--bg); color: var(--text); border: 1px solid var(--border); border-radius: var(--radius-sm, 6px); padding: 6px 8px; font: inherit; font-size: 13px; transition: border-color .12s; }
.ch input[type=text]:focus, .ch input[type=number]:focus, .ch textarea:focus, .ch select:focus { border-color: var(--accent); outline: none; }
.ch textarea { font-family: var(--mono, monospace); min-height: 44px; }
.ch .grid2 { display: grid; grid-template-columns: 1fr 1fr; gap: 0 16px; }
.ch .row { display: flex; gap: 8px; align-items: center; flex-wrap: wrap; margin-top: 12px; }
.ch button { background: var(--accent); color: var(--accent-fg, #fff); border: 0; border-radius: var(--radius-sm, 6px); padding: 7px 14px; font: inherit; font-size: 13px; cursor: pointer; transition: background .12s, border-color .12s, color .12s; }
.ch button:hover:not(:disabled) { background: var(--accent-hover, var(--accent)); }
.ch button.secondary { background: var(--bg-elevated, var(--bg)); color: var(--text); border: 1px solid var(--border); }
.ch button.secondary:hover:not(:disabled) { background: var(--bg-hover, var(--bg-elevated, var(--bg))); border-color: var(--border-hover, var(--accent)); }
.ch button.danger { background: var(--danger); color: var(--danger-fg, #fff); }
.ch button.danger:hover:not(:disabled) { background: var(--danger); filter: brightness(1.08); }
.ch button:disabled { opacity: .45; cursor: default; }
.ch .muted { color: var(--muted); font-size: 12px; }
.ch .err { color: var(--danger); font-size: 13px; white-space: pre-wrap; }
.ch .ok { color: var(--ok); }
.ch table { width: 100%; border-collapse: collapse; font-size: 13px; }
.ch th, .ch td { text-align: left; padding: 6px 8px; border-bottom: 1px solid var(--border); vertical-align: top; }
.ch th { color: var(--muted); font-weight: 500; font-size: 12px; }
.ch .num { font-variant-numeric: tabular-nums; white-space: nowrap; }
.ch .badge { display: inline-block; padding: 1px 8px; border-radius: 999px; font-size: 11px; border: 1px solid var(--border); }
.ch .badge.kept { background: var(--ok-subtle, transparent); color: var(--ok); border-color: var(--ok); }
.ch .badge.rejected { background: var(--danger-subtle, transparent); color: var(--danger); border-color: var(--danger); }
.ch .badge.running { color: var(--accent); border-color: var(--accent); }
.ch .metrics label.check { display: inline-flex; gap: 6px; align-items: center; margin: 4px 16px 4px 0; color: var(--text); font-size: 13px; }
.ch .log { font-family: var(--mono, monospace); font-size: 12px; background: var(--bg); border: 1px solid var(--border); border-radius: var(--radius-sm, 6px); padding: 8px; max-height: 220px; overflow: auto; white-space: pre-wrap; }
.ch pre.diff { font-family: var(--mono, monospace); font-size: 12px; background: var(--bg); border: 1px solid var(--border); border-radius: var(--radius-sm, 6px); padding: 8px; overflow: auto; max-height: 420px; margin: 8px 0 0; }
.ch pre.diff .a { background: var(--diff-add, transparent); color: var(--diff-add-text, var(--ok)); display: block; }
.ch pre.diff .d { background: var(--diff-del, transparent); color: var(--diff-del-text, var(--danger)); display: block; }
.ch pre.diff .h { color: var(--diff-hunk-text, var(--muted)); display: block; }
.ch details summary { cursor: pointer; }
.ch .files li { margin: 2px 0; }
`;

function el(tag, attrs = {}, ...kids) {
  const n = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (k === "class") n.className = v;
    else if (k === "text") n.textContent = v;
    else if (k.startsWith("on") && typeof v === "function") n.addEventListener(k.slice(2), v);
    else if (v === true) n.setAttribute(k, "");
    else if (v !== null && v !== undefined && v !== false) n.setAttribute(k, String(v));
  }
  for (const kid of kids.flat()) {
    if (kid == null || kid === false) continue;
    n.appendChild(typeof kid === "string" || typeof kid === "number" ? document.createTextNode(String(kid)) : kid);
  }
  return n;
}

async function api(path, opts = {}) {
  const init = { credentials: "same-origin", ...opts };
  if (opts.body !== undefined) {
    init.method = init.method || "POST";
    init.headers = { "Content-Type": "application/json" };
    init.body = JSON.stringify(opts.body);
  }
  const r = await fetch(API + path, init);
  const isJson = (r.headers.get("content-type") || "").includes("application/json");
  const data = isJson ? await r.json().catch(() => null) : null;
  if (data === null || typeof data !== "object") {
    throw new Error(`The Code Health server did not answer ${path} (HTTP ${r.status}). ` +
      "If the app was just enabled or updated, turn it off and on in Apps → Library, or restart the gateway.");
  }
  if (!r.ok && r.status !== 202) {
    const e = new Error(data.error || (data.errors || []).join("; ") || ("request failed: " + r.status));
    e.data = data;
    throw e;
  }
  return data;
}

const fmt = (v) => (typeof v === "number" ? (Math.abs(v) >= 100 ? v.toFixed(0) : v.toFixed(1)) : String(v ?? ""));
const signed = (v) => (typeof v === "number" ? (v > 0 ? "+" : "") + fmt(v) : "");
const csv = (s) => s.split(",").map((x) => x.trim()).filter(Boolean);
const when = (t) => (t ? new Date(t * 1000).toLocaleString() : "");

function diffView(text) {
  const pre = el("pre", { class: "diff" });
  for (const line of (text || "(no diff)").split("\n")) {
    const cls = line.startsWith("+") && !line.startsWith("+++") ? "a"
      : line.startsWith("-") && !line.startsWith("---") ? "d"
      : line.startsWith("@@") || line.startsWith("diff ") ? "h" : "";
    pre.appendChild(cls ? el("span", { class: cls, text: line }) : document.createTextNode(line + "\n"));
  }
  return pre;
}

function mount(root) {
  root.appendChild(el("style", { text: CSS }));
  const page = el("div", { class: "ch" });
  root.appendChild(page);

  const state = { config: null, metrics: [], timer: null, alive: true, shownJob: null };

  // ── layout ──────────────────────────────────────────────────────────────
  page.append(
    el("h1", { text: "Code Health" }),
    el("p", { class: "sub", text: "Measure a local Python repository, then let an AI improve one metric at a time. A change is kept only if the tests pass, the metric really improves, and no other metric gets worse. Kept changes are commits on a separate code-health/… branch; your checkout is never changed." }),
  );
  const setupCard = el("div", { class: "card" });
  const measureCard = el("div", { class: "card" });
  const runCard = el("div", { class: "card" });
  const resultsCard = el("div", { class: "card" });
  const historyCard = el("div", { class: "card" });
  page.append(setupCard, measureCard, runCard, resultsCard, historyCard);

  // ── setup ───────────────────────────────────────────────────────────────
  const f = {
    repo: el("input", { type: "text", placeholder: "/absolute/path/to/repo" }),
    source: el("input", { type: "text", placeholder: "src/mypkg" }),
    tests: el("input", { type: "text", placeholder: "tests" }),
    cmd: el("input", { type: "text" }),
    python: el("input", { type: "text" }),
    env: el("textarea", { placeholder: "PYTHONPATH=src" }),
    model: el("input", { type: "text", placeholder: "empty = agent default" }),
    attempts: el("input", { type: "number", min: "1", max: "5" }),
    tolerance: el("input", { type: "number", min: "0", max: "10", step: "0.5" }),
    giveUp: el("input", { type: "number", min: "0", max: "50" }),
  };
  const metricBoxes = el("div", { class: "metrics" });
  const setupMsg = el("div");
  const saveBtn = el("button", { text: "Save settings", onclick: saveConfig });
  setupCard.append(
    el("h2", { text: "1. Repository" }),
    el("label", { text: "Repository (absolute path to a local git repo)" }), f.repo,
    el("div", { class: "grid2" },
      el("div", {}, el("label", { text: "Source folders (comma separated, inside the repo)" }), f.source),
      el("div", {}, el("label", { text: "Test folders (coverage writes new tests here)" }), f.tests)),
    el("div", { class: "grid2" },
      el("div", {}, el("label", { text: "Test command (a leading 'python' uses the Python below)" }), f.cmd),
      el("div", {}, el("label", { text: "Python that runs the tests" }), f.python)),
    el("div", { class: "grid2" },
      el("div", {}, el("label", { text: "Extra environment for tests, one KEY=VALUE per line (relative paths resolve in the worktree)" }), f.env),
      el("div", {}, el("label", { text: "Model for the AI editor" }), f.model,
        el("label", { text: "AI tries per cycle (a retry is told why the last try was refused)" }), f.attempts,
        el("label", { text: "Guard tolerance: % of a guard metric's start value it may worsen per cycle (at least its floor)" }), f.tolerance,
        el("label", { text: "Stop a run after this many rejected cycles in a row (0 = never)" }), f.giveUp)),
    el("label", { text: "Metrics to measure (the ones not being improved act as guards)" }), metricBoxes,
    el("div", { class: "row" }, saveBtn), setupMsg,
  );

  function fillConfig(cfg) {
    state.config = cfg;
    f.repo.value = cfg.repo || "";
    f.source.value = (cfg.source_dirs || []).join(", ");
    f.tests.value = (cfg.test_dirs || []).join(", ");
    f.cmd.value = cfg.test_cmd || "";
    f.python.value = cfg.python || "";
    f.env.value = Object.entries(cfg.env || {}).map(([k, v]) => `${k}=${v}`).join("\n");
    f.model.value = cfg.model || "";
    f.attempts.value = String(cfg.attempts || 2);
    f.tolerance.value = String(cfg.guard_tolerance_pct ?? 1);
    f.giveUp.value = String(cfg.max_rejected_in_a_row ?? 3);
    renderMetricBoxes();
  }

  function renderMetricBoxes() {
    metricBoxes.innerHTML = "";
    const on = new Set((state.config && state.config.metrics) || []);
    for (const m of state.metrics) {
      const box = el("input", { type: "checkbox", "data-id": m.id, checked: on.has(m.id), disabled: !m.available });
      metricBoxes.append(el("label", { class: "check", title: m.description + (m.why ? "\n\nUnavailable: " + m.why : "") },
        box, `${m.label} (${m.unit})${m.slow ? " — runs tests" : ""}${m.available ? "" : " — unavailable"}`));
    }
    const unavailable = state.metrics.filter((m) => !m.available);
    if (unavailable.length) {
      metricBoxes.append(el("div", { class: "muted" }, ...unavailable.map((m) => el("div", { text: `${m.label}: ${m.why}` }))));
    }
    renderRunMetricSelect();
  }

  async function saveConfig() {
    const env = {};
    for (const line of f.env.value.split("\n")) {
      const i = line.indexOf("=");
      if (i > 0) env[line.slice(0, i).trim()] = line.slice(i + 1).trim();
    }
    const metrics = [...metricBoxes.querySelectorAll("input[type=checkbox]")].filter((b) => b.checked).map((b) => b.dataset.id);
    const body = { repo: f.repo.value.trim(), source_dirs: csv(f.source.value), test_dirs: csv(f.tests.value), test_cmd: f.cmd.value.trim(), python: f.python.value.trim(), env, model: f.model.value.trim(), attempts: Math.max(1, Math.min(5, Number(f.attempts.value) || 2)), guard_tolerance_pct: Math.max(0, Math.min(10, Number(f.tolerance.value) || 0)), max_rejected_in_a_row: Math.max(0, Math.min(50, Math.trunc(Number(f.giveUp.value) || 0))), metrics };
    setupMsg.innerHTML = "";
    try {
      const r = await api("/settings", { body });
      fillConfig(r.config);
      showProblems(r.problems, "Saved.");
    } catch (e) {
      setupMsg.append(el("div", { class: "err", text: e.message }));
    }
  }

  function showProblems(problems, okText) {
    setupMsg.innerHTML = "";
    if (problems && problems.length) setupMsg.append(el("div", { class: "err", text: problems.join("\n") }));
    else if (okText) setupMsg.append(el("div", { class: "muted ok", text: okText }));
  }

  // ── measure ─────────────────────────────────────────────────────────────
  const measureBtn = el("button", { text: "Measure HEAD", onclick: () => startJob("/measure", {}) });
  const measureOut = el("div");
  measureCard.append(
    el("h2", { text: "2. Measure" }),
    el("div", { class: "muted", text: "Measures the last commit (HEAD) in a temporary worktree. Uncommitted changes are not included." }),
    el("div", { class: "row" }, measureBtn), measureOut,
  );

  function renderMeasurements(target, data, previous) {
    target.innerHTML = "";
    const ids = Object.keys(data || {});
    if (!ids.length) return;
    const byId = Object.fromEntries(state.metrics.map((m) => [m.id, m]));
    const table = el("table", {}, el("tr", {}, el("th", { text: "Metric" }), el("th", { text: "Value" }), el("th", { text: previous ? "Change" : "" }), el("th", { text: "Summary" }), el("th", { text: "Worst files" })));
    for (const id of ids) {
      const m = data[id];
      const meta = byId[id] || { label: id, unit: "" };
      const sum = Object.entries(m.summary || {}).filter(([k]) => k !== "limits").map(([k, v]) => `${k.replace(/_/g, " ")}: ${v}`).join(" · ");
      const files = el("details", {}, el("summary", { text: `${(m.top || []).length} files` }),
        el("ul", { class: "files" }, ...(m.top || []).map((t) => el("li", {}, el("code", { text: t.path }), ` ${fmt(t.value)} — ${t.detail}`))));
      const delta = previous && previous[id] ? m.value - previous[id].value : null;
      table.append(el("tr", {},
        el("td", { text: meta.label }),
        el("td", { class: "num", text: m.ok ? `${fmt(m.value)} ${meta.unit}` : "error" }),
        el("td", { class: "num " + (delta < 0 ? "ok" : ""), text: delta ? signed(delta) : "" }),
        el("td", { class: "muted", text: m.ok ? sum : m.error }),
        el("td", {}, files)));
    }
    target.append(table);
  }

  // ── run ─────────────────────────────────────────────────────────────────
  const runMetric = el("select");
  const runCycles = el("input", { type: "number", value: "3", min: "1", max: "50" });
  const runBtn = el("button", { text: "Start improving", onclick: () => startJob("/run", { metric: runMetric.value, cycles: Number(runCycles.value) || 3 }) });
  const stopBtn = el("button", { class: "danger", text: "Stop", onclick: async () => { await api("/stop", { body: {} }).catch(() => {}); poll(); } });
  const runStatus = el("div");
  const runLog = el("div", { class: "log" });
  runCard.append(
    el("h2", { text: "3. Improve" }),
    el("div", { class: "grid2" },
      el("div", {}, el("label", { text: "Metric to improve" }), runMetric),
      el("div", {}, el("label", { text: "Cycles (one file per cycle)" }), runCycles)),
    el("div", { class: "row" }, runBtn, stopBtn), runStatus, el("label", { text: "Activity" }), runLog,
  );

  function renderRunMetricSelect() {
    const keep = runMetric.value;
    runMetric.innerHTML = "";
    for (const m of state.metrics.filter((x) => x.available)) runMetric.append(el("option", { value: m.id, text: `${m.label} (${m.unit})` }));
    if (keep) runMetric.value = keep;
  }

  async function startJob(path, body) {
    try {
      await saveConfigQuiet();
      await api(path, { body });
      poll();
    } catch (e) {
      runStatus.innerHTML = "";
      runStatus.append(el("div", { class: "err", text: e.message }));
    }
  }

  async function saveConfigQuiet() {
    // Starting a job always uses what is on screen.
    await saveConfig();
  }

  // ── results ─────────────────────────────────────────────────────────────
  const resultsOut = el("div");
  resultsCard.append(el("h2", { text: "Results" }), resultsOut);

  function renderJob(job) {
    // status line
    runStatus.innerHTML = "";
    if (job) {
      const cal = job.calibration;
      runStatus.append(el("div", { class: "row" },
        el("span", { class: "badge " + (job.status === "running" ? "running" : job.status === "error" ? "rejected" : "kept"), text: job.status }),
        el("span", { text: `${job.kind === "run" ? "Improving " + job.metric : "Measuring"} — ${job.step || "finished " + when(job.finished)}` }),
        job.kind === "run" ? el("span", { class: "muted", text: `kept ${job.kept} · rejected ${job.rejected}` }) : null,
        job.branch ? el("span", { class: "muted" }, "branch ", el("code", { text: job.branch })) : null),
        cal ? el("div", { class: "muted", text: `Calibration: canary moved the score by ${signed(cal.canary_delta)} (needs ${cal.floor}) — ${cal.passed ? "passed" : "FAILED"}` }) : null,
        job.error ? el("div", { class: "err", text: job.error }) : null);
      runLog.textContent = (job.activity || []).slice(-40).map((a) => `${new Date(a.t * 1000).toLocaleTimeString()}  ${a.msg}`).join("\n");
      runLog.scrollTop = runLog.scrollHeight;
    }
    if (job && job.kind === "measure") renderMeasurements(measureOut, job.baseline);
    if (job && job.kind === "run") renderResults(job);
  }

  function renderResults(job) {
    resultsOut.innerHTML = "";
    resultsOut.append(el("div", { class: "muted", text: `Run ${job.id} — started ${when(job.started)}` }));
    if (Object.keys(job.current || {}).length) {
      const box = el("div");
      renderMeasurements(box, job.current, job.baseline);
      resultsOut.append(el("label", { text: "Metrics now vs. start of run" }), box);
    }
    const rows = job.results || [];
    if (!rows.length) { resultsOut.append(el("div", { class: "muted", text: "No cycles yet." })); return; }
    const table = el("table", {}, el("tr", {}, el("th", { text: "#" }), el("th", { text: "Outcome" }), el("th", { text: "File" }), el("th", { text: "Change" }), el("th", { text: "Why / what" })));
    for (const r of rows) {
      const guards = Object.entries(r.guards || {}).map(([k, v]) => `${k} ${signed(v)}`).join(", ");
      const why = el("td", {},
        r.reason ? el("div", { class: "err", text: r.reason.slice(0, 600) }) : null,
        r.summary ? el("div", { class: "muted", text: r.summary }) : null,
        guards ? el("div", { class: "muted", text: "guards: " + guards }) : null,
        el("details", { ontoggle: (ev) => loadDiff(ev.target, job.id, r.cycle) }, el("summary", { text: "Show diff" })));
      table.append(el("tr", {},
        el("td", { class: "num", text: r.cycle }),
        el("td", {}, el("span", { class: "badge " + r.outcome, text: r.outcome }),
          r.attempts > 1 ? el("div", { class: "muted", text: `${r.attempts} tries` }) : null),
        el("td", {}, el("code", { text: r.file })),
        el("td", { class: "num", text: r.delta == null ? "" : signed(r.delta) }),
        why));
    }
    resultsOut.append(table);
  }

  async function loadDiff(details, jobId, cycle) {
    if (!details.open || details.dataset.loaded) return;
    details.dataset.loaded = "1";
    try {
      const { job } = await api(`/jobs/${encodeURIComponent(jobId)}`);
      const r = (job.results || []).find((x) => x.cycle === cycle);
      details.append(diffView(r ? r.diff : ""));
    } catch (e) {
      details.append(el("div", { class: "err", text: e.message }));
    }
  }

  // ── history ─────────────────────────────────────────────────────────────
  const historyOut = el("div");
  historyCard.append(el("h2", { text: "History" }), historyOut);

  async function loadHistory() {
    try {
      const [{ jobs }, { branches }] = await Promise.all([api("/jobs"), api("/branches")]);
      historyOut.innerHTML = "";
      if (branches && branches.length) {
        historyOut.append(el("div", { class: "muted", text: "Run branches in the repo (review and merge them yourself, or delete them):" }),
          el("ul", { class: "files" }, ...branches.map((b) => el("li", {}, el("code", { text: b.branch }), " ", el("span", { class: "muted", text: b.date })))));
      }
      if (!jobs.length) { historyOut.append(el("div", { class: "muted", text: "No jobs yet." })); return; }
      const table = el("table", {}, el("tr", {}, el("th", { text: "Job" }), el("th", { text: "Metric" }), el("th", { text: "Status" }), el("th", { text: "Kept / rejected" }), el("th", { text: "" })));
      for (const j of jobs) {
        table.append(el("tr", {},
          el("td", {}, el("code", { text: j.id })),
          el("td", { text: j.metric || "—" }),
          el("td", { text: j.status }),
          el("td", { class: "num", text: j.kind === "run" || j.metric ? `${j.kept ?? 0} / ${j.rejected ?? 0}` : "" }),
          el("td", {}, el("button", { class: "secondary", text: "Open", onclick: async () => { const { job } = await api(`/jobs/${encodeURIComponent(j.id)}`); state.shownJob = job.id; renderJob(job); } }))));
      }
      historyOut.append(table);
    } catch (e) {
      historyOut.innerHTML = "";
      historyOut.append(el("div", { class: "err", text: e.message }));
    }
  }

  // ── polling ─────────────────────────────────────────────────────────────
  let wasBusy = false;
  async function poll() {
    if (!state.alive) return;
    clearTimeout(state.timer);
    try {
      const s = await api("/status");
      const busy = !!s.busy;
      measureBtn.disabled = runBtn.disabled = busy;
      stopBtn.disabled = !busy;
      if (s.job && (busy || !state.shownJob || state.shownJob === s.job.id)) { state.shownJob = s.job.id; renderJob(s.job); }
      if (wasBusy && !busy) loadHistory();
      wasBusy = busy;
      state.timer = setTimeout(poll, busy ? 2000 : 15000);
    } catch (e) {
      runStatus.innerHTML = "";
      runStatus.append(el("div", { class: "err", text: "Cannot reach the app backend: " + e.message }));
      state.timer = setTimeout(poll, 10000);
    }
  }

  (async () => {
    try {
      const [{ config, problems }, { metrics, kiro_cli }] = await Promise.all([api("/settings"), api("/metrics")]);
      state.metrics = metrics;
      fillConfig(config);
      showProblems(problems, "");
      if (!kiro_cli) setupMsg.append(el("div", { class: "err", text: "kiro-cli was not found on the gateway's PATH: the AI editor cannot run." }));
    } catch (e) {
      setupMsg.append(el("div", { class: "err", text: e.message }));
    }
    poll();
    loadHistory();
  })();

  return () => { state.alive = false; clearTimeout(state.timer); };
}

export default function CodeHealth() {
  const hostRef = useRef(null);
  useEffect(() => {
    const node = hostRef.current;
    if (!node) return undefined;
    let teardown;
    try {
      teardown = mount(node);
    } catch (e) {
      node.textContent = "Code Health failed to start: " + (e && e.message ? e.message : String(e));
    }
    return () => {
      try { if (typeof teardown === "function") teardown(); } catch { /* noop */ }
      node.innerHTML = "";
    };
  }, []);
  return _jsx("div", { ref: hostRef, style: { minHeight: "100%", width: "100%" } });
}
