"""The Portfolio tab: the study table and write-ups from a made-up wiki, and a stored run beside its benchmarks."""

from __future__ import annotations

import pytest
from sophie_code.quant import runner
from sophie_code.quant.home import QuantHome

from sophie_portfolio_research import panel, program, viewer
from test_portfolio import NOW, SYMS, prices

PLAN = """## Status for review
All quiet.

## Results so far
| Study | Question | Result | Grade |
|---|---|---|---|
| **x02** | Does [[how-to-develop/other|it]] work? | no | dropped |
| x03, x04 | Two at once | yes | lead |
| joined | Both | fine | lead |

| Study | Other |
|---|---|
| x99 | not a result |
"""
TRIALS = """## Overview
Rules.

## x04, x05, written before the first run (2030-01-01)
Shared rules.

### x04 result
Four.

### x05 result
Five.

### How others do it
Reading.

## z01, written before the first forecast (2030-01-02): can it rank?
Rules of z01.
"""


@pytest.fixture
def wiki(tmp_path, monkeypatch):
    from sophie_code.extensions.wiki import WikiStore

    store = WikiStore(tmp_path / "sophie-wiki")
    for path, text in (("how-to-develop/mix-plan", PLAN), ("how-to-develop/trials-mix", TRIALS), ("how-to-develop/other", "## Private\nNo.\n")):
        store.write_page(path=path, title=path, body=text, page_type="synthesis", summary="s", labels=["SOPHIE"], topics=["t"],
                         related=[], sources=[], extra={} if path.endswith("other") else {"project": "mix"})
    monkeypatch.setattr(program, "wiki", lambda: store)


def test_results_come_from_the_plan_and_new_studies_from_the_trials(wiki):
    code, d = viewer.api("/api/portfolio", {"project": ["mix"]}, None, None)
    assert code == 200 and "All quiet." in d["status"] and "Results so far" not in d["status"]
    assert [(r["study"], r["ids"], r["grade"]) for r in d["results"]] == [
        ("**x02**", ["x02"], "dropped"), ("x03, x04", ["x03", "x04"], "lead"), ("joined", [], "lead"),
        ("x05", ["x05"], "no result yet"), ("z01", ["z01"], "no result yet")]
    assert d["results"][0]["question"] == "Does [[how-to-develop/other|it]] work?" and d["results"][-1]["question"] == "can it rank?"
    assert d["runs"] == [] and viewer.api("/api/portfolio", {"project": ["another"]}, None, None)[1]["results"] == []
    own = viewer.project_studies(None, "mix")
    assert own[0] == {"name": "x02", "status": "dropped", "note": "Does [[how-to-develop/other|it]] work?", "href": "/portfolio?project=mix&study=x02"}
    assert [s["name"] for s in own] == ["x02", "x03, x04", "x05", "z01"]


def test_a_study_shows_shared_rules_but_not_the_others_results(wiki):
    text = viewer.api("/api/portfolio/study", {"id": ["x03,x04"], "project": ["mix"]}, None, None)[1]["text"]
    assert "Shared rules." in text and "Four." in text and "Reading." in text and "Five." not in text and "z01" not in text


def test_only_known_studies_and_runs_are_served(wiki, tmp_path):
    for route, qs in (("study", {"id": ["q77"], "project": ["mix"]}), ("study", {"id": ["x03"]}), ("study", {}),
                      ("run", {"id": ["../../etc"]}), ("run", {"id": ["0" * 12]}), ("nothing", {})):
        assert viewer.api(f"/api/portfolio/{route}", qs, tmp_path, None)[0] == 404, (route, qs)


def test_without_the_wiki_the_tab_still_answers(monkeypatch):
    monkeypatch.setattr(program, "wiki", lambda: None)
    code, d = viewer.api("/api/portfolio", {}, None, None)
    assert code == 200 and d == {"status": "", "results": [], "runs": []}


def test_a_stored_run_is_listed_and_drawn_beside_its_benchmarks(wiki, tmp_path):
    h = QuantHome(tmp_path / "quant", tmp_path / "data", tmp_path / "python")
    px = prices()
    panel.sync(h, fetch=lambda symbols: px[SYMS].assign(**{panel.TBILL: 2.0}), symbols=SYMS, now=NOW)
    runner.run_spec(h, {"name": "x02 SPY copy", "engine": "etf_alloc", "data": "etf_bars",
                        "params": {"universe": ["SPY"], "method": "equal", "lookback": 63}}, project="mix")
    assert viewer.api("/api/portfolio", {"project": ["another"]}, tmp_path, None)[1]["runs"] == []
    d = viewer.api("/api/portfolio", {"project": ["mix"]}, tmp_path, None)[1]
    assert [(r["name"], r["study"]) for r in d["runs"]] == [("x02 SPY copy", "x02")]
    assert d["runs"][0]["return"] == pytest.approx(d["runs"][0]["spy_return"], abs=0.002)
    code, one = viewer.api("/api/portfolio/run", {"id": [d["runs"][0]["id"]]}, tmp_path, None)
    assert code == 200 and "Worst fall" in one["report"]
    assert [s["name"] for s in one["series"]][:2] == ["x02 SPY copy", "SPY"] and "CASH" not in str(one["series"])
    assert all(s["values"][0] == 1 and len(s["values"]) == len(one["dates"]) <= program.MAX_POINTS + 1 for s in one["series"])


def test_the_tab_uses_the_viewers_own_header():
    from sophie_code.extensions.viewer import tab_html

    t = viewer.tab()
    page = tab_html(t.name, t.body(), active=t.path, kind=t.kind)
    assert t.kind == "portfolio" and 'data-kind="portfolio"' in page and t.path == "/portfolio" and page.count("<header>") == 1 and "function mdRender(" not in viewer.BODY
