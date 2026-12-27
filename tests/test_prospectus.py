import io
import zipfile

import pandas as pd

from sophie_portfolio_research import prospectus as P

SUB = "adsh\tfiled\nA\t20150401\nB\t20260401\n"
NUM = """adsh\ttag\tddate\tseries\tclass\tmeasure\tvalue
A\tAnnualReturn2014\t20150401\tS1\tC1\t\t0.10
A\tAnnualReturn2014\t20150401\tS1\tC1\tSP500\t0.13
A\tAverageAnnualReturnYear01\t20150401\tS1\tC1\t\t0.10
A\tExpensesOverAssets\t20150401\tS1\tC1\t\t0.012
A\tExpensesOverAssets\t20150401\tS1\tC2\t\t0.02
A\tPortfolioTurnoverRate\t20150401\tS1\t\t\t0.5
B\tAnnlRtrPct\t20251231\tS1\tC1\t\t-0.03
B\tAnnlRtrPct\t20141231\tS1\tC1\t\t0.11
B\tNetExpensesOverAssets\t20260401\tS1\tC1\t\t0.009
"""


def test_parse_reads_both_names_of_the_yearly_return_and_spreads_turnover_over_classes():
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        z.writestr("sub.tsv", SUB)
        z.writestr("num.tsv", NUM)
    years, fees = P.parse(zipfile.ZipFile(b))
    assert sorted(zip(years.year, years.ret, strict=True)) == [(2014, 0.10), (2014, 0.11), (2025, -0.03)]
    a = fees[fees.filed == "2015-04-01"].set_index("class_id")
    assert a.expense.to_dict() == {"C1": 0.012, "C2": 0.02} and (a.turnover == 0.5).all()
    first = P.first_filing(years)
    assert first.set_index("year").ret.to_dict() == {2014: 0.10, 2025: -0.03}


def test_first_filing_drops_impossible_rows():
    y = pd.DataFrame({"series_id": "S", "class_id": "C", "year": [2015, 2014, 2013], "ret": [0.1, 8.16, 0.2], "filed": pd.Timestamp("2015-04-01")})
    assert list(P.first_filing(y).year) == [2013]
