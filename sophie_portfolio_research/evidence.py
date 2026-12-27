"""Is a ranking rule better than luck? Plain pandas, monthly returns in, one column an asset; month d's signal uses data to d.

    top -> book -> shuffled   the rule's book against random books with the same number of names, weights and turnover
    rank_ic                   does the signal rank the next month? (never overlapping outcomes: average the signal instead)
    pool -> verdict           one monthly series over all fresh places, its t and deflated Sharpe, and the grade
"""

from __future__ import annotations

MONTHS = 12


def top(score, frac: float = 0.2):
    """Equal weights on the best `frac` of the assets that have a score, month by month."""
    n = (score.notna().sum(axis=1) * frac).round()
    pick = score.rank(axis=1, ascending=False, method="first").le(n, axis=0) & score.notna()
    return pick.div(pick.sum(axis=1).where(lambda s: s > 0), axis=0)


def _returns(w, r, cost):
    """Book returns for weights w (months x assets) decided at each month's end; r is the following month's return. An
    asset without a next return is dropped from that month and the rest scaled up."""
    import numpy as np

    has = np.isfinite(r)
    r0 = np.where(has, r, 0.0)
    w = np.nan_to_num(w)
    total = w.sum(axis=1, keepdims=True)
    drift = w * (1 + r0)
    size = drift.sum(axis=1, keepdims=True)
    drift = np.divide(drift, size, out=np.zeros_like(drift), where=size > 0)
    before = np.vstack([np.zeros((1, w.shape[1])), drift[:-1]])
    traded = np.abs(np.divide(w, total, out=np.zeros_like(w), where=total > 0) - before).sum(axis=1)
    live = np.where(has, w, 0.0).sum(axis=1)
    with np.errstate(invalid="ignore", divide="ignore"):
        out = (w * r0).sum(axis=1) / live - cost * traded
    return np.where(live > 0, out, np.nan), traded


def book(weights, returns, hold: int = 1, cost: float = 0.001):
    """(monthly return after costs, share traded), dated by the month earned. Bought in `hold` parts, each kept `hold` months."""
    import pandas as pd

    w = (weights.rolling(hold).mean() if hold > 1 else weights).reindex(columns=returns.columns)
    r, traded = _returns(w.to_numpy(float), returns.shift(-1).to_numpy(float), cost)
    return pd.Series(r, returns.index).shift(1), pd.Series(traded, returns.index)


def shuffled(weights, returns, hold: int = 1, cost: float = 0.001, n: int = 1000, seed: int = 0, choices=None):
    """`n` random books, one column each: the rule's own weights handed to assets in a random order that is kept through
    time, so the number of names, the weights and the holding times are the rule's and only the choice is luck. Each
    month the order runs over the assets the rule could have picked (`choices`, True or False; default: those with a return)."""
    import numpy as np
    import pandas as pd

    rng = np.random.default_rng(seed)
    r = returns.shift(-1).to_numpy(float)
    alive = (returns.notna() if choices is None else choices.reindex(columns=returns.columns)).to_numpy(bool)
    empty = weights.isna().all(axis=1).to_numpy()
    w = np.nan_to_num(weights.reindex(columns=returns.columns).to_numpy(float))
    out = {}
    for k in range(n):
        order = rng.permutation(w.shape[1])
        s = np.zeros_like(w)
        for i in range(len(w)):
            a = np.flatnonzero(alive[i])
            s[i, order[np.isin(order, a, assume_unique=True)]] = w[i, a]
        s[empty] = np.nan
        x = pd.DataFrame(s)
        out[k] = _returns((x.rolling(hold).mean() if hold > 1 else x).to_numpy(), r, cost)[0]
    return pd.DataFrame(out, index=returns.index).shift(1)


def rank_ic(signal, returns, hold: int = 1):
    """Rank correlation of the signal, averaged over the last `hold` months, with the next month's return."""
    s = signal.rolling(hold).mean() if hold > 1 else signal
    return s.corrwith(returns.shift(-1), axis=1, method="spearman").shift(1)


def pool(places: dict):
    """One monthly series: the average over the places that have a figure that month, so shared months count once."""
    import pandas as pd

    return pd.concat(places, axis=1).mean(axis=1).dropna()


def verdict(places: dict, first_seen: float, trials: int) -> dict:
    """places: {name: monthly lead over random books, fresh data only}; first_seen: the lead a year where the rule was
    found; trials: every rule sent to the fresh data. A place counts only if its later half is
    positive too, so an effect that has died cannot live on its early years. Grade before the checks on costs and overfitting."""
    from sophie_code.quant.metrics import dsr

    from sophie_portfolio_research.alloc import mean_t

    lead = {k: float(v.dropna().mean() * MONTHS) for k, v in places.items()}
    x = pool(places)
    d = dsr(x, trials)
    later = {k: float(v.dropna().iloc[len(v.dropna()) // 2:].mean() * MONTHS) for k, v in places.items()}
    sign = all(v > 0 for v in (*lead.values(), *later.values()))
    third = all(v >= first_seen / 3 for v in lead.values())
    grade = "dropped" if not sign else "candidate" if third and d is not None and d >= 0.95 else "lead"
    return {"grade": grade, "lead": lead, "later_half": later, "pooled_lead": float(x.mean() * MONTHS), "pooled_t": mean_t(x), "dsr": d,
            "a_third_everywhere": third, "months": len(x)}
