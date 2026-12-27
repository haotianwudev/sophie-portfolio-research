"""The `etf_alloc` engine: monthly (or quarterly) allocation across funds, registered in SOPHIE through the
`sophie_code.quant_engines` entry point. alloc.py has the steps; this file checks the spec, loads the panel, makes the
decisions one by one on data up to each decision day, and runs the benchmarks on the same days with the same costs."""

from __future__ import annotations

from sophie_code.quant.engines import Engine, EngineResult

from sophie_portfolio_research import alloc
from sophie_portfolio_research.universe import CASH, SETS, resolve

DEFAULTS = {"universe": "core", "method": "equal", "weights": None, "select": {"by": "all"}, "lookback": 252, "half_life": 0,
            "max_weight": 1.0, "trend_months": 0, "vol_target": 0.0, "vol_lookback": 63, "max_leverage": 1.0,
            "rebalance": "M", "lag": 1, "band": 0.0, "cost_bps": 5.0, "loan_spread_bps": 100.0, "account": 1_000_000.0,
            "benchmarks": {"SPY": {"SPY": 1.0}, "60/40": {"SPY": 0.6, "IEF": 0.4}}}
# (lowest, highest) for the plain numbers
RANGES = {"lookback": (20, 2520), "half_life": (0, 2520), "max_weight": (0.01, 1.0), "trend_months": (0, 36), "vol_target": (0.0, 1.0),
          "vol_lookback": (20, 756), "max_leverage": (0.1, 3.0), "lag": (0, 21), "band": (0.0, 0.5),
          "loan_spread_bps": (0, 2000), "account": (1, 1e12)}
WHOLE = ("lookback", "trend_months", "vol_lookback", "lag")


def settle(params: dict) -> tuple[dict, list[str]]:
    """The spec's params with every default filled in, and what is wrong with them."""
    p, errors = {**DEFAULTS, **params}, []
    unknown = sorted(set(params) - set(DEFAULTS))
    if unknown:
        errors.append(f"unknown params {unknown}; allowed: {', '.join(DEFAULTS)}")
    for k, (lo, hi) in RANGES.items():
        v = p[k]
        if isinstance(v, bool) or not isinstance(v, (int, float)) or not lo <= v <= hi or (k in WHOLE and v != int(v)):
            errors.append(f"{k} must be a {'whole ' if k in WHOLE else ''}number from {lo} to {hi}, got {v!r}")
        elif k in WHOLE:
            p[k] = int(v)
    costs = p["cost_bps"] if isinstance(p["cost_bps"], dict) else {"default": p["cost_bps"]}
    if "default" not in costs or any(isinstance(v, bool) or not isinstance(v, (int, float)) or not 0 <= v <= 500
                                     for v in costs.values()):
        errors.append('cost_bps must be a number from 0 to 500, or {"default": 5, "EEM": 10, ...}')
    elif isinstance(p["cost_bps"], dict):
        p["cost_bps"] = {k if k == "default" else str(k).upper(): float(v) for k, v in costs.items()}
    if p["method"] not in alloc.METHODS:
        errors.append(f"method must be one of {', '.join(alloc.METHODS)}")
    if p["rebalance"] not in ("M", "Q"):
        errors.append("rebalance must be M or Q")
    sel = p["select"] if isinstance(p["select"], dict) else {"by": p["select"]}
    by = sel.get("by", "all")
    if by not in alloc.SELECTORS:
        errors.append(f"select.by must be one of {', '.join(alloc.SELECTORS)}")
    else:
        known = alloc.SELECT_DEFAULTS[by]
        extra = sorted(set(sel) - set(known) - {"by"})
        if extra:
            errors.append(f"select has unknown keys {extra}; {by} takes {', '.join(known) or 'nothing'}")
        p["select"] = {"by": by, **known, **{k: sel[k] for k in known if k in sel}}
        nums = [p["select"][k] for k in known]
        if any(isinstance(n, bool) or not isinstance(n, int) or n < 0 for n in nums):
            errors.append("select's numbers must be whole and not negative")
        elif known and not (p["select"]["top"] >= 1 and p["select"]["skip"] < p["select"]["months"]):
            errors.append(f"{by} needs top of at least 1 and skip below months")
        elif by == "dip" and p["select"]["skip"] < 1:
            errors.append("dip needs skip of at least 1: the months in which the dip is measured")
    if p["method"] == "fixed":
        errors += _weight_errors("weights", p["weights"])
        if by != "all":
            errors.append("method fixed cannot be combined with select (its weights already name the funds)")
        if "universe" in params:
            errors.append("method fixed takes its funds from weights; leave out universe")
        if not errors:
            p["weights"] = _upper(p["weights"])
            p["universe"] = list(p["weights"])
    elif p["weights"]:
        errors.append("weights are only for method fixed")
    if p["max_weight"] != 1.0 and p["method"] not in alloc.CAPPED:
        errors.append(f"max_weight works with {', '.join(alloc.CAPPED)} only")
    if not isinstance(p["benchmarks"], dict):
        errors.append("benchmarks must be {name: {symbol: weight}}")
    else:
        bad = [e for n, w in p["benchmarks"].items() for e in _weight_errors(f"benchmark {n}", w)]
        errors += bad
        if not bad:
            p["benchmarks"] = {str(n): _upper(w) for n, w in p["benchmarks"].items()}
    p["universe"] = resolve(p["universe"])
    if not p["universe"]:
        errors.append(f"universe is empty; sets: {', '.join(SETS)}")
    return p, errors


