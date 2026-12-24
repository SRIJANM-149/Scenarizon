import importlib

import pandas as pd
import pytest

from horizon_scenarios import contract1
from horizon_scenarios.contract1 import Contract1Error, read_prices, read_weights, write_prices, write_weights

HEAD = "date,ticker,open,high,low,close,volume\n"
GOOD = "2019-03-04,AAA,10,11,9,10.5,100\n"


def save(tmp_path, text, name="prices.csv"):
    p = tmp_path / name
    p.write_bytes(text.encode("utf-8") if isinstance(text, str) else text)
    return p


def test_reads_bom_and_crlf(tmp_path):
    df = read_prices(save(tmp_path, b"\xef\xbb\xbf" + (HEAD + GOOD).replace("\n", "\r\n").encode()))
    assert df.to_dict("records") == [
        {"date": "2019-03-04", "ticker": "AAA", "open": 10, "high": 11, "low": 9, "close": 10.5, "volume": 100}]


@pytest.mark.parametrize("row,problem", [
    ("2019-03-05,AAA,10,11,9,0,100", "bad close on 2019-03-05"),
    ("2019-03-05,AAA,10,11,9,nan,100", "bad close on 2019-03-05"),
    ("2019-03-05,AAA,inf,11,9,10,100", "bad open on 2019-03-05"),
    ("2019-03-05,AAA,x,11,9,10,100", "bad open on 2019-03-05"),
    ("2019-03-05,AAA,10,9.5,9,10,100", "high below open or close on 2019-03-05"),
    ("2019-03-05,AAA,10,11,10.1,10,100", "low above open or close on 2019-03-05"),
    ("2019-03-05,AAA,10,11,9,10,1.5", "bad volume on 2019-03-05"),
    ("2019-03-05,AAA,10,11,9,10,-1", "bad volume on 2019-03-05"),
    ("05-03-2019,AAA,10,11,9,10,1", "bad date '05-03-2019'"),
    ("20190305,AAA,10,11,9,10,1", "bad date '20190305'"),
    ("2019-02-30,AAA,10,11,9,10,1", "bad date '2019-02-30'"),
    ("2019-03-05,,10,11,9,10,1", "bad ticker ''"),
    ("2019-03-05,=1+1,10,11,9,10,1", "bad ticker '=1+1'"),
    ("2019-03-05,@SUM,10,11,9,10,1", "bad ticker '@SUM'"),
    ("2019-03-04,AAA,10,11,9,10,1", "duplicate AAA on 2019-03-04"),
    ("2019-03-05,AAA,10,11", "expected 7 fields, found 4"),
])
def test_bad_price_row_names_file_row_and_problem(tmp_path, row, problem):
    with pytest.raises(Contract1Error) as e:
        read_prices(save(tmp_path, HEAD + GOOD + row + "\n"))
    assert str(e.value) == f"prices.csv row 3: {problem}"


@pytest.mark.parametrize("text", ["", "Date,ticker,weight\n", "ticker,date,weight\n", "date,ticker\n", b"\xff\xfe\x00"])
def test_bad_header(tmp_path, text):
    with pytest.raises(Contract1Error, match="weights.csv row 1: "):
        read_weights(save(tmp_path, text, "weights.csv"))


def test_weights_rules(tmp_path):
    ok = read_weights(save(tmp_path, "date,ticker,weight\n2019-03-04,ZZZ,-3\n\n", "weights.csv"))
    assert ok.weight.tolist() == [-3.0]
    with pytest.raises(Contract1Error, match="weights.csv row 2: bad weight on 2019-03-04"):
        read_weights(save(tmp_path, "date,ticker,weight\n2019-03-04,A,inf\n", "weights.csv"))


def test_header_only_weights_are_valid_but_header_only_prices_are_not(tmp_path):
    df = read_weights(save(tmp_path, "date,ticker,weight\n", "weights.csv"))
    assert df.empty and list(df.columns) == ["date", "ticker", "weight"]
    with pytest.raises(Contract1Error, match="prices.csv row 2: no data rows"):
        read_prices(save(tmp_path, HEAD))


def test_write_is_sorted_lf_no_bom_and_round_trips_exactly(tmp_path):
    w = pd.DataFrame({"date": ["2020-01-02", "2020-01-01", "2020-01-01"], "ticker": ["A", "B", "A"],
                      "weight": [0.1 + 0.2, 1 / 3, 0.2]})
    p = tmp_path / "weights.csv"
    write_weights(w, p)
    assert p.read_bytes() == (b"date,ticker,weight\n2020-01-01,A,0.2\n2020-01-01,B,0.3333333333333333\n"
                              b"2020-01-02,A,0.30000000000000004\n")
    assert sorted(read_weights(p).weight) == sorted(w.weight)


def test_value_problems_can_be_collected_instead_of_raised(tmp_path):
    problems = []
    p = save(tmp_path, "date,open,high,low,close,volume\n2019-03-05,10,11,9,0,1\n", "AAA.csv")
    df = read_prices(p, ticker="AAA", problems=problems)
    assert len(df) == 1 and df.ticker.tolist() == ["AAA"]
    assert problems == [("AAA", "2019-03-05", "bad close")]


def test_same_frames_as_horizon_package_when_installed():
    try:
        other = importlib.import_module("horizon.contracts.contract1")
    except ImportError:
        pytest.skip("horizon is not installed")
    from fixtures.make_fixtures import CASES_DIR
    for case in sorted(CASES_DIR.iterdir()):
        pd.testing.assert_frame_equal(other.read_prices(case / "prices.csv"), contract1.read_prices(case / "prices.csv"))
        pd.testing.assert_frame_equal(other.read_weights(case / "weights.csv"), contract1.read_weights(case / "weights.csv"))
