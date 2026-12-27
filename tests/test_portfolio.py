"""Offline tests on made-up prices: each step, no look-ahead, costs, the panel's merge, and a full run through SOPHIE's
own runner and store."""

from __future__ import annotations

import math

import numpy as np
import pandas as pd
import pytest
from sophie_code.quant import runner
from sophie_code.quant.home import QuantHome
from sophie_code.quant.store import RunStore

from sophie_portfolio_research import alloc, panel
from sophie_portfolio_research.engine import EtfAllocEngine, settle
from sophie_portfolio_research.report import report
from sophie_portfolio_research.universe import CASH, FUNDS, SETS, resolve

SYMS = ["SPY", "IEF", "GLD", "EFA"]
NOW = pd.Timestamp("2021-12-31 20:00", tz="America/New_York")


def prices(n=1000, seed=0, vols=(0.012, 0.004, 0.009, 0.013)):
    rng = np.random.default_rng(seed)
    idx = pd.bdate_range("2018-01-01", periods=n)
    r = rng.normal(0.0003, 1, (n, len(SYMS))) * np.array(vols)
    px = pd.DataFrame(100 * np.cumprod(1 + r, axis=0), index=idx, columns=SYMS)
    px[CASH] = 1.0001 ** np.arange(n)
    return px


def params(**kw):
    p, errors = settle({"universe": SYMS, **kw})
    assert not errors, errors
    return p


@pytest.fixture
def home(tmp_path):
    """A SOPHIE home with the made-up panel synced into it."""
    h = QuantHome(tmp_path / "quant", tmp_path / "data", tmp_path / "python")
    px = prices()

    def fetch(symbols):
        return px[SYMS].assign(**{panel.TBILL: 2.0})

    panel.sync(h, fetch=fetch, symbols=SYMS, now=NOW)
    return h


def test_sets_name_known_funds():
    assert all(s in FUNDS for names in SETS.values() for s in names)
    assert resolve(["core", "spy", "ewj"])[-1] == "EWJ" and len(resolve(["core", "spy"])) == len(SETS["core"])


@pytest.mark.parametrize("method", list(alloc.WEIGHTERS))
def test_every_method_gives_full_long_only_weights(method):
    info = {}
    w = alloc.decide(prices(), params(method=method), info)
    assert abs(w.sum() - 1) < 1e-6 and (w >= 0).all() and "unsolved" not in info


def test_risk_methods_prefer_the_calm_fund_and_respect_the_cap():
    for method in ("inverse_vol", "risk_parity", "min_variance"):
        assert alloc.decide(prices(), params(method=method)).idxmax() == "IEF"
    assert alloc.decide(prices(), params(method="min_variance", max_weight=0.4)).max() <= 0.4 + 1e-6


def test_mean_variance_with_no_positive_return_falls_back_and_says_so():
    px = prices()
    px[SYMS] = px[SYMS].mul(0.995 ** np.arange(len(px)), axis=0)
    info = {}
    w = alloc.decide(px, params(method="mean_variance"), info)
    assert "unsolved" in info and abs(w.sum() - 1) < 1e-6


def test_momentum_picks_the_winner_and_skips_the_last_month():
    px = prices(vols=(0.001,) * 4)
    px["GLD"] *= np.linspace(1, 3, len(px))
    px.loc[px.index[-15]:, "EFA"] *= 5  # jumped this month only: the skipped month
    w = alloc.decide(px, params(select={"by": "momentum", "top": 1}))
    assert list(w.index) == ["GLD"]


def test_trend_sends_a_falling_fund_to_cash_without_refilling():
    px = prices(vols=(0.0001,) * 4)
    px["EFA"] *= np.linspace(2, 1, len(px))
    w = alloc.decide(px, params(trend_months=10))
    assert w["EFA"] == 0 and w.sum() == pytest.approx(0.25 * (w > 0).sum())


def test_vol_target_scales_down_and_borrows_only_when_allowed():
    px = prices()
    assert alloc.decide(px, params(vol_target=0.02)).sum() < 0.5
    assert alloc.decide(px, params(vol_target=0.9)).sum() == pytest.approx(1.0)
    assert alloc.decide(px, params(vol_target=0.9, max_leverage=2.0)).sum() == pytest.approx(2.0)


def test_a_fund_joins_only_with_a_full_lookback():
    px = prices()
    px.loc[px.index[:900], "GLD"] = np.nan
    assert "GLD" not in alloc.decide(px, params()).index
    assert "GLD" in alloc.decide(px, params(lookback=60)).index


