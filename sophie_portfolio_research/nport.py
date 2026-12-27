"""Monthly returns after annual fees of every US mutual fund and ETF share class, from the SEC's Form N-PORT data sets
(2019 on), closed funds included: the files hold filings as they were made, so a fund that later closed is still there.

A quarter's zip is about 400 MB, nearly all holdings. Only four small tables are read, with HTTP range requests (2-4 MB
a quarter); each quarter is kept as a Parquet file and never downloaded twice. The result is dataset `fund_returns`
(role `table`): class_id, month, ret (decimal), series_id, series, registrant, net_assets, symbol (today's, if any), filed.

A return is known only when `filed`, about two months after its quarter: a test must not use it before.

    python -m sophie_portfolio_research.nport       # needs SEC_USER_AGENT in SOPHIE's .env
"""

from __future__ import annotations

import io
import json
import os
import re
import threading
import time
import zipfile
from pathlib import Path

DATASET = "fund_returns"
SITE = "https://www.sec.gov"
PAGE = SITE + "/data-research/sec-markets-data/form-n-port-data-sets"
TICKERS = SITE + "/files/company_tickers_mf.json"
PAUSE = 0.34  # seconds between requests: the SEC allows 10 a second and answered 429 to an unpaced run (2026-12-27)
_LOCK, _last = threading.Lock(), [0.0]


def folder(home) -> Path:
    return Path(home.data_dir) / "fund_returns"


def _headers() -> dict:
    ua = os.environ.get("SEC_USER_AGENT", "").strip()
    if not ua:
        raise RuntimeError("SEC_USER_AGENT is not set in SOPHIE's .env (the SEC asks for a contact; the user sets it)")
    return {"User-Agent": ua}


def _get(url: str, http=None, **kw):
    """One paced GET. A 429 is not retried: asking again only extends the SEC's block."""
    import requests

    with _LOCK:
        time.sleep(max(0.0, _last[0] + PAUSE - time.monotonic()))
        _last[0] = time.monotonic()
    r = (http or requests).get(url, headers={**_headers(), **kw.pop("headers", {})}, timeout=120, **kw)
    if r.status_code == 429:
        raise RuntimeError("the SEC says too many requests; finished quarters are kept, run it again in 10 minutes")
    r.raise_for_status()
    return r


class RemoteFile(io.RawIOBase):
    """A file on a web server that zipfile can seek in, read with range requests."""

    def __init__(self, url: str):
        import requests

        self.url, self.pos, self.http = url, 0, requests.Session()
        r = _get(url, self.http, headers={"Range": "bytes=0-0"})
        self.size = int(r.headers["Content-Range"].rsplit("/", 1)[1])

    def readable(self):
        return True

    def seekable(self):
        return True

    def tell(self):
        return self.pos

    def seek(self, offset, whence=0):
        self.pos = {0: offset, 1: self.pos + offset, 2: self.size + offset}[whence]
        return self.pos

    def readinto(self, buf):
        if self.pos >= self.size:
            return 0
        end = min(self.size, self.pos + len(buf)) - 1
        r = _get(self.url, self.http, headers={"Range": f"bytes={self.pos}-{end}"})
        if r.status_code != 206:
            raise OSError(f"{self.url}: HTTP {r.status_code} to a range request")
        buf[: len(r.content)] = r.content
        self.pos += len(r.content)
        return len(r.content)


