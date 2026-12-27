"""The method's tools on made-up returns with a known answer."""

import numpy as np
import pandas as pd
import pytest

from sophie_portfolio_research import evidence as ev


def world(edge=0.0, months=480, assets=30, seed=0):
    """(returns, signal known the month before); `edge` a month for one point of signal."""
    rng = np.random.default_rng(seed)
    idx = pd.date_range("1980-01-31", periods=months, freq="ME")
    s = pd.DataFrame(rng.normal(size=(months, assets)), idx).rolling(6, min_periods=1).mean() * 6**0.5
    r = pd.DataFrame(rng.normal(0.01, 0.05, (months, assets)), idx) + edge * s.shift(1).fillna(0)
    return r, s


def test_book_by_hand_with_costs_and_a_missing_return():
    idx = pd.date_range("2020-01-31", periods=3, freq="ME")
    r = pd.DataFrame({"A": [0.0, 0.10, np.nan], "B": [0.0, 0.0, 0.20]}, idx)
    w = pd.DataFrame({"A": [0.5, 0.5, 0.5], "B": 0.5}, idx)
    out, traded = ev.book(w, r, cost=0.01)
    assert np.isnan(out.iloc[0]) and out.iloc[1] == pytest.approx(0.05 - 0.01)
    assert traded.iloc[1] == pytest.approx(2 * (0.55 / 1.05 - 0.5))
    assert out.iloc[2] == pytest.approx(0.20 - 0.01 * traded.iloc[1])  # A is gone: B alone earns


def test_the_signal_never_meets_its_own_month():
    r, _ = world()
    assert abs(ev.rank_ic(r, r).mean()) < 0.03  # this month's return says nothing here about the next
    assert (ev.book(ev.top(r), r, cost=0)[0] - r.mean(axis=1)).mean() < 0.003


@pytest.mark.parametrize("hold", [1, 6])
def test_shuffled_books_trade_like_the_rule_and_only_a_real_edge_beats_them(hold):
    for edge, lucky in ((0.0, True), (0.006, False)):
        r, s = world(edge)
        w = ev.top(s)
        got, traded = ev.book(w, r, hold)
        null = ev.shuffled(w, r, hold, n=60)
        above = (null.mean() < got.mean()).mean()
        assert (0.02 < above < 0.98) if lucky else above == 1
        same = ev.book(w.set_axis(r.columns[::-1], axis=1), r.set_axis(r.columns[::-1], axis=1), hold)
        assert same[1].iloc[20:].mean() == pytest.approx(traded.iloc[20:].mean(), rel=0.02)


def test_shuffled_books_hold_only_what_exists():
    r, s = world(assets=10)
    r.iloc[:240, :5] = np.nan
    r.iloc[:, 5:] = 0.01
    r.iloc[240:, :5] = -0.01
    s = s.where(r.notna())
    null = ev.shuffled(ev.top(s), r, cost=0, n=20)
    assert null.iloc[1:240].to_numpy() == pytest.approx(0.01) and null.iloc[245:].to_numpy().min() < 0


def test_pool_counts_a_shared_month_once_and_the_grades():
    rng = np.random.default_rng(1)
    a = pd.Series(rng.normal(0.004, 0.015, 600), pd.date_range("1930-01-31", periods=600, freq="ME"))
    assert len(ev.pool({"a": a, "b": a})) == 600
    twice, once = ev.verdict({"a": a, "b": a}, 0.04, 2), ev.verdict({"a": a}, 0.04, 2)
    assert twice["pooled_t"] == pytest.approx(once["pooled_t"]) and once["grade"] == "candidate"
    assert ev.verdict({"a": a, "b": -a}, 0.04, 2)["grade"] == "dropped"
    dead = a.where(a.index < a.index[300], a - a.iloc[300:].mean() - 0.0005)
    assert dead.mean() > 0 and ev.verdict({"a": dead}, 0.04, 2)["grade"] == "dropped"  # nothing left in the later half
    assert ev.verdict({"a": a}, 0.30, 2)["grade"] == "lead"  # far below a third of what was first seen
    assert ev.verdict({"a": a}, 0.04, 2)["dsr"] > ev.verdict({"a": a}, 0.04, 200)["dsr"]


def test_random_books_draw_only_from_what_the_rule_could_pick():
    r, s = world(assets=6)
    r.iloc[:] = [0.0, 0.0, 0.0, 0.05, 0.05, 0.05]
    could = pd.DataFrame([[True] * 3 + [False] * 3] * len(r), r.index)
    assert ev.shuffled(ev.top(s.where(could), 1 / 3), r, cost=0, n=20, choices=could).iloc[1:].to_numpy().max() == 0
