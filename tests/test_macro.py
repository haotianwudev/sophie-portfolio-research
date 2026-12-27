import pandas as pd
import pytest
from sophie_code.quant import datasets
from sophie_code.quant.home import QuantHome

from sophie_portfolio_research import macro


def test_values_appear_only_once_known_and_a_failure_changes_nothing(tmp_path):
    home = QuantHome(tmp_path / "quant", tmp_path / "data", tmp_path / "py")
    monthly = {s for s, (_, f, _) in macro.SERIES.items() if f == "M"}

    def fetch(sid):
        if sid in monthly:
            return f"observation_date,{sid}\n2024-01-01,100\n2024-02-01,110\n"
        return f"observation_date,{sid}\n2024-01-05,4.0\n2024-01-08,.\n2024-03-15,5.0\n"

    macro.sync(home, fetch)
    df = datasets.load(datasets.get(home, "etf_macro")).set_index("date")
    assert df["yield_10y"].first_valid_index() == pd.Timestamp("2024-01-08")  # Friday's yield, on Monday
    assert df["cpi"].first_valid_index() == pd.Timestamp("2024-02-21")  # January, after it ended plus 20 days
    before = (tmp_path / "data" / "etf_panel" / "macro.parquet").read_bytes()
    with pytest.raises(RuntimeError, match="unchanged"):
        macro.sync(home, lambda s: f"observation_date,{s}\n")
    assert (tmp_path / "data" / "etf_panel" / "macro.parquet").read_bytes() == before