def test_schedule_trades_after_the_decision_and_leaves_out_the_unfinished_month():
    days = pd.bdate_range("2021-01-01", "2021-04-15")
    s = alloc.schedule(days, "M", 1)
    assert [(a.strftime("%m-%d"), b.strftime("%m-%d")) for a, b in s] == [
        ("01-29", "02-01"), ("02-26", "03-01"), ("03-31", "04-01")]


def test_simulation_by_hand():
    idx = pd.bdate_range("2021-01-04", periods=4)
    px = pd.DataFrame({"A": [100, 110, 121, 121.0], "B": [50, 50, 50, 25.0], CASH: 1.0}, index=idx)
    half = pd.Series({"A": 0.5, "B": 0.5})
    eq, log = alloc.simulate(px, {idx[1]: half, idx[2]: half}, cost_bps=100)
    # bought at day 1's close (day 1's +10% is not earned), 1% on 1.0 traded
    assert eq.iloc[0] == 1 and eq.iloc[1] == pytest.approx(0.99)
    before = 0.495 * 1.1 + 0.495
    traded = 2 * (0.495 * 1.1 - before / 2)
    assert log["traded"].iloc[1] == pytest.approx(traded / before)
    after = before - traded * 0.01
    assert eq.iloc[2] == pytest.approx(after) and eq.iloc[3] == pytest.approx(after * 0.75)


def test_cash_earns_and_a_loan_costs():
    idx = pd.bdate_range("2021-01-04", periods=253)
    px = pd.DataFrame({"A": 1.0, CASH: 1.0001 ** np.arange(253)}, index=idx)
    idle, _ = alloc.simulate(px, {idx[0]: pd.Series({"A": 0.0})}, 0)
    loan, _ = alloc.simulate(px, {idx[0]: pd.Series({"A": 2.0})}, 0, loan_spread_bps=100)
    assert idle.iloc[-1] == pytest.approx(1.0001 ** 252)
    assert loan.iloc[-1] == pytest.approx(2 - (1.0001 + 0.01 / 252) ** 252)


def test_later_prices_never_change_earlier_weights(home):
    from sophie_code.quant import datasets
    from sophie_code.quant.spec import Spec

    ds = datasets.get(home, "etf_bars")
    p = {"universe": SYMS, "method": "mean_variance", "trend_months": 6, "vol_target": 0.05,
         "select": {"by": "momentum", "top": 3}}
    full = EtfAllocEngine(home).run(Spec("etf_alloc", "etf_bars", p), ds, None)
    cut = EtfAllocEngine(home).run(Spec("etf_alloc", "etf_bars", p, end="2020-10-15"), ds, None)
    a, b = (r.frames["weights"].set_index("date") for r in (full, cut))
    assert len(b) > 10
    pd.testing.assert_frame_equal(a.loc[b.index, b.columns], b)
    common = cut.equity.index
    pd.testing.assert_series_equal(full.equity[common], cut.equity)


def test_a_run_through_sophies_runner_and_the_report(home):
    spec = {"name": "rp", "engine": "etf_alloc", "data": "etf_bars", "oos_start": "2021-01-04",
            "params": {"universe": SYMS, "method": "risk_parity"}}
    run = runner.run_spec(home, spec)
    m = run["metrics"]
    assert m["out_of_sample"]["start"] == "2021-01-04" and m["benchmark SPY"]["volatility"] > m["ann_vol"]
    assert 0 < m["beta_to_spy"] < 1 and m["turnover_a_year"] < 1
    assert runner.run_spec(home, spec)["cached"]
    text = report(RunStore(home), run["run_id"][:8])
    assert "out of sample" in text and "| 60/40 |" in text and "Last weights" in text


def test_the_same_mix_as_a_benchmark_gives_the_same_curve(home):
    run = runner.run_spec(home, {"engine": "etf_alloc", "data": "etf_bars",
                                 "params": {"method": "fixed", "weights": {"SPY": 0.6, "IEF": 0.4}}})
    b = RunStore(home).frame(run["run_id"], "benchmarks").set_index("date")["60/40"]
    np.testing.assert_allclose(RunStore(home).equity(run["run_id"]).to_numpy(), b.to_numpy())