def parse(z: zipfile.ZipFile):
    """One quarter's zip -> one row per share class and month."""
    import pandas as pd

    def table(name, cols):
        member = next(n for n in z.namelist() if n.split("/")[-1].upper() == f"{name}.TSV")
        with z.open(member) as fh:
            return pd.read_csv(fh, sep="\t", dtype=str, usecols=cols, quoting=3, encoding="utf-8", encoding_errors="replace")

    key = "ACCESSION_NUMBER"
    sub = table("SUBMISSION", [key, "FILING_DATE", "REPORT_DATE"])
    info = table("FUND_REPORTED_INFO", [key, "SERIES_NAME", "SERIES_ID", "NET_ASSETS"])
    reg = table("REGISTRANT", [key, "REGISTRANT_NAME"])
    months = [f"MONTHLY_TOTAL_RETURN{i}" for i in (1, 2, 3)]
    ret = table("MONTHLY_TOTAL_RETURN", [key, "CLASS_ID", *months])
    long = ret.melt([key, "CLASS_ID"], months, "nth", "ret")
    long = long.merge(sub, on=key).merge(info, on=key).merge(reg, on=key)
    last = pd.to_datetime(long["REPORT_DATE"], format="%d-%b-%Y").dt.to_period("M")
    month = last.dt.year * 12 + last.dt.month - 1 - (3 - long["nth"].str[-1].astype(int))  # 1 = two months before the report date
    out = pd.DataFrame({
        "class_id": long["CLASS_ID"], "month": pd.to_datetime({"year": month // 12, "month": month % 12 + 1, "day": 1})
        + pd.offsets.MonthEnd(0), "ret": pd.to_numeric(long["ret"], errors="coerce") / 100.0,
        "series_id": long["SERIES_ID"], "series": long["SERIES_NAME"], "registrant": long["REGISTRANT_NAME"],
        "net_assets": pd.to_numeric(long["NET_ASSETS"], errors="coerce"),
        "filed": pd.to_datetime(long["FILING_DATE"], format="%d-%b-%Y")})
    return out.dropna(subset=["class_id", "ret"])


def combine(parts, symbols: dict | None = None):
    """All quarters together; a month reported twice keeps the latest filing."""
    import pandas as pd

    df = pd.concat(parts, ignore_index=True).sort_values(["class_id", "month", "filed"], kind="stable")
    df = df.drop_duplicates(["class_id", "month"], keep="last").reset_index(drop=True)
    df["symbol"] = df["class_id"].map(symbols or {})
    return df


def sync(home, log=print) -> dict:
    import pandas as pd
    from sophie_code.core.files import atomic_write
    from sophie_code.quant import datasets

    page = _get(PAGE)
    urls = sorted(set(re.findall(r'href="([^"]*\d{4}q\d_nport\.zip)"', page.text)))
    if not urls:
        raise RuntimeError(f"no data set links on {PAGE}; the page may have changed")
    d = folder(home)
    (d / "quarters").mkdir(parents=True, exist_ok=True)

    def save(path: Path, df):
        buf = io.BytesIO()
        df.to_parquet(buf, index=False)
        atomic_write(path, buf.getvalue())

    def one(url):
        f = d / "quarters" / (re.search(r"(\d{4}q\d)_nport", url)[1] + ".parquet")
        if not f.is_file():
            remote = io.BufferedReader(RemoteFile(url if url.startswith("http") else SITE + url), 1 << 20)
            save(f, parse(zipfile.ZipFile(remote)))
            log(f"{f.stem} done")
        return pd.read_parquet(f)

    parts = [one(u) for u in urls]
    t = _get(TICKERS).json()
    c, s = t["fields"].index("classId"), t["fields"].index("symbol")
    df = combine(parts, {r[c]: r[s] for r in t["data"]})
    save(d / "fund_returns.parquet", df)
    m = {"ok": True, "synced_at": pd.Timestamp.now().isoformat(timespec="seconds"),
         "summary": f"{df['class_id'].nunique():,} share classes of {df['series_id'].nunique():,} funds, "
                    f"{df['month'].min():%Y-%m} to {df['month'].max():%Y-%m}, from {len(urls)} quarterly files"}
    atomic_write(d / "manifest.json", json.dumps(m, indent=2))
    datasets.add(home, DATASET, str(d / "fund_returns.parquet"), "table", status=str(d / "manifest.json"),
                 description="Monthly returns after annual fees of every US mutual fund and ETF share class, closed ones "
                             "included (SEC Form N-PORT). A return is known only from its `filed` date.")
    return m


def main() -> int:
    from sophie_code.config import Settings, init_home
    from sophie_code.quant.home import QuantHome

    init_home(Settings().home)
    print(sync(QuantHome.from_settings(Settings()))["summary"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
