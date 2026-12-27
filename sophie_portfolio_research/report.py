"""The comparison table for a stored etf_alloc run: the strategy, its benchmarks, same days, split at oos_start."""

from __future__ import annotations

from sophie_portfolio_research.alloc import summary
from sophie_portfolio_research.universe import CASH, FUNDS

ROWS = [("return_a_year", "Return a year", "{:.1%}"), ("volatility", "Volatility", "{:.1%}"),
        ("sharpe_excess", "Sharpe (over T-bills)", "{:.2f}"), ("sortino_excess", "Sortino (over T-bills)", "{:.2f}"),
        ("worst_fall", "Worst fall", "{:.0%}"), ("longest_fall_years", "Longest fall, years", "{:.1f}"),
        ("calmar_excess", "Calmar (over T-bills)", "{:.2f}"), ("beta_to_spy", "Beta to SPY", "{:.2f}"),
        ("corr_to_spy", "Correlation to SPY", "{:.2f}"),
        ("lead_on_spy", "Lead on SPY a year", "{:+.1%}"), ("tracking_risk", "Tracking risk", "{:.1%}"),
        ("information_ratio", "Information ratio", "{:.2f}"), ("lead_t", "t of the lead", "{:.1f}")]


def _table(curves: dict, cash, spy) -> list[str]:
    stats = {n: summary(c, cash, spy) for n, c in curves.items()}
    out = ["| | " + " | ".join(curves) + " |", "|---|" + "---|" * len(curves)]
    for key, label, form in ROWS:
        cells = [form.format(s[key]) if s.get(key) is not None else "-" for s in stats.values()]
        if any(c != "-" for c in cells):
            out.append(f"| {label} | " + " | ".join(cells) + " |")
    return out


def report(store, run_id: str) -> str:
    import pandas as pd

    run = store.get(run_id)
    if not run or run["engine"] != "etf_alloc":
        raise ValueError(f"no single stored etf_alloc run matches {run_id!r}")
    rid, m = run["run_id"], run["metrics"]
    equity, bench = store.equity(rid), store.frame(rid, "benchmarks").set_index("date")
    curves = {run["spec"].get("name") or "strategy": equity, **{c: bench[c] for c in bench if c != CASH}}
    spy = bench["SPY"] if "SPY" in bench else None
    lines = [f"**{next(iter(curves))}** (run `{rid}`), {equity.index[0].date()} to {equity.index[-1].date()}, after costs, "
             "before tax", ""]
    oos = run["spec"].get("oos_start")
    if oos:
        cut = pd.Timestamp(oos)
        for title, keep in ((f"Before {oos}", lambda x: x[x.index < cut]),
                            (f"From {oos} (out of sample)", lambda x: x[x.index >= x.index[x.index < cut][-1]])):
            part = {n: keep(c) for n, c in curves.items()}
            lines += [title, "", *_table(part, bench[CASH], spy), ""]
    else:
        lines += [*_table(curves, bench[CASH], spy), ""]
    lines.append(f"Turnover {m['turnover_a_year']:.0%} a year, costs {m['cost_a_year']:.2%} a year, on average "
                 f"{m['average_invested']:.0%} invested, {m['rebalances']} rebalances.")
    w = store.frame(rid, "weights").set_index("date")
    now = w.iloc[-1][w.iloc[-1] > 0.0005].sort_values(ascending=False)
    text = ", ".join(f"{s} {v:.0%} ({FUNDS.get(s, 'fund')})" for s, v in now.items()) or "nothing"
    left = 1 - now.sum()
    if abs(left) > 0.005:
        text += f", {'T-bills' if left > 0 else 'loan'} {abs(left):.0%}"
    lines.append(f"Last weights ({w.index[-1].date()}): {text}.")
    if run["warnings"]:
        lines += ["", "Warnings:"] + [f"- {x}" for x in run["warnings"]]
    if run["notes"]:
        lines += ["", "Notes: " + "; ".join(run["notes"])]
    return "\n".join(lines)
