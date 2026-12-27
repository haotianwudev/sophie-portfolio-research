"""The fund price panel: one Parquet (date, symbol, close) of daily closes adjusted for dividends and splits, from
yfinance, registered with SOPHIE as the `bars` dataset `etf_bars`.

Yahoo restates every adjusted price after a dividend, so a sync downloads the whole history again (a few dozen
symbols). A symbol that fails keeps its rows from the last sync and is listed as a problem, never dropped silently.
CASH is a T-bill index built from ^IRX: it sits in the same file, so a run's id covers the cash return too.

    python -m sophie_portfolio_research.panel             # download, write, register
    python -m sophie_portfolio_research.panel --status
"""

from __future__ import annotations

import io
import json
from pathlib import Path

from sophie_portfolio_research.universe import CASH, FUNDS

DATASET = "etf_bars"
TBILL = "^IRX"
STALE_DAYS, BIG_MOVE = 7, 0.35


def folder(home) -> Path:
    return Path(home.data_dir) / "etf_panel"


def _yahoo(symbols: list[str]):
    """Wide daily closes, adjusted. Raises when nothing came back."""
    import yfinance as yf

    df = yf.download(symbols, period="max", auto_adjust=True, progress=False, threads=4)
    if df is None or not len(df):
        raise RuntimeError("Yahoo returned nothing (offline, or it is refusing requests); try again later")
    return df["Close"]


def finished_days(wide, now=None):
    """Drop today's bar while the US market may still be open (before 17:00 New York)."""
    import pandas as pd

    now = pd.Timestamp.now(tz="America/New_York") if now is None else now
    last = now.normalize().tz_localize(None)
    return wide[wide.index < last] if now.hour < 17 else wide[wide.index <= last]


def cash_index(yields, dates):
    """An index that earns the T-bill rate (percent a year) known on the day before, over the calendar days passed. ^IRX is
    quoted as a discount from face value on a 360-day year, so it is turned into the return on the price paid (13 weeks)."""
    y = yields.dropna().reindex(dates.union(yields.dropna().index)).ffill().reindex(dates).dropna() / 100.0
    y = 365 * y / (360 - 91 * y)
    gap = y.index.to_series().diff().dt.days.fillna(0)
    return (1.0 + y.shift(1).fillna(0) * gap / 365.0).cumprod()


def check(long) -> list[str]:
    """What a reader should know about the prices: symbols that stopped, one-day moves that look like errors."""
    out, newest = [], long["date"].max()
    for sym, g in long[long["symbol"] != CASH].groupby("symbol"):
        if (newest - g["date"].max()).days > STALE_DAYS:
            out.append(f"{sym}: last price {g['date'].max().date()}")
        r = g.set_index("date")["close"].pct_change()
        for d, v in r[r.abs() > BIG_MOVE].items():
            out.append(f"{sym}: {v:+.0%} on {d.date()}")
    return out


def sync(home, fetch=_yahoo, symbols=None, now=None) -> dict:
    """Download, merge with what is kept for symbols that failed, write the panel and its manifest, register it."""
    import pandas as pd
    from sophie_code.core.files import atomic_write, file_lock
    from sophie_code.quant import datasets

    symbols = list(symbols or FUNDS)
    wide = fetch([*symbols, TBILL])
    wide.index = pd.DatetimeIndex(wide.index).tz_localize(None).normalize()
    wide = finished_days(wide.sort_index(), now)
    got = [s for s in symbols if s in wide and wide[s].notna().any()]
    if not got:
        raise RuntimeError("no fund prices came back; the panel is unchanged")
    funds = wide[got].dropna(how="all")
    new = funds.rename_axis(index="date", columns="symbol").stack().dropna().rename("close").reset_index()
    if TBILL in wide and wide[TBILL].notna().any():
        cash = cash_index(wide[TBILL], funds.index)
        new = pd.concat([new, pd.DataFrame({"date": cash.index, "symbol": CASH, "close": cash.values})])
        got.append(CASH)
    d = folder(home)
    f, manifest = d / "bars.parquet", d / "manifest.json"
    with file_lock(f):
        kept: list[str] = []
        if f.is_file():
            old = pd.read_parquet(f)
            old = old[~old["symbol"].isin(got)]
            kept = sorted(old["symbol"].unique())
            new = pd.concat([new, old])
        if CASH not in set(new["symbol"]):
            raise RuntimeError("no T-bill yields (^IRX) came back, so there is no cash return; the panel is unchanged")
        new = new.sort_values(["symbol", "date"]).reset_index(drop=True)
        buf = io.BytesIO()
        new.to_parquet(buf, index=False)
        atomic_write(f, buf.getvalue())
        missing = [s for s in symbols if s not in set(new["symbol"])]
        problems = [f"{s}: not downloaded this time, older prices kept" for s in kept]
        problems += [f"{s}: no prices at all" for s in missing] + check(new)
        spans = {s: [str(g["date"].min().date()), str(g["date"].max().date())] for s, g in new.groupby("symbol")}
        m = {"ok": not (kept or missing), "synced_at": pd.Timestamp.now().isoformat(timespec="seconds"),
             "summary": f"{len(spans)} symbols to {new['date'].max().date()}" +
                        (f"; {len(problems)} note(s)" if problems else ""),
             "spans": spans, "problems": problems}
        atomic_write(manifest, json.dumps(m, indent=2))
    datasets.add(home, DATASET, str(f), "bars", status=str(manifest),
                 description=f"ETFs and funds, daily close adjusted for dividends and splits (yfinance), to "
                             f"{new['date'].max().date()}; symbol {CASH} is a T-bill index from ^IRX. For engine etf_alloc.")
    return m


def status(home) -> str:
    f = folder(home) / "manifest.json"
    if not f.is_file():
        return f"No {DATASET} yet. Next: etf_panel_sync downloads it (about a minute)."
    m = json.loads(f.read_text(encoding="utf-8"))
    lines = [f"{DATASET}: {m['summary']}, synced {m['synced_at']}"]
    lines += [f"- {s} ({FUNDS.get(s, 'T-bills')}): {a} to {b}" for s, (a, b) in m["spans"].items()]
    if m["problems"]:
        lines += ["Notes on the data:"] + [f"- {p}" for p in m["problems"]]
    return "\n".join(lines)


def main() -> int:
    import argparse
    import sys

    from sophie_code.config import Settings, init_home
    from sophie_code.quant.home import QuantHome

    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--status", action="store_true")
    a = ap.parse_args()
    init_home(Settings().home)  # loads SOPHIE's .env into the environment
    home = QuantHome.from_settings(Settings())
    if not a.status:
        sync(home)
    print(status(home))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
