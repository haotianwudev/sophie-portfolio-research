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
    own = program.wiki()  # SOPHIE's own wiki, not `store` (the user's)
    if route == "/api/portfolio":
        plan, trials = program.body(own, program.PLAN), program.body(own, program.TRIALS)
        return 200, {"status": program.status(plan), "results": program.results(plan, trials),
                     "pages": [{"path": p, "name": n} for p, n in program.PAGES.items() if program.body(own, p)],
                     "runs": program.runs(home) if home is not None else []}
    if route == "/api/portfolio/study":
        ids = program.STUDY.findall(arg("id"))
        text = program.study_text(program.body(own, program.TRIALS), ids)
        return (200, {"ids": ids, "text": text}) if text else (404, {"error": "no such study"})
    if route == "/api/portfolio/page":
        text = program.body(own, arg("path"))
        return (200, {"path": arg("path"), "name": program.PAGES[arg("path")], "text": text}) if text else (404, {"error": "no such research page"})
    return 404, {"error": "unknown portfolio route"}


BODY = r"""<style>
  :root { --s1: #3987e5; --s2: #d95926; --s3: #199e70; --s4: #c98500; }
  :root[data-theme="light"] { --s1: #2a78d6; --s2: #eb6834; --s3: #1baf7a; --s4: #eda100; }
  .wraps td { white-space: normal; max-width: 460px; overflow: visible; text-overflow: clip; vertical-align: top; overflow-wrap: break-word; }
  .wraps td.id { white-space: nowrap; } th.num { text-align: right; } td.num { white-space: nowrap; }
  .wraps .table-wrap { max-height: none; }  /* the page scrolls, not each table */
  .card + .card { margin-top: 12px; }
  .text { font-size: 13.5px; line-height: 1.6; }
  .key { display: inline-block; width: 14px; height: 0; border-top: 2px solid; margin-right: 6px; vertical-align: middle; }
  #tip { position: fixed; display: none; pointer-events: none; z-index: 9; background: var(--panel-3); border: 1px solid var(--border-strong); border-radius: 8px; padding: 7px 10px; font-size: 12px; }
</style>
<div class="layout">
  <aside>
    <div class="label">Research</div><div id="nav" class="muted">Loading…</div>
    <div class="label" style="margin-top:12px">Studies</div><div id="list"></div>
  </aside>
  <main id="detail"><div class="card muted">Loading…</div></main>
</div>
<div id="tip"></div>
<script>
__COMMON_JS__
let DATA = null, CHART = null;
const PAGE = "/portfolio", $ = id => document.getElementById(id);
const link = (q, text) => `<a class="link" href="${PAGE}?${q}">${text}</a>`;
const studyLink = r => r.ids.length ? "study=" + encodeURIComponent(r.ids.join(",")) : "";
const md = text => mdRender(text, {wikilink: (path, t) => {
  const p = path.split("#")[0];
  return DATA.pages.some(x => x.path === p) ? link("page=" + encodeURIComponent(p), t || path) :
    `<a class="link" href="/?wiki=sophie&page=${encodeURIComponent(p)}">${t || path}</a>`; }});
const pc = (v, d = 1) => v == null ? "–" : (v * 100).toFixed(d) + "%", n2 = v => v == null ? "–" : v.toFixed(2);
const get = async url => { const r = await fetch(url).then(x => x.json()); if (r.error) throw new Error(r.error); return r; };
const put = html => { $("detail").innerHTML = html; };
const card = (html, cls = "") => `<div class="card ${cls}">${html}</div>`;

function runsTable(rows) {
  const beside = (v, spy, f) => `<td class="num">${f(v)}</td><td class="num muted">${f(spy)}</td>`;
  return `<div class="table-wrap"><table><thead><tr><th>run</th><th>from</th><th>to</th>${["return a year", "SPY", "Sharpe over T-bills", "SPY", "worst fall", "SPY", "volatility", "turnover a year"].map(h => `<th class="num">${h}</th>`).join("")}</tr></thead><tbody>` +
    rows.map(r => `<tr><td>${link("run=" + r.id, esc(r.name))}</td><td>${esc(r.start)}</td><td>${esc(r.end)}</td>` +
      beside(r.return, r.spy_return, pc) + beside(r.sharpe, r.spy_sharpe, n2) + beside(r.worst, r.spy_worst, v => pc(v, 0)) +
      `<td class="num">${pc(r.volatility)}</td><td class="num">${pc(r.turnover, 0)}</td></tr>`).join("") + `</tbody></table></div>`;
}
function resultsView() {
  if (!DATA.results.length) { put(card(`<span class="muted">The research pages were not found in SOPHIE's own wiki. The stored runs are under Backtest runs.</span>`)); return; }
  const rows = DATA.results.map(r => `<tr><td class="id">${studyLink(r) ? link(studyLink(r), `<strong>${esc(r.study.replace(/\*/g, ""))}</strong>`) : md(r.study)}</td><td>${md(r.question)}</td><td>${md(r.result)}</td><td>${md(r.grade)}</td></tr>`).join("");
  put((DATA.status ? card(md(DATA.status), "text wraps") : "") +
    card(`<div class="label">Results</div><div class="table-wrap"><table><thead><tr><th>study</th><th>question</th><th>result</th><th>grade</th></tr></thead><tbody>${rows}</tbody></table></div>`, "wraps"));
}
async function studyView(id) {
  const r = await get("/api/portfolio/study?id=" + encodeURIComponent(id));
  const own = DATA.results.filter(x => x.ids.some(i => r.ids.includes(i))), runs = DATA.runs.filter(x => r.ids.includes(x.study));
  put(card(`<strong style="font-size:17px">${esc(r.ids.join(", "))}</strong>` + own.map(x => `<div style="margin-top:8px">${md(x.question)}<div>${md(x.result)}</div><div class="muted">Grade: ${esc(x.grade.replace(/\*/g, ""))}</div></div>`).join("")) +
    (runs.length ? card(`<div class="label">Stored runs</div>${runsTable(runs)}`) : "") + card(md(r.text), "text wraps"));
}
async function pageView(path) {
  const r = await get("/api/portfolio/page?path=" + encodeURIComponent(path));
  put(card(`<div class="head"><strong style="font-size:17px">${esc(r.name)}</strong><span class="end"><a class="link" href="/?wiki=sophie&page=${encodeURIComponent(r.path)}">Open in the wiki</a></span></div>`) + card(md(r.text), "text wraps"));
}
function runsView() {
  put(card(`<div class="label">Backtest runs</div><div class="muted" style="margin-bottom:8px">After costs, before tax. SPY over the same days is beside each figure.</div>` +
    (DATA.runs.length ? runsTable(DATA.runs) : `<span class="muted">No stored portfolio runs yet.</span>`)));
}
async function runView(id) {
  const r = await get("/api/portfolio/run?id=" + encodeURIComponent(id));
  put(card(`<div class="label">What $1 became (log scale)</div><div id="chart"></div>`) + card(md(r.report), "text") +
    card(`<a class="link" href="/runs?id=${esc(r.id)}">Open in the Runs tab</a>`));
  CHART = r; draw();
}
function draw() {
  const ch = CHART, box = $("chart");
  if (!ch || !box) return;
  const W = Math.max(320, box.clientWidth), H = 280, L = 52, R = 12, T = 10, B = 24, n = ch.dates.length, all = ch.series.flatMap(s => s.values);
  const lo = Math.log(Math.min(...all) * .95), hi = Math.log(Math.max(...all) * 1.05), t = ch.dates.map(d => Date.parse(d)), span = t[n - 1] - t[0] || 1;
  const x = i => L + (t[i] - t[0]) / span * (W - L - R), y = v => T + (hi - Math.log(v)) * (H - T - B) / (hi - lo), f = v => "$" + v.toFixed(2);
  const every = [.1, .2, .5, 1, 2, 5, 10, 20, 50, 100].filter(v => Math.log(v) > lo && Math.log(v) < hi);
  const legend = s => ch.series.map((c, k) => `<span><span class="key" style="border-color:var(--s${k + 1})"></span>${s(c)}</span>`);
  const cut = ch.oos_start ? t.findIndex(d => d >= Date.parse(ch.oos_start)) : -1;
  box.innerHTML = `<svg width="${W}" height="${H}" role="img" aria-label="Growth of one dollar, the strategy and its benchmarks" style="display:block">` +
    every.map(v => `<line x1="${L}" x2="${W - R}" y1="${y(v)}" y2="${y(v)}" stroke="var(--border${v === 1 ? "-strong" : ""})"/><text x="${L - 7}" y="${y(v) + 4}" text-anchor="end" font-size="11" fill="var(--muted)">$${v}</text>`).join("") +
    [0, Math.floor((n - 1) / 2), n - 1].map((i, k) => `<text x="${x(i)}" y="${H - 6}" font-size="11" fill="var(--muted)" text-anchor="${["start", "middle", "end"][k]}">${esc(ch.dates[i])}</text>`).join("") +
    (cut > 0 ? `<line x1="${x(cut)}" x2="${x(cut)}" y1="${T}" y2="${H - B}" stroke="var(--muted)" stroke-dasharray="4 4"/><text x="${x(cut) + 5}" y="${T + 11}" font-size="11" fill="var(--muted)">out of sample</text>` : "") +
    ch.series.map((s, k) => `<path d="${s.values.map((v, i) => `${i ? "L" : "M"}${x(i).toFixed(1)},${y(v).toFixed(1)}`).join("")}" fill="none" stroke="var(--s${k + 1})" stroke-width="2" stroke-linejoin="round"/>`).reverse().join("") +
    `<line id="hair" y1="${T}" y2="${H - B}" stroke="var(--muted)" visibility="hidden"/></svg>` +
    `<div style="display:flex;gap:18px;flex-wrap:wrap;margin-top:6px">${legend(c => `${esc(c.name)} <b>${f(c.values[n - 1])}</b>`).join("")}</div>`;
  const svg = box.querySelector("svg"), hair = $("hair"), tip = $("tip");
  svg.onpointermove = e => {
    const px = e.clientX - svg.getBoundingClientRect().left;
    let i = 0; for (let k = 1; k < n; k++) if (Math.abs(x(k) - px) < Math.abs(x(i) - px)) i = k;
    hair.setAttribute("x1", x(i)); hair.setAttribute("x2", x(i)); hair.setAttribute("visibility", "visible");
    tip.innerHTML = `<div class="muted">${esc(ch.dates[i])}</div>` + legend(c => `<b>${f(c.values[i])}</b> ${esc(c.name)}`).map(s => `<div>${s}</div>`).join("");
    tip.style.display = "block"; tip.style.left = Math.min(e.clientX + 14, innerWidth - tip.offsetWidth - 8) + "px"; tip.style.top = e.clientY + 14 + "px";
  };
  svg.onpointerleave = () => { hair.setAttribute("visibility", "hidden"); tip.style.display = "none"; };
}
function drawSide() {
  const item = (q, name, note) => `<a class="item" data-q="${esc(q)}" href="${PAGE}${q ? "?" + q : ""}" style="text-decoration:none;color:inherit"><span class="t">${name}</span>${note ? `<span class="m">${note}</span>` : ""}</a>`;
  $("nav").innerHTML = item("", "Results", `${DATA.results.length} rows`) + item("view=runs", "Backtest runs", `${DATA.runs.length} stored`) +
    DATA.pages.map(p => item("page=" + encodeURIComponent(p.path), esc(p.name))).join("");
  const byStudy = new Map();
  DATA.results.filter(r => r.ids.length).forEach(r => { const k = studyLink(r); byStudy.has(k) || byStudy.set(k, r); });
  $("list").innerHTML = [...byStudy].map(([q, r]) => item(q, esc(r.study.replace(/\*/g, "")), esc(r.question.replace(/\*/g, "")))).join("");
}
async function show() {
  const q = new URLSearchParams(location.search);
  CHART = null; $("tip").style.display = "none";
  document.querySelectorAll("aside .item").forEach(a => a.classList.toggle("active", new URLSearchParams(a.dataset.q).toString() === q.toString()));
  try {
    if (q.get("study")) await studyView(q.get("study"));
    else if (q.get("run")) await runView(q.get("run"));
    else if (q.get("page")) await pageView(q.get("page"));
    else if (q.get("view") === "runs") runsView();
    else resultsView();
  } catch (e) { put(`<div class="card err">${esc(e.message)}</div>`); }
}
// links inside the tab change the address without a reload, so Back and shared links work
document.addEventListener("click", e => {
  const a = e.target.closest("a[href]");
  if (!a || e.button || e.ctrlKey || e.metaKey || e.shiftKey || a.closest("header") || new URL(a.href).pathname !== PAGE) return;
  e.preventDefault(); history.pushState(null, "", a.href); show(); $("detail").scrollTop = 0; scrollTo(0, 0);
});
addEventListener("popstate", show);
addEventListener("resize", draw);
(async () => {
  try { DATA = await get("/api/portfolio"); } catch (e) { put(`<div class="card err">${esc(e.message)}</div>`); return; }
  drawSide(); show();
})();
</script>
"""


def tab():
    from sophie_code.extensions.viewer import ViewerTab

    return ViewerTab(name="Portfolio", path="/portfolio", body=lambda: BODY, api_prefix="/api/portfolio", api=api, shared_header=True)
