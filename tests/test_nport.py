import io
import zipfile

import pandas as pd

from sophie_portfolio_research import nport


def _zip(accession, filed, report, returns, cls="C1"):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("SUBMISSION.tsv", f"ACCESSION_NUMBER\tFILING_DATE\tREPORT_DATE\n{accession}\t{filed}\t{report}\n")
        z.writestr("REGISTRANT.tsv", f"ACCESSION_NUMBER\tREGISTRANT_NAME\n{accession}\tTrust\n")
        z.writestr("FUND_REPORTED_INFO.tsv", "ACCESSION_NUMBER\tSERIES_NAME\tSERIES_ID\tNET_ASSETS\n"
                                             f"{accession}\tThe \"Best\" Fund\tS1\t5000000\n")
        z.writestr("MONTHLY_TOTAL_RETURN.tsv", "ACCESSION_NUMBER\tCLASS_ID\tMONTHLY_TOTAL_RETURN1\tMONTHLY_TOTAL_RETURN2\t"
                                               "MONTHLY_TOTAL_RETURN3\n" + f"{accession}\t{cls}\t" + "\t".join(returns) + "\n")
    return zipfile.ZipFile(buf)


def test_months_line_up_and_an_amendment_wins():
    a = nport.parse(_zip("1", "30-MAR-2020", "31-JAN-2020", ["1.0", "2.0", "-3.5"]))
    assert list(a["month"].dt.strftime("%Y-%m-%d")) == ["2019-11-30", "2019-12-31", "2020-01-31"]
    assert list(a["ret"].round(6)) == [0.01, 0.02, -0.035] and a["series"].iloc[0] == 'The "Best" Fund'
    b = nport.parse(_zip("2", "05-MAY-2020", "31-JAN-2020", ["1.0", "N/A", "-4.0"]))
    df = nport.combine([b, a], {"C1": "BEST"}).set_index("month")["ret"]
    assert len(df) == 3 and df[pd.Timestamp("2020-01-31")] == -0.04 and df[pd.Timestamp("2019-12-31")] == 0.02
