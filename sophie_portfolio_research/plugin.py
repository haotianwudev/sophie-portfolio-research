"""The SOPHIE plugin (entry point `sophie_code.plugins`): the fund panel's status and sync, and the comparison report.
Backtests, sweeps and stored runs go through SOPHIE's own quant tools with engine `etf_alloc`."""

from __future__ import annotations

PROMPT = """## Asset allocation (ETFs and funds)
How much of each fund to hold, compared with SPY and 60/40. Use this for ETF or fund mixes, risk parity, trend or
momentum across funds; choosing single stocks is factor research.
A new idea follows the nine research steps (`research/rules` in your own wiki): the question, how others did it, the choice and the data
check come first, in the project's plan and methods pages. The order below is for one backtest.
Order: `etf_panel_status` (sync if missing or old) -> `backtest_guide("etf_alloc")` -> `backtest` with engine etf_alloc on
data etf_bars -> `allocation_report(run_id)`, and answer from that table, always beside its benchmarks.
A lower fall with a lower return is not "beating SPY": say which of the two it is."""

ASK_BEFORE = ("etf_panel_sync",)


def make_tools(home):
    from langchain_core.tools import tool

    @tool
    def etf_panel_status() -> str:
        """The ETF and fund price panel behind engine etf_alloc: which funds, from when to when, when it was last
        downloaded, and any problems in the prices. Call it first in any asset allocation work."""
        from sophie_portfolio_research import panel

        text = panel.status(home)
        return text if text.startswith("No ") else text + '\nNext: backtest_guide("etf_alloc"), or etf_panel_sync if it is old.'

    @tool
    def etf_panel_sync() -> str:
        """Download the whole ETF and fund price history again from Yahoo (about 55 symbols) and register it as
        dataset etf_bars. Use it when etf_panel_status says there is none or it is old. Runs made before a sync keep
        their results; the same spec run after it is a new run."""
        from sophie_portfolio_research import panel

        try:
            m = panel.sync(home)
        except Exception as exc:  # noqa: BLE001 - network and Yahoo errors come in many types
            return f"Failed: {type(exc).__name__}: {exc}\nNext: tell the user; the panel on disk is unchanged."
        notes = "".join(f"\n- {p}" for p in m["problems"])
        return f"{m['summary']}.{notes}\nNext: backtest_guide(\"etf_alloc\"), then backtest."

    @tool
    def allocation_report(run_id: str) -> str:
        """A stored etf_alloc run beside its benchmarks (SPY, 60/40) on the same days: return, volatility, Sharpe,
        Sortino, worst fall, beta, turnover, the last weights; split at oos_start when the run has one. Call it after
        every etf_alloc backtest."""
        from sophie_code.quant.store import RunStore

        from sophie_portfolio_research.report import report

        try:
            text = report(RunStore(home), run_id)
        except ValueError as exc:
            return f"Error: {exc}\nNext: runs(action='list') shows the stored runs."
        return text + ("\n\nNext: tell the user what it gave up and what it gained against each benchmark; check neighbouring "
                       "settings before believing it.")

    return [etf_panel_status, etf_panel_sync, allocation_report]


def load(ctx):
    from sophie_code.extensions.plugins import Plugin, needs, require_api
    from sophie_code.quant.home import QuantHome

    require_api(3, "sophie-portfolio-research")
    if not needs("duckdb", "skfolio"):
        return None
    home = QuantHome.from_settings(ctx.settings)
    return Plugin(name="portfolio", tools=make_tools(home), ask_before=list(ASK_BEFORE), prompt=PROMPT)
