"""US macro series from FRED as one daily file, dataset `etf_macro` (role `series`), for reporting by regime.

Each value is placed on the first day it could safely be known, not on the period it describes: a daily yield one
business day later, a monthly figure (dated the 1st of its month by FRED) after the month has ended plus 20 days.
Monthly figures are today's revised ones, not the first print, so they are fit for reporting and not for trading rules.

    python -m sophie_portfolio_research.macro
"""

from __future__ import annotations

import io
import json

from sophie_portfolio_research.panel import folder

DATASET = "etf_macro"
URL = "https://fred.stlouisfed.org/graph/fredgraph.csv?id={}"
# FRED id: (column, "D" or "M", what it is)
SERIES = {"DGS10": ("yield_10y", "D", "10-year Treasury yield, %"),
          "T10Y2Y": ("curve_10y_2y", "D", "10-year minus 2-year yield, points"),
          "BAA10Y": ("credit_spread", "D", "Baa corporate yield minus 10-year Treasury, points"),
          "CPIAUCSL": ("cpi", "M", "consumer price index"),
          "INDPRO": ("industrial_production", "M", "industrial production index"),
          "UNRATE": ("unemployment", "M", "unemployment rate, %")}


def _fred(sid: str) -> str:
    import urllib.request

    with urllib.request.urlopen(URL.format(sid), timeout=60) as r:
        return r.read().decode("utf-8")


def known_dates(dates, freq: str):
    import pandas as pd

    if freq == "D":
        return dates + pd.offsets.BDay(1)
    return dates + pd.offsets.MonthBegin(1) + pd.Timedelta(days=20)


def sync(home, fetch=_fred) -> dict:
    """Download every series, or fail and leave the file as it was."""
    import pandas as pd
    from sophie_code.core.files import atomic_write, file_lock
    from sophie_code.quant import datasets

    cols, spans = {}, {}
    for sid, (name, freq, _) in SERIES.items():
        df = pd.read_csv(io.StringIO(fetch(sid)))
        s = pd.Series(pd.to_numeric(df.iloc[:, 1], errors="coerce").to_numpy(), index=pd.to_datetime(df.iloc[:, 0])).dropna()
        if s.empty:
            raise RuntimeError(f"FRED sent no values for {sid}; the file is unchanged")
        spans[name] = [str(s.index[0].date()), str(s.index[-1].date())]
        s.index = known_dates(s.index, freq)
        cols[name] = s.groupby(level=0).last()
    wide = pd.DataFrame(cols).sort_index().ffill()
    wide = wide[wide.index.day_of_week < 5].rename_axis("date").reset_index()
    buf = io.BytesIO()
    wide.to_parquet(buf, index=False)
    f, manifest = folder(home) / "macro.parquet", folder(home) / "macro_manifest.json"
    m = {"ok": True, "synced_at": pd.Timestamp.now().isoformat(timespec="seconds"),
         "summary": f"{len(cols)} FRED series, observations to {max(v[1] for v in spans.values())}", "spans": spans}
    with file_lock(f):
        atomic_write(f, buf.getvalue())
        atomic_write(manifest, json.dumps(m, indent=2))
    datasets.add(home, DATASET, str(f), "series", status=str(manifest),
                 description="US macro from FRED on the date each value could be known; monthly figures are revised ones. "
                             + "; ".join(f"{n}: {about}" for n, _, about in SERIES.values()))
    return m


def main() -> int:
    from sophie_code.config import Settings, init_home
    from sophie_code.quant.home import QuantHome

    init_home(Settings().home)
    m = sync(QuantHome.from_settings(Settings()))
    print(m["summary"])
    for name, (a, b) in m["spans"].items():
        print(f"- {name}: {a} to {b}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