def test_bad_specs_are_refused_with_the_reason(home):
    def problems(**p):
        return " ".join(runner.check_spec(home, {"engine": "etf_alloc", "data": "etf_bars",
                                                 "params": {"universe": SYMS, **p}}))

    assert problems() == ""
    assert "unknown params" in problems(lookbak=5)
    assert "ZZZ" in problems(universe=["SPY", "ZZZ"])
    assert "max_weight works with" in problems(max_weight=0.3)
    assert "whole number" in problems(lag=1.5)
    assert "cost_bps must be" in problems(cost_bps={"SPY": 3})
    assert "weights must be" in problems(method="fixed", universe="core")
    assert "unknown keys" in problems(select={"by": "momentum", "topp": 2})
    assert "more than 1" in problems(benchmarks={"x": {"SPY": 1.5}})


def test_sync_keeps_a_failed_symbol_and_refuses_an_empty_download(home):
    px = prices()
    m = panel.sync(home, fetch=lambda s: px[["SPY", "IEF", "EFA"]].assign(**{panel.TBILL: 2.0}), symbols=SYMS, now=NOW)
    assert not m["ok"] and "GLD" in m["spans"] and any(p.startswith("GLD: not downloaded") for p in m["problems"])
    f = panel.folder(home) / "bars.parquet"
    before = f.read_bytes()
    with pytest.raises(RuntimeError, match="unchanged"):
        panel.sync(home, fetch=lambda s: px[[]], symbols=SYMS, now=NOW)
    assert f.read_bytes() == before
    assert "GLD" in panel.status(home)


def test_todays_bar_waits_for_the_close_and_cash_uses_the_day_before():
    px = prices(5)
    last = px.index[-1]
    open_ = pd.Timestamp(last.date()).tz_localize("America/New_York") + pd.Timedelta(hours=11)
    assert panel.finished_days(px, open_).index[-1] < last
    assert panel.finished_days(px, open_ + pd.Timedelta(hours=8)).index[-1] == last
    y = pd.Series([3.65, 7.30, 0.0], index=pd.to_datetime(["2021-01-01", "2021-01-04", "2021-01-05"]))
    c = panel.cash_index(y, y.index)
    earned = [365 * q / (360 - 91 * q) for q in (0.0365, 0.0730)]  # a bill at 3.65% discount returns 3.74%
    assert earned[0] == pytest.approx(0.03735, abs=1e-5)
    assert c.iloc[1] == pytest.approx(1 + earned[0] * 3 / 365) and c.iloc[2] / c.iloc[1] == pytest.approx(1 + earned[1] / 365)


def test_summary_of_a_steady_curve():
    idx = pd.bdate_range("2020-01-01", periods=500)
    r = pd.Series(np.where(np.arange(500) % 2, 0.01, -0.005), index=idx)
    s = alloc.summary((1 + r).cumprod(), pd.Series(1.0, index=idx))
    x = r.iloc[1:]
    assert s["sharpe_excess"] == pytest.approx(x.mean() / x.std() * math.sqrt(252))
    assert s["sortino_excess"] == pytest.approx(x.mean() / math.sqrt((x.clip(upper=0) ** 2).mean()) * math.sqrt(252))
    assert s["worst_fall"] == pytest.approx(-0.005)


def test_the_lead_on_spy_and_the_longest_fall():
    idx = pd.bdate_range("2020-01-01", periods=1500)
    rng = np.random.default_rng(3)
    s = pd.Series(rng.normal(0.0004, 0.01, 1500), index=idx)
    lead = pd.Series(rng.normal(0.0004, 0.004, 1500), index=idx)
    m = alloc.summary((1 + s + lead).cumprod(), pd.Series(1.0, index=idx), (1 + s).cumprod())
    x = lead.iloc[1:]
    assert m["information_ratio"] == pytest.approx(x.mean() / x.std() * math.sqrt(252))
    assert m["lead_t"] == pytest.approx(x.mean() / x.std() * math.sqrt(len(x)), rel=0.15)  # independent days: near the plain t
    same = alloc.summary((1 + s).cumprod(), pd.Series(1.0, index=idx), (1 + s).cumprod())
    assert "information_ratio" not in same
    eq = pd.Series([1, 2, 1, 1.5, 2.1, 2.0], index=pd.to_datetime(["2020-01-01", "2021-01-01", "2021-06-01", "2022-01-01", "2023-01-01",
                                                                  "2023-02-01"]))
    assert alloc.longest_fall_years(eq) == pytest.approx(2, abs=0.01)


