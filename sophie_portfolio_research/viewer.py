"""The viewer's Portfolio tab (`sophie_code.viewer_tabs` entry point): every portfolio and fund study with its result and
grade, its rules and write-up, and the stored etf_alloc runs beside SPY. Read-only; the content comes from `program.py`."""

from __future__ import annotations

import re

from sophie_portfolio_research import program

RUN_ID = re.compile(r"^[0-9a-f]{12}$")


def api(route: str, qs: dict, home, store) -> tuple[int, object]:
    def arg(name):
        return (qs.get(name) or [""])[0]

    if route == "/api/portfolio/run":
        found = program.run(home, arg("id")) if home is not None and RUN_ID.match(arg("id")) else None
        return (200, found) if found else (404, {"error": "no such portfolio run"})
    plan, trials = program.texts(program.wiki(), arg("project"))  # SOPHIE's own wiki, not `store` (the user's)
    if route == "/api/portfolio":
        return 200, {"status": program.status(plan), "results": program.results(plan, trials),
                     "runs": program.runs(home, arg("project")) if home is not None else []}
    if route == "/api/portfolio/study":
        ids = program.STUDY.findall(arg("id"))
        text = program.study_text(trials, ids)
        return (200, {"ids": ids, "text": text}) if text else (404, {"error": "no such study"})
    return 404, {"error": "unknown portfolio route"}


