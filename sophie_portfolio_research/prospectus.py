"""Yearly returns, fees and turnover of US funds from the SEC's prospectus "risk/return summary" data sets (late 2010 on). The files hold
filings as they were made, so funds that later closed are there. Two datasets, role `table`:

- `fund_years`: series_id, class_id, year, ret, filed. The calendar-year returns of the prospectus bar chart, after fees and before
  sales charges, up to ten years back. Each year keeps its first filing. A return filed long after its year may be the history of a fund
  that was not on sale then: ask for a `fund_fees` row filed before the year when that matters.
- `fund_fees`: series_id, class_id, filed, expense, net_expense (after waivers), turnover, acquired (fees of funds held inside: a fund of
  funds when large), load. One row per filing and class; turnover is the whole fund's.

    python -m sophie_portfolio_research.prospectus       # needs SEC_USER_AGENT in SOPHIE's .env
"""

from __future__ import annotations

import io
import json
import re
import zipfile

from sophie_portfolio_research import nport

PAGE = nport.SITE + "/data-research/sec-markets-data/mutual-fund-prospectus-riskreturn-summary-data-sets"
FEES = {"ExpensesOverAssets": "expense", "NetExpensesOverAssets": "net_expense", "PortfolioTurnoverRate": "turnover",
        "AcquiredFundFeesAndExpensesOverAssets": "acquired", "MaximumSalesChargeImposedOnPurchasesOverOfferingPrice": "load"}


def folder(home):
    return nport.folder(home).parent / "fund_prospectus"


def parse(z: zipfile.ZipFile):
    """One file -> (years, fees)."""
    import pandas as pd

    def table(name, cols):
        with z.open(next(n for n in z.namelist() if n.split("/")[-1].lower() == name)) as fh:
            return pd.read_csv(fh, sep="\t", dtype=str, usecols=cols, quoting=3, encoding="utf-8", encoding_errors="replace",
                               on_bad_lines="skip")

    sub = table("sub.tsv", ["adsh", "filed"])
    sub["filed"] = pd.to_datetime(sub["filed"], format="%Y%m%d")
    n = table("num.tsv", ["adsh", "tag", "ddate", "series", "class", "measure", "value"])
    n["value"] = pd.to_numeric(n["value"], errors="coerce")
    n = n[n["series"].notna() & n["value"].notna()].merge(sub, on="adsh").rename(columns={"series": "series_id", "class": "class_id"})
    n["class_id"] = n["class_id"].fillna("")
    # named AnnualReturn2014 at first, later AnnlRtrPct with the year in the date; a `measure` marks an index or an after-tax figure
    old, new = n["tag"].str.extract(r"^AnnualReturn(\d{4})$")[0], n["tag"].eq("AnnlRtrPct")
    y = n[(old.notna() | new) & n["measure"].isna()].copy()
    y["year"] = old.fillna(y["ddate"].str[:4]).reindex(y.index).astype(int)
    years = y.rename(columns={"value": "ret"})[["series_id", "class_id", "year", "ret", "filed"]]
    f = n[n["tag"].isin(FEES)]
    fees = f[f["tag"] != "PortfolioTurnoverRate"].pivot_table(index=["series_id", "class_id", "filed", "adsh"], columns="tag", values="value", aggfunc="first")
    fees = fees.reindex(columns=[t for t in FEES if t != "PortfolioTurnoverRate"]).reset_index()
    turn = f[f["tag"] == "PortfolioTurnoverRate"].groupby(["series_id", "adsh"])["value"].first().rename("PortfolioTurnoverRate")
    fees = fees.merge(turn, on=["series_id", "adsh"], how="left").rename(columns=FEES)
    return years, fees[["series_id", "class_id", "filed", *FEES.values()]]


def first_filing(years):
    """One return per class and year, the first filed. Drops a year dated after its filing and returns that cannot be."""
    y = years[(years["year"] < years["filed"].dt.year) & years["ret"].between(-0.99, 5)]
    return y.sort_values("filed", kind="stable").drop_duplicates(["series_id", "class_id", "year"]).reset_index(drop=True)


def sync(home, log=print) -> dict:
    import pandas as pd
    from sophie_code.core.files import atomic_write
    from sophie_code.quant import datasets

    urls = sorted(set(re.findall(r'href="([^"]+_rr1\.zip)"', nport._get(PAGE).text)))
    if not urls:
        raise RuntimeError(f"no data set links on {PAGE}; the page may have changed")
    d = folder(home)
    (d / "parts").mkdir(parents=True, exist_ok=True)

    def save(path, df):
        buf = io.BytesIO()
        df.to_parquet(buf, index=False)
        atomic_write(path, buf.getvalue())

    years, fees = [], []
    for u in urls:
        k = u.split("/")[-1].removesuffix("_rr1.zip")
        a, b = d / "parts" / f"{k}_years.parquet", d / "parts" / f"{k}_fees.parquet"
        if not b.is_file():
            z = zipfile.ZipFile(io.BufferedReader(nport.RemoteFile(u if u.startswith("http") else nport.SITE + u), 1 << 22))
            y, f = parse(z)
            save(a, y)
            save(b, f)
            log(f"{k}: {len(y):,} yearly returns, {len(f):,} fee rows")
        years.append(pd.read_parquet(a))
        fees.append(pd.read_parquet(b))
    y = first_filing(pd.concat(years, ignore_index=True))
    f = pd.concat(fees, ignore_index=True).drop_duplicates().sort_values(["series_id", "class_id", "filed"]).reset_index(drop=True)
    save(d / "fund_years.parquet", y)
    save(d / "fund_fees.parquet", f)
    m = {"ok": True, "synced_at": pd.Timestamp.now().isoformat(timespec="seconds"),
         "summary": f"{y['series_id'].nunique():,} funds with yearly returns {y['year'].min()} to {y['year'].max()}, "
                    f"{f['series_id'].nunique():,} with fees, from {len(urls)} files"}
    atomic_write(d / "manifest.json", json.dumps(m, indent=2))
    for name, about in (("fund_years", "Calendar-year returns of US funds after fees, closed funds included (SEC prospectuses)"),
                        ("fund_fees", "Expense ratio, turnover, inner fund fees and sales charge by filing (SEC prospectuses)")):
        datasets.add(home, name, str(d / f"{name}.parquet"), "table", status=str(d / "manifest.json"), description=about)
    return m


def main() -> int:
    from sophie_code.config import Settings, init_home
    from sophie_code.quant.home import QuantHome

    init_home(Settings().home)
    print(sync(QuantHome.from_settings(Settings()))["summary"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
