"""Dataset `long_history`: daily US stocks, bonds, gold and cash from before the ETFs, as total-return indices, for testing
a rule on decades it was not made on.

- STOCKS: the whole US market with dividends, dead companies included (Ken French), 1926 on.
- BONDS: a 5-year Treasury held at constant maturity, priced from the daily yield (FRED DGS5), 1962 on. Its length is close
  to a broad bond fund's; it holds no corporate bonds or mortgages.
- GOLD: Perth Mint daily quotes, 1975 to 2021: US dollars from 1991-06, before that Australian dollars at the Fed's daily
  rate, so those days carry some timing noise. The panel's GLD takes over from 2004-11-18.
- CASH: Ken French's daily risk-free rate (T-bills).

    python -m sophie_portfolio_research.longhist
"""

from __future__ import annotations

import io
import re
import zipfile

NAME = "long_history"
FRENCH = "https://mba.tuck.dartmouth.edu/pages/faculty/ken.french/ftp/{}_CSV.zip"
PERTH = ("https://www.perthmint.com/globalassets/assets/metal-prices---csvs/historical-metals-page/"
         "csvs-archived-data-1968-2015/historic-daily-gold-prices-1975-2015.csv")


def _get(url: str) -> bytes:
    import requests

    from .macro import URL

    agent = {} if url.startswith(URL[:20]) else {"User-Agent": "Mozilla/5.0"}
    r = requests.get(url, timeout=60, headers=agent)
    r.raise_for_status()
    return r.content


def french_daily(raw: bytes):
    """A Ken French daily zip -> decimal returns by date (its first table only)."""
    import pandas as pd

    z = zipfile.ZipFile(io.BytesIO(raw))
    lines = z.read(z.namelist()[0]).decode("latin1").splitlines()
    i = next(k for k, s in enumerate(lines) if re.match(r"^\s*\d{8}\s*,", s))
    n = next((k for k, s in enumerate(lines[i:]) if not re.match(r"^\s*\d{8}\s*,", s)), len(lines) - i)
    df = pd.read_csv(io.StringIO("\n".join(lines[i - 1 : i + n])), index_col=0)
    df.index = pd.to_datetime(df.index.astype(str).str.strip(), format="%Y%m%d")
    df.columns = [c.strip() for c in df.columns]
    return df.astype(float).where(lambda x: x > -99) / 100


def bond_returns(yields, years: float = 5.0):
    """Daily return of a par bond bought yesterday at yesterday's yield (%) and priced at today's: interest for the days
    passed plus the price change. Semi-annual coupons."""
    import numpy as np

    y = yields.dropna() / 100
    y0, y1 = y.shift(1), y
    days = y.index.to_series().diff().dt.days
    n = 2 * years
    v = (1 + y1 / 2) ** -n
    price = (y0 / 2) * (1 - v) / (y1 / 2) + v
    return (price - 1 + y0 * days / 365.25).replace([np.inf, -np.inf], np.nan).dropna()


def perth_gold(raw: bytes, usd_per_aud):
    """Perth Mint's CSV -> USD mid price by day. Columns: date, USD bid and ask, AUD bid and ask, ..."""
    import pandas as pd

    rows = []
    for line in raw.decode("utf-8-sig", "replace").splitlines():
        c = [x.strip().strip('"') for x in line.split(",")]
        m = re.fullmatch(r"(\d{1,2})/(\d{1,2})/(\d{2})", c[0])
        if not m or len(c) < 5:
            continue
        day, month, yy = map(int, m.groups())
        d = pd.Timestamp((1900 if yy >= 60 else 2000) + yy, month, day)  # pandas would read '75 as 2075
        v = pd.to_numeric(pd.Series(c[1:5]), errors="coerce")
        rows.append((d, v[:2].mean() if v[:2].gt(0).all() else float("nan"), v[2:].mean() if v[2:].gt(0).all() else float("nan")))
    g = pd.DataFrame(rows, columns=["date", "usd", "aud"]).drop_duplicates("date").set_index("date").sort_index()
    fx = usd_per_aud.reindex(g.index.union(usd_per_aud.index)).ffill(limit=5).reindex(g.index)
    return g["usd"].fillna(g["aud"] * fx).dropna()


def build(get=_get, gld=None):
    """The four indices on US trading days. `gld`: the ETF's adjusted closes, joined on from its first day."""
    import pandas as pd

    from .macro import URL

    def fred(sid):
        d = pd.read_csv(io.StringIO(get(URL.format(sid)).decode()))
        return pd.Series(pd.to_numeric(d.iloc[:, 1], errors="coerce").to_numpy(), index=pd.to_datetime(d.iloc[:, 0])).dropna()

    ff = french_daily(get(FRENCH.format("F-F_Research_Data_Factors_daily")))
    days = ff.index
    # the bond's gains between two stock-market days are kept: index first, then taken on those days
    bonds = (1 + bond_returns(fred("DGS5"))).cumprod()
    gold = perth_gold(get(PERTH), fred("DEXUSAL")).reindex(days, method="ffill", tolerance=pd.Timedelta("5D"))
    if gld is not None:
        g = gld.dropna()
        gold = pd.concat([gold[: g.index[0]].iloc[:-1], g / g.iloc[0] * gold[g.index[0]]])
    out = pd.DataFrame({"STOCKS": (1 + ff["Mkt-RF"] + ff["RF"]).cumprod(), "CASH": (1 + ff["RF"]).cumprod(),
                        "BONDS": bonds.reindex(days, method="ffill", tolerance=pd.Timedelta("7D")), "GOLD": gold.reindex(days)})
    return out.rename_axis("date")


def sync(home, get=_get) -> dict:
    import pandas as pd
    from sophie_code.core.files import atomic_write
    from sophie_code.quant import datasets

    d = home.data_dir / NAME
    d.mkdir(parents=True, exist_ok=True)
    bars = pd.read_parquet(home.data_dir / "etf_panel" / "bars.parquet")
    gld = bars[bars["symbol"] == "GLD"].set_index("date")["close"]
    df = build(get, gld)
    long = df.reset_index().melt("date", var_name="symbol", value_name="close").dropna()
    buf = io.BytesIO()
    long.to_parquet(buf, index=False)
    atomic_write(d / "long_history.parquet", buf.getvalue())
    span = "; ".join(f"{c} {df[c].first_valid_index():%Y-%m-%d}" for c in df)
    datasets.add(home, NAME, str(d / "long_history.parquet"), role="bars",
                 description=f"US stocks, 5-year Treasury, gold and T-bills before the ETFs, daily total-return indices ({span})")
    return {"summary": f"{NAME}: {span}, to {df.index[-1]:%Y-%m-%d}"}


def main() -> int:
    from sophie_code.config import Settings, init_home
    from sophie_code.quant.home import QuantHome

    init_home(Settings().home)
    print(sync(QuantHome.from_settings(Settings()))["summary"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
