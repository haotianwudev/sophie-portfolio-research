# Progress (newest first)

## 2026-12-31 — the prompt no longer counts the research steps

- The prompt says "the research steps", not "nine": the list and its count live in the core (`projects/steps.py`). No engine change.
- **Verified:** the full suite against the current core.
- **Next:** nothing open here.

## 2026-12-28 — 0.4.0: tables from column lists

- `RUN_COLUMNS` and `RESULT_COLUMNS`: a new figure is one line. The prompt names the nine research steps. Needs SOPHIE 0.30.0 (plugin kit 3).
- **Verified:** the full suite; the real pages compared with 0.3.1, the same text and links.

## 2026-12-28 — 0.3.1: a fix from review

- With several portfolio projects, "All projects" lists them to choose from; it used to show the first one under that name.
- **Verified:** the full suite against the current core; the real viewer.

## 2026-12-28 — 0.3.0: the Portfolio tab shows one project at a time

- `ViewerTab(kind="portfolio")`: SOPHIE's project bar chooses the project. The plan and trials pages are found by their `project:` field,
  not by a fixed name. Needs SOPHIE 0.29.0 (plugin kit 2). No engine change.
- **Verified:** 51 tests against the current core; the tab in the real viewer.

## 2026-12-28 — 0.2.0: the viewer's Portfolio tab

- `/portfolio` opens on the plan's status and the table of every study with its result and grade. A study shows its rules, its result and its stored
  runs; a run shows its growth beside its benchmarks and `allocation_report`; the plan and trials pages open whole.
- **One copy of the text:** `program.py` reads both pages from SOPHIE's own wiki on every request; nothing of them is in this repo. It serves those two
  pages only. A study on the trials page that is not in the result table yet is listed as "no result yet".
- No change to the engine, so stored runs stay valid.
- **Verified:** 51 offline tests (6 new) against the current sophie-code; in the real viewer all studies and all 53 stored runs open.
- SOPHIE installs the plugin as her `portfolio` extra from sophie-code v0.28.56 on, which also turns on its three tools.

## 2026-12-27 — an effect must still be alive

- `evidence.verdict` drops a rule unless its lead is also positive in the later half of every place. Before, good early decades could carry a dead effect.
- Second study with these tools: cutting the stock share when volatility is high (US from 1931, three regions from 1995). Dropped: no gain outside the US.

## 2026-12-27 — evidence.py: is a ranking rule better than luck?

- Compares a rule with books that copy its sizes and holding times but pick at random; rank correlation with the next month; one pooled series over fresh places
  with its t, deflated Sharpe and a grade. Not a SOPHIE tool yet; studies call it from Python.
- **Verified:** made-up returns with a known edge and with none; a book by hand. First used on two industry rules: both beat random books on 1927-1963 and
  on 21 countries, neither beat its simpler parent.

## 2026-12-27 — fixes and measures after an outside review

- **T-bill return:** ^IRX is a discount rate on a 360-day year; it is now turned into the return on the price paid (+4 bp a year at 2%, +13 bp at 5%). It
  reaches the data with the next sync; until then Sharpe ratios are too high by about 0.01 at most.
- **Weights:** a day on which a fund has no price is left out, not counted as a 0% return. In the `core` set this touched one monthly decision since 2006.
- **`cost_bps`** can differ by fund, `{"default": 5, "EEM": 10}`; **`band`** skips a rebalance when every fund is close to its target. Both off by default.
- **Report:** lead on SPY, tracking risk, information ratio, t of the lead (Newey-West), Calmar, longest fall.
- The note on late joiners now names every fund that was not there from the first decision.
- Engine version `/2`: old runs are kept, a repeated spec runs again.

**Verified:** 38 offline tests; risk parity on real prices gives the recorded figures.

## 2026-12-27 — renamed and published

- `sophie-allocation-research` is now `sophie-portfolio-research` (package `sophie_portfolio_research`, plugin `portfolio`): it covers funds and rotation too.
  The engine `etf_alloc`, the tools and the datasets keep their names, so saved specs and runs still work.
- Public on GitHub, starting from one commit; the earlier history is kept locally.
- **Next:** a stricter research method before more studies. A `portfolio` extra in sophie-code is not added yet.

## 2026-12-27 — more funds, dips, macro and SEC fund returns; local only

- `universe.py`: 57 funds; new set `equities` (SPY, VTI, QQQ, ...). QQQM, VGK and AAXJ are in the panel but in no set.
- `alloc.py`: selector `dip` (winners that just fell); `half_life` weighs recent days more in the skfolio estimates. Off by default: it did not help.
- `macro.py`: dataset `etf_macro`, FRED series on the date they could be known. No study uses it yet.
- `longhist.py`: dataset `long_history`, daily US stocks (1926), a 5-year Treasury (1962), gold (1975) and T-bills, for testing on older decades. Monthly
  correlation with real funds 0.97 to 0.98. A dropped year (1975 read as 2075) was found by its test and fixed.
- `nport.py`: dataset `fund_returns`, monthly returns of all US funds from SEC Form N-PORT (2019-07 on), closed funds included. One paced
  request stream; it stops on HTTP 429.
- `prospectus.py`: datasets `fund_years` (calendar-year returns 1994-2025, closed funds included) and `fund_fees` (fees, turnover, sales charge by filing,
  late 2010 on), from the SEC's prospectus data. Yearly returns agree with `fund_returns`: median gap 0.05%.
- The panel is now in the real data folder.

**Known fault in the SEC data:** about 6% of share classes carry wrong returns in many months, one of them as if the sales charge came off every
month. Use a fund's median class, not a single class.

**Results so far:** no weighting, rotation (sectors and countries too) or trend design passed its rules, and neither did picking past fund winners. The
Stanford stocks/bonds/gold rules were replicated exactly on 2006-2025 but did not pass on 1978-2005. Low
fees and past return tell good funds from bad, but the best fifth only matches its index.

**Verified:** 33 offline tests; extreme SEC fund returns checked against Yahoo.
**Not done:** as below, except the panel.

## 2026-12-27 — 0.1.0: first version, local only

**What it has:** the fund panel (47 funds and T-bills), engine `etf_alloc` (seven weighting methods, momentum selection, trend
filter, volatility target), the comparison report, three tools.

**Verified**
- 24 offline tests, including: later prices never change earlier weights; the simulation by hand; 60/40 as a strategy equals
  60/40 as a benchmark.
- Live download into a scratch folder: all 47 funds, no price problems found.
- Study a01: five simple portfolios from 2000 agree with an earlier, separately written script to within 0.3 points a year at the
  same trading lag, and with the same worst falls (month-end values).
- All six skfolio and equal methods run on real prices from 2007. Mean-variance could not be solved in 2 of 233 months (no fund
  expected to beat T-bills) and fell back to inverse volatility, as designed. Returns were not looked at.

**Not done**
- Not installed in SOPHIE, and no live conversation with her has tested the prompt text.
- The panel is not in the real data folder yet: `python -m sophie_portfolio_research.panel` puts it there.
- No study record, no viewer tab.

**Next:** the first weighting study, with its rules written down first.
