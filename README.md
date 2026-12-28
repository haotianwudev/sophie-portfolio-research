# sophie-portfolio-research

Portfolio and fund research for [SOPHIE](https://github.com/haotianwudev/sophie-code): pick ETFs and funds, decide how much of
each to hold, rebalance monthly, and compare with SPY and 60/40 after costs. Free data, long history where funds allow it.

| Part | File |
|---|---|
| Fund sets (`core`, `equities`, `regions`, `bonds`, `sectors`, `factors`, `funds`) | `universe.py` |
| Price panel from yfinance, dataset `etf_bars`, T-bill return as symbol `CASH` | `panel.py` |
| US macro series from FRED, dataset `etf_macro` | `macro.py` |
| US stocks, a 5-year Treasury, gold and T-bills before the ETFs, dataset `long_history` | `longhist.py` |
| Yearly returns, fees and turnover of US funds from SEC prospectuses, datasets `fund_years`, `fund_fees` | `prospectus.py` |
| Monthly returns of all US funds from SEC filings, dataset `fund_returns` | `nport.py` |
| The steps: select, weight, trend filter, volatility target; the simulation | `alloc.py` |
| Engine `etf_alloc` for SOPHIE's `backtest`, `sweep` and `runs` | `engine.py` |
| `allocation_report`: the run beside its benchmarks | `report.py` |
| Is a ranking rule better than luck: random books, rank correlation, pooled verdict | `evidence.py` |
| The viewer's Portfolio tab: studies with their results, stored runs beside SPY | `viewer.py`, `program.py` |
| Tools `etf_panel_status`, `etf_panel_sync` (asks first), `allocation_report` | `plugin.py` |

Weights come from [skfolio](https://github.com/skfolio/skfolio): equal, inverse volatility, risk parity, minimum variance,
mean-variance with shrinkage, hierarchical risk parity. Fixed mixes such as 60/40 need no optimizer.

## Example spec

```json
{"name": "risk parity core", "engine": "etf_alloc", "data": "etf_bars", "start": "2007-06-01", "oos_start": "2019-01-01",
 "params": {"universe": "core", "method": "risk_parity", "max_weight": 0.35}}
```

`backtest_guide("etf_alloc")` lists every parameter.

## Development

```
uv sync --group dev
uv run pytest -q          # offline, made-up prices
```

SOPHIE installs it as her `portfolio` extra (sophie-code v0.28.56 on). To try a local change there, from a clone beside sophie-code:
`uv pip install -e ../sophie-portfolio-research --python .venv` (the next `uv sync` there restores the locked version).

Research code, not investment advice: no strategy tested with it has been accepted so far.
