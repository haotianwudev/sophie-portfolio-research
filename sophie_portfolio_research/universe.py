"""The fund sets. Each asset class gets a single fund, chosen by age and trading volume and never by its returns,
so winners are not picked. A new set is an entry here. Only funds that still exist are listed: narrow sets
(single countries, factors) are flattered by that more than the broad ones."""

from __future__ import annotations

CASH = "CASH"  # a T-bill index built from ^IRX by panel.py; what the engine earns on money not invested

FUNDS: dict[str, str] = {
    "SPY": "US large stocks", "IWM": "US small stocks", "EFA": "developed stocks outside the US", "EEM": "emerging stocks",
    "IEF": "Treasuries 7-10 years", "TLT": "Treasuries 20+ years", "SHY": "Treasuries 1-3 years", "AGG": "US bonds, all",
    "LQD": "US investment-grade credit", "HYG": "US high-yield credit", "TIP": "US inflation-linked bonds",
    "EMB": "emerging dollar bonds", "GLD": "gold", "DBC": "commodities", "IYR": "US property",
    "VGK": "Europe", "AAXJ": "Asia without Japan",
    "EWJ": "Japan", "EWG": "Germany", "EWU": "United Kingdom", "EWC": "Canada", "EWA": "Australia", "EWH": "Hong Kong",
    "EWZ": "Brazil", "EWY": "South Korea", "EWT": "Taiwan", "FXI": "China large", "INDA": "India",
    "XLB": "materials", "XLE": "energy", "XLF": "financials", "XLI": "industrials", "XLK": "technology",
    "XLP": "consumer staples", "XLU": "utilities", "XLV": "health care", "XLY": "consumer discretionary",
    "MTUM": "US momentum", "QUAL": "US quality", "VLUE": "US value", "USMV": "US low volatility",
    "RSP": "S&P 500 equal weight",
    "QQQ": "Nasdaq-100", "QQQM": "Nasdaq-100, cheaper twin of QQQ (from 2020)", "VTI": "US stocks, whole market",
    "DIA": "Dow Jones 30", "MDY": "US mid-size stocks", "IWF": "US growth stocks", "IWD": "US value stocks",
    "VFINX": "fund: S&P 500", "NAESX": "fund: US small stocks", "VGTSX": "fund: stocks outside the US",
    "VEIEX": "fund: emerging stocks", "VBMFX": "fund: US bonds, all", "VUSTX": "fund: long Treasuries",
    "VGSIX": "fund: US property",
}

SETS: dict[str, list[str]] = {
    "core": ["SPY", "IWM", "EFA", "EEM", "IEF", "TLT", "LQD", "GLD", "DBC", "IYR"],
    # the main forms of stock index; QQQM is left out (same index as QQQ, short history), and so are single hot themes such
    # as semiconductors: adding them now would be picking known winners
    "equities": ["SPY", "VTI", "QQQ", "DIA", "MDY", "IWM", "RSP", "IWF", "IWD", "EFA", "EEM"],
    "regions": ["SPY", "EWJ", "EWG", "EWU", "EWC", "EWA", "EWH", "EWZ", "EWY", "EWT", "FXI", "INDA"],
    "bonds": ["SHY", "IEF", "TLT", "AGG", "LQD", "HYG", "TIP", "EMB"],
    "sectors": ["XLB", "XLE", "XLF", "XLI", "XLK", "XLP", "XLU", "XLV", "XLY"],
    "factors": ["MTUM", "QUAL", "VLUE", "USMV", "RSP"],
    "funds": ["VFINX", "NAESX", "VGTSX", "VEIEX", "VBMFX", "VUSTX", "VGSIX"],
}


def resolve(universe) -> list[str]:
    """A set name, a symbol, or a list mixing both -> symbols, in order, without repeats."""
    items = [universe] if isinstance(universe, str) else list(universe or [])
    out: list[str] = []
    for item in items:
        text = str(item).strip()
        for s in SETS.get(text.lower(), [text.upper()]):
            if s and s not in out:
                out.append(s)
    return out