BODY = r"""<div class="layout">
  <aside>
    <div class="label">Results</div><div id="nav" class="muted">Loading…</div>
    <div class="label">Research</div><div id="pages"></div>
    <div class="label" style="margin-top:12px">Studies</div><div id="list"></div>
  </aside>
  <main id="detail"><div class="card muted">Loading…</div></main>
</div>
<script>
__COMMON_JS__
let DATA = null, P = null;  // P: the chosen project
const PAGE = "/portfolio", $ = id => document.getElementById(id);
const url = q => tabUrl(PAGE, q, P && P.slug), link = (q, text) => `<a class="link" href="${url(q)}">${text}</a>`;
const studyLink = r => r.ids.length ? "study=" + encodeURIComponent(r.ids.join(",")) : "";
const here = path => P && P.pages.some(x => x.path === path) ? url("page=" + encodeURIComponent(path)) : "";
const md = text => mdRender(text, {wikilink: (path, t) => { const p = path.split("#")[0];
  return `<a class="link" href="${here(p) || pageUrl({wiki: "sophie", path: p})}">${t || path}</a>`; }});
const pc = (v, d = 1) => v == null ? "–" : (v * 100).toFixed(d) + "%", n2 = v => v == null ? "–" : v.toFixed(2);
const get = async url => { const r = await fetch(url).then(x => x.json()); if (r.error) throw new Error(r.error); return r; };
const put = html => { $("detail").innerHTML = html; };
const card = (html, cls = "") => `<div class="card ${cls}">${html}</div>`;

const RUN_COLUMNS = [  // a new figure is one more line (the fields: api, "runs")
  {name: "run", html: r => link("run=" + r.id, esc(r.name))},
  {name: "from", html: r => esc(r.start)},
  {name: "to", html: r => esc(r.end)},
  {name: "return a year", num: true, html: r => pc(r.return)},
  {name: "SPY", num: true, html: r => `<span class="muted">${pc(r.spy_return)}</span>`},
  {name: "Sharpe over T-bills", num: true, html: r => n2(r.sharpe)},
  {name: "SPY", num: true, html: r => `<span class="muted">${n2(r.spy_sharpe)}</span>`},
  {name: "worst fall", num: true, html: r => pc(r.worst, 0)},
  {name: "SPY", num: true, html: r => `<span class="muted">${pc(r.spy_worst, 0)}</span>`},
  {name: "volatility", num: true, html: r => pc(r.volatility)},
  {name: "turnover a year", num: true, html: r => pc(r.turnover, 0)},
];
const RESULT_COLUMNS = [
  {name: "study", id: true, html: r => studyLink(r) ? link(studyLink(r), `<strong>${esc(r.study.replace(/\*/g, ""))}</strong>`) : md(r.study)},
  {name: "question", html: r => md(r.question)},
  {name: "result", html: r => md(r.result)},
  {name: "grade", html: r => md(r.grade)},
];
const runsTable = rows => tableHtml(RUN_COLUMNS, rows);
function resultsView() {
  if (!DATA.results.length) { put(card(`<span class="muted">The research pages were not found in SOPHIE's own wiki. The stored runs are under Backtest runs.</span>`)); return; }
  put((DATA.status ? card(md(DATA.status), "text wraps") : "") +
    card(`<div class="label">Results</div>${tableHtml(RESULT_COLUMNS, DATA.results)}`, "wraps"));
}
async function studyView(id) {
  const own = P ? "&project=" + encodeURIComponent(P.slug) : "";
  const r = await get("/api/portfolio/study?id=" + encodeURIComponent(id) + own);
  const rows = DATA.results.filter(x => x.ids.some(i => r.ids.includes(i))), runs = DATA.runs.filter(x => r.ids.includes(x.study));
  put(card(`<strong style="font-size:17px">${esc(r.ids.join(", "))}</strong>` + rows.map(x => `<div style="margin-top:8px">${md(x.question)}<div>${md(x.result)}</div><div class="muted">Grade: ${esc(x.grade.replace(/\*/g, ""))}</div></div>`).join("")) +
    (runs.length ? card(`<div class="label">Stored runs</div>${runsTable(runs)}`) : "") + card(md(r.text), "text wraps"));
}
async function pageView(path) {
  const p = P && P.pages.find(x => x.path === path);
  if (!p) throw new Error("no such research page");
  put(await wikiPageHtml(p, here));
}
function runsView() {
  put(card(`<div class="label">Backtest runs</div><div class="muted" style="margin-bottom:8px">After costs, before tax. SPY over the same days is beside each figure.</div>` +
    (DATA.runs.length ? runsTable(DATA.runs) : `<span class="muted">No stored portfolio runs yet.</span>`)));
}
async function runView(id) {
  const r = await get("/api/portfolio/run?id=" + encodeURIComponent(id));
  put(card(`<div class="label">What $1 became (log scale)</div>${chartHtml({title: "Growth of one dollar, the strategy and its benchmarks", dates: r.dates, series: r.series, log: true, h: 280, cut: r.oos_start, fmt: v => "$" + v.toFixed(2)})}`) + card(md(r.report), "text") +
    card(`<a class="link" href="/runs?id=${esc(r.id)}">Open in the Runs tab</a>`));
}
function drawSide() {
  const item = (q, name, note) => `<a class="item" data-q="${esc(q)}" href="${url(q)}" style="text-decoration:none;color:inherit"><span class="t">${name}</span>${note ? `<span class="m">${note}</span>` : ""}</a>`;
  $("nav").innerHTML = item("", "Results", `${DATA.results.length} rows`) + item("view=runs", "Backtest runs", `${DATA.runs.length} stored`);
  researchList($("pages"), P ? P.pages : [], p => open_("page=" + encodeURIComponent(p.path)));
  const byStudy = new Map();
  DATA.results.filter(r => r.ids.length).forEach(r => { const k = studyLink(r); byStudy.has(k) || byStudy.set(k, r); });
  $("list").innerHTML = [...byStudy].map(([q, r]) => item(q, esc(r.study.replace(/\*/g, "")), esc(r.question.replace(/\*/g, "")))).join("");
}
async function show() {
  const q = new URLSearchParams(location.search);
  q.delete("project");
  document.querySelectorAll("aside .item").forEach(a => a.classList.toggle("active", new URLSearchParams(a.dataset.page ? "page=" + encodeURIComponent(a.dataset.page) : a.dataset.q).toString() === q.toString()));
  try {
    if (q.get("study")) await studyView(q.get("study"));
    else if (q.get("run")) await runView(q.get("run"));
    else if (q.get("page")) await pageView(q.get("page"));
    else if (q.get("view") === "runs") runsView();
    else resultsView();
  } catch (e) { put(`<div class="card err">${esc(e.message)}</div>`); }
}
const open_ = q => { history.pushState(null, "", url(q)); show(); scrollTo(0, 0); $("detail").scrollTop = 0; };
// links inside the tab change the address without a reload, so Back and shared links work
document.addEventListener("click", e => {
  const a = e.target.closest("a[href]");
  if (!a || !DATA || e.button || e.ctrlKey || e.metaKey || e.shiftKey || a.closest("header, #projbar") || new URL(a.href).pathname !== PAGE) return;
  e.preventDefault(); history.pushState(null, "", a.href); show(); $("detail").scrollTop = 0; scrollTo(0, 0);
});
addEventListener("popstate", show);
(async () => {
  const all = await window.PROJECTS;
  P = all.project;
  if (!P && all.list.length) {  // several projects and none chosen: each has its own plan and results, so choose one
    $("nav").textContent = "";
    put(card(`<div class="label">Choose a project</div>` + all.list.map(p => `<div style="margin-top:10px"><a class="link" href="${PAGE}?project=${encodeURIComponent(p.slug)}"><strong>${esc(p.name)}</strong></a> ${statusBadge(p.state)}<div>${esc(p.outcome)}</div></div>`).join(""), "text"));
    return;
  }
  try { DATA = await get("/api/portfolio" + (P ? "?project=" + encodeURIComponent(P.slug) : "")); } catch (e) { put(`<div class="card err">${esc(e.message)}</div>`); return; }
  drawSide(); show();
})();
</script>
"""


def project_studies(home, project: str) -> list[dict]:
    """For the project's own page in the viewer."""
    from urllib.parse import quote

    return [{"name": r["study"].replace("*", ""), "status": r["grade"], "note": r["question"],
             "href": f"/portfolio?project={project}&study={quote(','.join(r['ids']))}"}
            for r in program.results(*program.texts(program.wiki(), project)) if r["ids"]]


def tab():
    from sophie_code.extensions.viewer import ViewerTab

    return ViewerTab(name="Portfolio", path="/portfolio", body=lambda: BODY, api_prefix="/api/portfolio", api=api, shared_header=True,
                     kind="portfolio", studies=project_studies)