def test_mean_t_allows_for_days_that_move_together():
    rng = np.random.default_rng(4)
    z = pd.Series(np.repeat(rng.normal(0.1, 1, 400), 5))  # every figure five times: a fifth of the evidence
    assert alloc.mean_t(z) < 0.75 * z.mean() / z.std() * math.sqrt(len(z))


def test_a_band_skips_small_trades_and_costs_differ_by_fund():
    idx = pd.bdate_range("2021-01-04", periods=5)
    px = pd.DataFrame({"A": [100, 100, 102, 102, 150.0], "B": 50.0, CASH: 1.0}, index=idx)
    half = pd.Series({"A": 0.5, "B": 0.5})
    trades = {idx[1]: half, idx[2]: half, idx[4]: half}
    _, log = alloc.simulate(px, trades, {"default": 10, "B": 100}, band=0.03)
    assert log["traded"].iloc[0] == 1 and log["cost"].iloc[0] == pytest.approx(0.5 * 0.001 + 0.5 * 0.01)
    assert log["traded"].iloc[1] == 0 and log["cost"].iloc[1] == 0 and log["traded"].iloc[2] > 0.1
    pd.testing.assert_series_equal(alloc.simulate(px, trades, 7)[0], alloc.simulate(px, trades, {"default": 7})[0])


def test_missing_days_are_left_out_not_counted_as_calm():
    px = prices()
    px.loc[px.index[-253:-248], "GLD"] = np.nan  # just inside MIN_COVER
    got = alloc.decide(px, params(method="inverse_vol"))
    pd.testing.assert_series_equal(got, alloc.decide(px.iloc[-248:], params(method="inverse_vol", lookback=247)))


def test_the_note_names_every_fund_that_joined_late(home):
    from sophie_code.quant import datasets
    from sophie_code.quant.spec import Spec

    f = panel.folder(home) / "bars.parquet"
    d = pd.read_parquet(f)
    d[(d["symbol"] != "GLD") | (d["date"] >= "2018-06-01")].to_parquet(f)  # before the first trade, too late to be in it
    run = EtfAllocEngine(home).run(Spec("etf_alloc", "etf_bars", {"universe": SYMS}), datasets.get(home, "etf_bars"), None)
    assert run.equity.index[0] > pd.Timestamp("2018-06-01") and any("joined after" in n and "GLD 2018-06-01" in n for n in run.notes)


def test_sophie_finds_the_plugin_and_the_engine(tmp_path):
    from types import SimpleNamespace

    from sophie_code.quant import engines

    from sophie_portfolio_research.plugin import load

    assert engines.get("etf_alloc").available()[0]
    assert "risk_parity" in engines.get("etf_alloc").guide()
    plug = load(SimpleNamespace(settings=SimpleNamespace(home=tmp_path, quant_data_dir=None, qlib_python=None)))
    tools = {t.name: t for t in plug.tools}
    assert set(plug.ask_before) <= set(tools)
    assert "etf_panel_sync" in tools["etf_panel_status"].invoke({})
    assert "Error" in tools["allocation_report"].invoke({"run_id": "nope"})


def test_half_life_follows_the_recent_past():
    px = prices(vols=(0.01,) * 4)
    calm = px.index[-60:]
    px.loc[calm, "GLD"] = px["GLD"].iloc[-61] * (1 + 0.0001 * np.arange(1, 61) + 0.0001 * (np.arange(60) % 2))
    even, recent = (alloc.decide(px, params(method="inverse_vol", half_life=h))["GLD"] for h in (0, 20))
    assert recent > even + 0.1


def test_dip_takes_the_winner_that_just_fell_not_the_loser():
    px = prices(vols=(0.0001,) * 4)
    px["SPY"] *= np.linspace(1, 3, len(px))
    px["GLD"] *= np.linspace(1, 3.2, len(px))
    px["IEF"] *= np.linspace(3, 1, len(px))
    month = px.index.to_period("M") == px.index[-1].to_period("M")
    px.loc[month, ["GLD", "IEF"]] *= 0.9  # both fell this month; only GLD was a winner
    assert list(alloc.decide(px, params(select={"by": "dip", "top": 1})).index) == ["GLD"]
    assert params(select={"by": "dip"})["select"]["months"] == 12
    assert "skip of at least 1" in " ".join(settle({"universe": SYMS, "select": {"by": "dip", "skip": 0}})[1])
