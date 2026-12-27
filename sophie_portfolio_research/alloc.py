"""The allocation steps and the simulation, on plain pandas frames (no SOPHIE imports, so each is testable alone).

A decision on day t sees `px` up to and including t:
    select (SELECTORS) -> weight (WEIGHTERS, skfolio) -> trend filter -> volatility target
and trades at the close `lag` days later (`simulate`). To add a method, add a function to its registry.
"""

from __future__ import annotations

import math

DAYS = 252
MIN_COVER = 0.98  # share of the lookback a fund must have prices for


class Unsolved(RuntimeError):
    """The optimizer found no answer for this month."""


# ---- 1 select ----------------------------------------------------------------------------------

def _all(month_ends, p):
    return list(month_ends.columns)


def _momentum(month_ends, p):
    """Top N by return over `months`, leaving out the last `skip` months."""
    score = month_ends.iloc[-1 - p["skip"]] / month_ends.iloc[-1 - p["months"]] - 1.0
    return list(score.sort_values(ascending=False, kind="stable").index[: p["top"]])


def _dip(month_ends, p):
    """Buy the dip in winners: of the better half by momentum (as above), the N with the worst last `skip` months."""
    score = month_ends.iloc[-1 - p["skip"]] / month_ends.iloc[-1 - p["months"]] - 1.0
    half = score.sort_values(ascending=False, kind="stable").index[: max(p["top"], (len(score) + 1) // 2)]
    recent = month_ends[half].iloc[-1] / month_ends[half].iloc[-1 - p["skip"]] - 1.0
    return list(recent.sort_values(kind="stable").index[: p["top"]])


SELECTORS = {"all": _all, "momentum": _momentum, "dip": _dip}
SELECT_DEFAULTS = {"all": {}, "momentum": {"top": 3, "months": 12, "skip": 1}, "dip": {"top": 3, "months": 12, "skip": 1}}


# ---- 2 weight ----------------------------------------------------------------------------------

def _prior(p):
    """Shrunk estimates over the lookback; with a half_life, a day that many days ago counts half as much as today."""
    from skfolio.moments import EWCovariance, EWMu, LedoitWolf, ShrunkMu
    from skfolio.prior import EmpiricalPrior

    if p.get("half_life"):
        return EmpiricalPrior(covariance_estimator=EWCovariance(half_life=p["half_life"]),
                              mu_estimator=EWMu(half_life=p["half_life"]))
    return EmpiricalPrior(covariance_estimator=LedoitWolf(), mu_estimator=ShrunkMu())


def _fit(model, rets):
    import pandas as pd

    try:
        model.fit(rets)
        w = pd.Series(model.weights_, index=rets.columns, dtype=float)
    except Exception as exc:  # noqa: BLE001 - solver and feasibility errors differ by method; the caller counts them
        raise Unsolved(f"{type(exc).__name__}: {str(exc)[:160]}") from None
    if not math.isfinite(w.sum()) or abs(w.sum() - 1.0) > 1e-3:
        raise Unsolved("weights do not add up to 1")
    return w.clip(lower=0) / w.clip(lower=0).sum()


def _equal(rets, p):
    import pandas as pd

    return pd.Series(1.0 / rets.shape[1], index=rets.columns)


def _inverse_vol(rets, p):
    from skfolio.optimization import InverseVolatility

    return _fit(InverseVolatility(prior_estimator=_prior(p)), rets)


def _risk_parity(rets, p):
    from skfolio.optimization import RiskBudgeting

    return _fit(RiskBudgeting(prior_estimator=_prior(p), max_weights=p["cap"]), rets)


def _min_variance(rets, p):
    from skfolio.optimization import MeanRisk

    return _fit(MeanRisk(prior_estimator=_prior(p), max_weights=p["cap"]), rets)


def _mean_variance(rets, p):
    from skfolio.optimization import MeanRisk, ObjectiveFunction

    return _fit(MeanRisk(objective_function=ObjectiveFunction.MAXIMIZE_RATIO, prior_estimator=_prior(p),
                         max_weights=p["cap"], risk_free_rate=p["rf"]), rets)


def _hrp(rets, p):
    from skfolio.optimization import HierarchicalRiskParity

    return _fit(HierarchicalRiskParity(prior_estimator=_prior(p), max_weights=p["cap"]), rets)


WEIGHTERS = {"equal": _equal, "inverse_vol": _inverse_vol, "risk_parity": _risk_parity, "min_variance": _min_variance,
             "mean_variance": _mean_variance, "hrp": _hrp}
CAPPED = ("risk_parity", "min_variance", "mean_variance", "hrp")  # the ones that take max_weight
METHODS = ("fixed", *WEIGHTERS)


# ---- the decision ------------------------------------------------------------------------------

def decide(px, p, info: dict | None = None):
    """Target weights on px's last day, from px alone (px: wide closes with a CASH column). The rest (1 - sum) is
    cash, or a loan when the sum is above 1. None when no fund can be held yet."""
    import pandas as pd

    info = {} if info is None else info
    funds, cash = px.drop(columns="CASH"), px["CASH"]
    if p["method"] == "fixed":
        w = pd.Series(p["weights"], dtype=float)
        names = list(w.index)
        if funds[names].iloc[-1].isna().any():
            return None
    months = max(p["trend_months"] - 1, p["select"].get("months", 0))
    ends = funds.groupby(funds.index.to_period("M")).last()
    look = funds.iloc[-(p["lookback"] + 1):]
    if p["method"] != "fixed":
        ok = look.notna().mean() >= MIN_COVER
        ok &= look.iloc[-1].notna() & (len(look) == p["lookback"] + 1)
        if months:
            ok &= ends.iloc[-1 - months].notna() if len(ends) > months else False
        names = list(ok.index[ok])
        if not names:
            return None
        names = SELECTORS[p["select"]["by"]](ends[names], p["select"])
        rets = look[names].pct_change(fill_method=None).iloc[1:].dropna()  # a made-up 0% day would look like calm
        rf = float((cash.iloc[-1] / cash.iloc[-len(look)]) ** (1 / (len(look) - 1)) - 1)
        cap = max(p["max_weight"], 1.0 / len(names))
        if cap > p["max_weight"] and p["method"] in CAPPED:
            info["cap_relaxed"] = True  # too few funds for the cap: 1/n is the lowest that can add up to 100%
        if len(names) == 1:
            w = pd.Series(1.0, index=names)
        else:
            try:
                w = WEIGHTERS[p["method"]](rets, {"cap": min(cap, 1.0), "rf": rf, "half_life": p["half_life"]})
            except Unsolved as exc:
                info["unsolved"] = str(exc)
                w = _inverse_vol(rets, p)
    elif months and (len(ends) <= months or ends[names].iloc[-1 - months].isna().any()):
        return None
    if p["trend_months"]:
        w = w.where(ends[names].iloc[-1] > ends[names].iloc[-p["trend_months"]:].mean(), 0.0)
    if p["vol_target"] and w.sum() > 0:
        r = funds[names].iloc[-(p["vol_lookback"] + 1):].pct_change(fill_method=None).iloc[1:].fillna(0.0)
        vol = float((r * w).sum(axis=1).std(ddof=1)) * math.sqrt(DAYS)
        w = w * (min(p["vol_target"] / vol, p["max_leverage"] / w.sum()) if vol > 0 else 1.0)
    return w


def schedule(dates, rebalance: str, lag: int):
    """(decision day, trade day) for each finished month (M) or quarter (Q). The last, unfinished one is left out."""
    import pandas as pd

    s = pd.Series(range(len(dates)), index=dates)
    last = s.groupby(dates.to_period(rebalance)).last().iloc[:-1]
    return [(dates[i], dates[i + lag]) for i in last if i + lag < len(dates)]


# ---- the simulation ----------------------------------------------------------------------------

def simulate(px, targets: dict, cost_bps, loan_spread_bps: float = 100.0, account: float = 1.0, band: float = 0.0):
    """Daily account value from the day before the first trade. targets: {trade day: weights}. Trades happen at that
    day's close, so new weights earn from the next day; holdings drift in between; costs are on what is traded; cash
    earns CASH and a loan pays CASH plus the spread. cost_bps: a number, or {symbol: bps} with "default" for the rest.
    band: when no fund is further than this from its target, the whole rebalance is skipped. Returns (equity, per-trade table of turnover and cost)."""
    import numpy as np
    import pandas as pd

    names = [c for c in px.columns if c != "CASH"]
    first = px.index.get_loc(min(targets))
    days = px.index[max(first - 1, 0):]
    r = px[names].pct_change(fill_method=None).reindex(days).fillna(0.0).to_numpy()
    rc = px["CASH"].pct_change(fill_method=None).reindex(days).fillna(0.0).to_numpy()
    spread = loan_spread_bps / 1e4 / DAYS
    bps = cost_bps if isinstance(cost_bps, dict) else {"default": cost_bps}
    cost_rate = np.array([bps.get(n, bps["default"]) for n in names]) / 1e4
    hold, cash = np.zeros(len(names)), account
    values, log = [], []
    for i, day in enumerate(days):
        if i:
            hold = hold * (1.0 + r[i])
            cash *= 1.0 + rc[i] + (spread if cash < 0 else 0.0)
        w = targets.get(day)
        if w is not None:
            value = hold.sum() + cash
            want = w.reindex(names).fillna(0.0).to_numpy()
            move = np.abs(want * value - hold)
            if log and move.max() <= band * value:
                move = move * 0.0
            else:
                cost = float((move * cost_rate).sum())
                hold = want * (value - cost)
                cash = value - cost - hold.sum()
            traded, cost = move.sum(), float((move * cost_rate).sum())
            log.append({"date": day, "traded": traded / value, "cost": cost / value, "invested": float(want.sum())})
        values.append(hold.sum() + cash)
    return pd.Series(values, index=pd.DatetimeIndex(days, name="date")), pd.DataFrame(log)


# ---- the numbers -------------------------------------------------------------------------------

def mean_t(x) -> float | None:
    """t of the mean of daily figures, allowing for days that move together (Newey-West, the usual lag for the length).
    Not for overlapping multi-month outcomes: there it finds "significance" in noise about twice as often as it should."""
    x = x.to_numpy(dtype=float)
    n, e = len(x), x - x.mean()
    lags = min(int(4 * (n / 100) ** (2 / 9)), n - 1)
    var = (e @ e + 2 * sum((1 - k / (lags + 1)) * (e[k:] @ e[:-k]) for k in range(1, lags + 1))) / n
    return float(x.mean() / math.sqrt(var / n)) if var > 1e-20 else None


def longest_fall_years(equity) -> float:
    """The longest time from a high until that high was passed again, or until the end."""
    highs = equity.index[equity >= equity.cummax()]
    ends = [*highs[1:], equity.index[-1]]
    return max((b - a).days for a, b in zip(highs, ends, strict=True)) / 365.25


def summary(equity, cash, spy=None) -> dict:
    """Return a year, volatility, Sharpe and Sortino over T-bills, worst fall and longest fall, Calmar (return over T-bills
    against the worst fall); beside `spy`: beta, correlation, lead, tracking risk, information ratio and the lead's t."""
    r = equity.pct_change(fill_method=None).dropna()
    if len(r) < 2:
        return {}
    ex = r - cash.reindex(equity.index).ffill().pct_change(fill_method=None).reindex(r.index).fillna(0.0)
    years = (equity.index[-1] - equity.index[0]).days / 365.25
    down = math.sqrt(float((ex.clip(upper=0) ** 2).mean()))
    out = {"return_a_year": float((equity.iloc[-1] / equity.iloc[0]) ** (1 / years) - 1),
           "volatility": float(r.std(ddof=1) * math.sqrt(DAYS)),
           "sharpe_excess": float(ex.mean() / ex.std(ddof=1) * math.sqrt(DAYS)) if ex.std(ddof=1) > 0 else 0.0,
           "sortino_excess": float(ex.mean() / down * math.sqrt(DAYS)) if down > 0 else None,
           "worst_fall": float((equity / equity.cummax() - 1).min()),
           "longest_fall_years": longest_fall_years(equity)}
    out["calmar_excess"] = float(ex.mean() * DAYS / -out["worst_fall"]) if out["worst_fall"] < 0 else None
    if spy is not None:
        s = spy.pct_change(fill_method=None).reindex(r.index)
        if s.std(ddof=1) > 0 and r.std(ddof=1) > 0:
            out.update(beta_to_spy=float(r.cov(s) / s.var(ddof=1)), corr_to_spy=float(r.corr(s)))
            lead = (r - s).dropna()
            risk = float(lead.std(ddof=1) * math.sqrt(DAYS))
            if risk > 1e-9:
                out.update(lead_on_spy=float(lead.mean() * DAYS), tracking_risk=risk,
                           information_ratio=float(lead.mean() * DAYS / risk), lead_t=mean_t(lead))
    return out
