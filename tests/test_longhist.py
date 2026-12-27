import io
import zipfile

import numpy as np
import pandas as pd
import pytest

from sophie_portfolio_research import longhist as L


def test_french_daily_reads_only_the_first_table():
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        z.writestr("x.csv", "note\n\n,Mkt-RF,RF\n20200102, 1.00, 0.01\n20200103,-99.99, 0.01\n\nAnnual\n20210101, 9, 9\n")
    d = L.french_daily(b.getvalue())
    assert list(d.columns) == ["Mkt-RF", "RF"] and len(d) == 2
    assert d.iloc[0, 0] == pytest.approx(0.01) and np.isnan(d.iloc[1, 0])


def test_bond_earns_its_yield_when_flat_and_loses_about_its_duration_when_yields_rise():
    days = pd.date_range("2020-01-01", periods=3)
    flat, up = L.bond_returns(pd.Series([5.0, 5.0, 6.0], index=days))
    assert flat == pytest.approx(0.05 / 365.25)
    assert up == pytest.approx(-0.0427 + 0.05 / 365.25, abs=2e-4)


def test_perth_gold_prefers_dollars_and_converts_the_older_australian_quotes():
    raw = b"Priced In,USD,USD,AUD,AUD\n1/02/75,,,,\n3/02/75,,, 100 , 102 ,\n4/02/91,300,302,400,402,\n"
    g = L.perth_gold(raw, pd.Series([0.5, 0.8], index=pd.to_datetime(["1975-02-02", "1991-02-04"])))
    assert g.to_dict() == {pd.Timestamp("1975-02-03"): 50.5, pd.Timestamp("1991-02-04"): 301.0}
