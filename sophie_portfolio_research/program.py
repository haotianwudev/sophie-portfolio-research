"""The research as the viewer's Portfolio tab shows it: the plan and trials pages of SOPHIE's own wiki (one copy, read
there on every request) and the stored etf_alloc runs. Read-only. The pages are private: only their paths are here.

What it relies on in the pages: the plan has one table whose first columns are Study, Question, Result, Grade and a section
whose heading starts with "Status"; the trials page names each study's id (a02, b01b, ...) in its headings. A stored run
belongs to the study its name starts with ("a02 equal base")."""

from __future__ import annotations

import re

PLAN = "how-to-develop/allocation-research-plan"
TRIALS = "how-to-develop/trials-allocation-research"
PAGES = {PLAN: "Plan and method", TRIALS: "All trials, with their rules"}
STUDY = re.compile(r"\b[a-z]{1,2}\d{2}b?\b")
COLUMNS = ("study", "question", "result", "grade")
ENGINE = "etf_alloc"
MAX_POINTS = 500


def wiki():
    """SOPHIE's own wiki, or None when this machine has none (the tab then shows the runs only)."""
    from sophie_code.extensions.selfwiki import find_root
    from sophie_code.extensions.wiki import WikiStore

    root = find_root()
    return WikiStore(root) if root else None


def body(store, path: str) -> str:
    page = store.get_page(path) if store is not None and path in PAGES else None
    return page.body if page else ""


def _cells(line: str) -> list[str]:
    line = re.sub(r"\[\[[^\]]*\]\]", lambda m: m[0].replace("|", "\0"), line.strip().strip("|"))
    return [c.strip().replace("\0", "|") for c in line.split("|")]


def _sections(text: str, mark: str) -> list[tuple[str, str]]:
    """(heading, text with its heading) of each part that starts with `mark`; what comes before the first has heading ""."""
    out, head, lines = [], "", []
    for line in text.splitlines():
        if line.startswith(mark + " "):
            out.append((head, "\n".join(lines)))
            head, lines = line[len(mark) + 1:].strip(), []
        lines.append(line)
    return [*out, (head, "\n".join(lines))]


def status(plan: str) -> str:
    return next((text for head, text in _sections(plan, "##") if head.startswith("Status")), "")


def results(plan: str, trials: str) -> list[dict]:
    """One row per line of the plan's result table, then the studies only the trials page has (no result yet)."""
    rows, inside = [], False
    for line in plan.splitlines():
        cells = _cells(line) if line.startswith("|") else []
        if not cells:
            inside = False
        elif tuple(c.lower() for c in cells[:4]) == COLUMNS:
            inside = True
        elif inside and len(cells) >= 4 and not set("".join(cells)) <= set(":- "):
            rows.append({**dict(zip(COLUMNS, cells)), "ids": STUDY.findall(cells[0])})
    seen = {i for r in rows for i in r["ids"]}
    for head, _ in _sections(trials, "##"):
        new = [i for i in STUDY.findall(re.split(r" written|:", head)[0]) if i not in seen]
        if new:
            seen.update(new)
            question = head.split("): ", 1)[1] if "): " in head else head
            rows.append({"study": ", ".join(new), "question": question, "result": "", "grade": "no result yet", "ids": new})
    return rows


def study_text(trials: str, ids: list[str]) -> str:
    """The parts of the trials page about these studies. In a section shared by several, a result that names only others
    is left out."""
    want, out = set(ids), []
    for head, text in _sections(trials, "##"):
        if not want & set(STUDY.findall(head)):
            continue
        for sub, part in _sections(text, "###"):
            named = set(STUDY.findall(sub))
            if not named or want & named:
                out.append(part)
    return "\n".join(out).strip()


def _store(home):
    from pathlib import Path

    from sophie_code.quant.home import QuantHome
    from sophie_code.quant.store import RunStore

    root = Path(home) / "quant"
    return RunStore(QuantHome(root=root, data_dir=root, qlib_python=root)) if (root / "runs.sqlite").is_file() else None


def runs(home) -> list[dict]:
    store = _store(home)
    out = []
    for r in store.list(engine=ENGINE, limit=2000) if store else []:
        m, name = r["metrics"], r["spec"].get("name") or r["run_id"]
        spy = m.get("benchmark SPY") or {}
        first = STUDY.match(name)
        out.append({"id": r["run_id"], "name": name, "study": first[0] if first else "", "start": m.get("start"), "end": m.get("end"),
                    "return": m.get("cagr"), "volatility": m.get("ann_vol"), "sharpe": m.get("sharpe_excess"),
                    "worst": m.get("max_drawdown"), "turnover": m.get("turnover_a_year"), "spy_return": spy.get("return_a_year"),
                    "spy_sharpe": spy.get("sharpe_excess"), "spy_worst": spy.get("worst_fall")})
    return sorted(out, key=lambda r: r["name"])


def run(home, run_id: str) -> dict | None:
    """The run's report, and what 1 dollar became in it and in its benchmarks."""
    from sophie_portfolio_research.report import report
    from sophie_portfolio_research.universe import CASH

    store = _store(home)
    found = store.get(run_id) if store else None
    if not found or found["run_id"] != run_id or found["engine"] != ENGINE:
        return None
    name = found["spec"].get("name") or run_id
    bench = store.frame(run_id, "benchmarks").set_index("date").drop(columns=CASH, errors="ignore")
    curves = bench.assign(**{"\0": store.equity(run_id).reindex(bench.index)}).dropna()
    curves = curves / curves.iloc[0]
    step = max(1, -(-len(curves) // MAX_POINTS))
    keep = curves.iloc[sorted({*range(0, len(curves), step), len(curves) - 1})]
    return {"id": run_id, "name": name, "report": report(store, run_id), "oos_start": found["spec"].get("oos_start"),
            "dates": [str(d.date()) for d in keep.index],
            "series": [{"name": n, "values": [round(float(v), 4) for v in keep[c]]}
                       for n, c in [(name, "\0"), *((c, c) for c in bench)]]}