def _upper(w: dict) -> dict:
    return {str(k).upper(): float(v) for k, v in w.items()}


def _weight_errors(what: str, w) -> list[str]:
    if not isinstance(w, dict) or not w or any(isinstance(v, bool) or not isinstance(v, (int, float)) or v < 0
                                               for v in w.values()):
        return [f"{what} must be {{symbol: weight}} with weights of 0 or more"]
    return [] if sum(w.values()) <= 1.0 + 1e-9 else [f"{what} add up to more than 1"]


def _prices(ds, end=None):
    """Wide closes. All history before the start is loaded too: it only warms up the lookback."""
    from sophie_code.quant import datasets

    long = datasets.load(ds, columns=["date", "symbol", "close"], end=end)
    wide = long.pivot(index="date", columns="symbol", values="close").sort_index()
    wide.columns.name = None
    return wide


class EtfAllocEngine(Engine):
    name, role = "etf_alloc", "bars"
    summary = "asset allocation across ETFs and funds: skfolio weights, momentum, trend, volatility target; beside SPY and 60/40"
    equity_basis = "daily"

    def version(self) -> str:
        from importlib.metadata import version

        return f"skfolio-{version('skfolio')}/2"

    def available(self) -> tuple[bool, str]:
        import importlib.util

        return (True, "") if importlib.util.find_spec("skfolio") else (False, "skfolio is not installed")

    def guide(self) -> str:
        sets = "\n".join(f"- `{k}`: {', '.join(v)}" for k, v in SETS.items())
        return f"""# etf_alloc: asset allocation across ETFs and funds
Each month: select funds, weight them, apply the trend filter, scale to a volatility target; trade `lag` days later.
Dataset: `etf_bars` (etf_panel_sync builds it). Example:

    {{"name": "risk parity core", "engine": "etf_alloc", "data": "etf_bars", "start": "2007-06-01",
     "params": {{"universe": "core", "method": "risk_parity", "max_weight": 0.35}}}}

| param | default | meaning |
|---|---|---|
| universe | "core" | a set, symbols, or a list mixing both |
| method | "equal" | {', '.join(alloc.METHODS)} |
| weights | - | for fixed: {{"SPY": 0.6, "IEF": 0.4}}; what is left is T-bills |
| select | {{"by": "all"}} | or {{"by": "momentum", "top": 3, "months": 12, "skip": 1}}; {{"by": "dip", ...the same}} takes winners that just fell |
| lookback | 252 | days of returns the weights are computed from; a fund joins once it has them |
| half_life | 0 | above 0: a day that many days ago counts half as much as today (all methods but equal and fixed) |
| max_weight | 1.0 | cap per fund ({', '.join(alloc.CAPPED)}) |
| trend_months | 0 | above 0: a fund below its N-month average goes to T-bills |
| vol_target | 0 | above 0: scale to this volatility a year, e.g. 0.10, over vol_lookback days (63) |
| max_leverage | 1.0 | highest total weight with vol_target; above 1 borrows at T-bills + loan_spread_bps (100) |
| rebalance, lag | "M", 1 | M or Q; days between deciding and trading |
| band | 0 | above 0: skip a rebalance when no fund is further than this from its target, e.g. 0.03 |
| cost_bps | 5 | per side, on what is traded; or by fund: {{"default": 5, "EEM": 10}} |
| benchmarks | SPY, 60/40 (SPY/IEF) | {{name: {{symbol: weight}}}}, same days and costs |

Sets:
{sets}

Pitfalls: read `sharpe_excess` (over T-bills), not the core's `sharpe` (zero rate). Most funds start after 2000, so
the mix grows over time: the notes list who joined late. Test ONE idea at a time and set oos_start.
Next: backtest(spec), then allocation_report(run_id) for the table beside SPY and 60/40."""

    def check(self, spec, ds) -> tuple[list[str], list[str]]:
        p, errors = settle(spec.params)
        warns = []
        if errors:
            return errors, warns
        have = set(_prices(ds).columns)
        if CASH not in have:
            errors.append(f"{ds.name} has no {CASH} symbol (the T-bill return); use etf_bars from etf_panel_sync")
        missing = [s for s in p["universe"] if s not in have]
        if missing:
            errors.append(f"no prices in {ds.name} for {', '.join(missing)}")
        if p["lag"] == 0:
            warns.append("lag 0 trades at the same close that made the decision: not possible in practice")
        if p["max_leverage"] > 1 and not p["vol_target"]:
            warns.append("max_leverage does nothing without vol_target")
        return errors, warns

    def run(self, spec, ds, workdir) -> EngineResult:
        import pandas as pd

        p, errors = settle(spec.params)
        if errors:
            raise ValueError("; ".join(errors))
        wide = _prices(ds, spec.end)
        px = wide[[*p["universe"], CASH]].dropna(subset=[CASH]).ffill(limit=5)
        px = px[px[p["universe"]].notna().any(axis=1)]
        start = pd.Timestamp(spec.start) if spec.start else px.index[0]
        targets, unsolved, relaxed, begun = {}, [], 0, None
        for decided, traded in alloc.schedule(px.index, p["rebalance"], p["lag"]):
            if traded < start:
                continue
            info: dict = {}
            w = alloc.decide(px.loc[:decided], p, info)
            if w is None:
                if targets:
                    raise RuntimeError(f"no fund could be held on {decided.date()}: prices stop inside the period")
                continue
            targets[traded] = w
            begun = begun or decided
            unsolved += [f"{decided.date()} {info['unsolved']}"] if "unsolved" in info else []
            relaxed += bool(info.get("cap_relaxed"))
        if not targets:
            raise RuntimeError("no month had enough history: start later or use a shorter lookback")
        equity, log = alloc.simulate(px, targets, p["cost_bps"], p["loan_spread_bps"], p["account"], p["band"])
        cash = px[CASH].reindex(equity.index)
        notes, warnings, bench, bench_metrics = [], [], {}, {}
        for name, weights in p["benchmarks"].items():
            curve, why = self._benchmark(wide, weights, equity.index, p)
            if curve is None:
                warnings.append(f"benchmark {name} left out: {why}")
                continue
            bench[name] = curve
        spy = wide["SPY"].reindex(equity.index).ffill() if "SPY" in wide else None
        spy = spy if spy is not None and spy.notna().all() else None
        for name, curve in bench.items():
            bench_metrics[f"benchmark {name}"] = {k: v for k, v in alloc.summary(curve, cash).items() if v is not None}
        years = max((equity.index[-1] - equity.index[0]).days / 365.25, 1 / 365.25)
        later = log.iloc[1:]  # the first trade buys the whole book: not turnover
        metrics = {k: v for k, v in alloc.summary(equity, cash, spy).items()
                   if k not in ("return_a_year", "volatility", "worst_fall")}  # the core reports those itself
        metrics.update(turnover_a_year=float(later["traded"].sum() / 2 / years),
                       cost_a_year=float(log["cost"].sum() / years), average_invested=float(log["invested"].mean()),
                       rebalances=len(log), months_not_solved=len(unsolved), **bench_metrics)
        frame = pd.DataFrame(targets).T.fillna(0.0)
        held = frame.gt(0)
        first = {s: held.index[held[s]][0] for s in frame if held[s].any()}
        ready = {s: px[s].first_valid_index() for s in p["universe"]}
        warm = 0 if p["method"] == "fixed" else int(p["lookback"] * alloc.MIN_COVER)  # prices a fund needs before it can join
        from_day = px.index[max(px.index.get_loc(begun) - warm, 0)]
        late = [f"{s} {d.date()}" for s, d in sorted(ready.items(), key=lambda x: x[1]) if d > from_day]
        if late:
            notes.append("joined after the run began, prices from: " + ", ".join(late))
        if p["band"]:
            notes.append(f"{int((log['traded'] == 0).sum())} of {len(log)} rebalances skipped by the band")
        never = [s for s in p["universe"] if s not in first]
        if never:
            notes.append("never held: " + ", ".join(never))
        if relaxed:
            notes.append(f"max_weight was raised to 1/n in {relaxed} month(s) with too few funds")
        if unsolved:
            warnings.append(f"{len(unsolved)} of {len(log)} months not solved and set to inverse volatility "
                            f"(first: {unsolved[0]})")
        notes.append("before tax; `sharpe` uses a zero rate, `sharpe_excess` is over T-bills")
        frames = {"weights": frame.rename_axis("date").reset_index(), "rebalances": log,
                  "benchmarks": pd.DataFrame({**bench, CASH: cash}).rename_axis("date").reset_index()}
        return EngineResult(equity=equity, metrics=metrics, notes=notes, warnings=warnings, frames=frames)

    @staticmethod
    def _benchmark(wide, weights, days, p):
        """The benchmark's curve on exactly `days`, rebalanced on the strategy's schedule, or (None, why)."""
        import pandas as pd

        missing = [s for s in weights if s not in wide]
        if missing:
            return None, f"no prices for {', '.join(missing)}"
        px = wide[[*weights, CASH]].ffill(limit=5).reindex(days)
        begin = days[1]  # the strategy's first trade day; days[0] is the day before it
        late = [s for s in weights if pd.isna(px[s].iloc[0])]
        if late:
            return None, f"{', '.join(late)} has no price on {begin.date()}"
        if px[list(weights)].isna().any().any():
            return None, "its prices stop inside the period"
        w = pd.Series(weights, dtype=float)
        trades = {begin: w, **{t: w for _, t in alloc.schedule(days, p["rebalance"], p["lag"]) if t > begin}}
        return alloc.simulate(px, trades, p["cost_bps"], p["loan_spread_bps"], p["account"], p["band"])[0], ""
