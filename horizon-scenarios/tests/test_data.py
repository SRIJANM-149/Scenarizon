import pandas as pd
import pytest

from conftest import SMALL
from fixtures.make_fixtures import BAD_PRICE, GAP, SPLIT, market
from horizon_scenarios.config import InputError
from horizon_scenarios.contract1 import Contract1Error
from horizon_scenarios.data import load_source
from horizon_scenarios.universe import load_universe


def test_planted_faults_are_reported_and_nothing_else(source_data):
    source = load_source(source_data[0], SMALL)
    dates = sorted(source.prices.date.unique())
    assert [(i.ticker, i.date, i.kind) for i in source.issues if i.ticker != BAD_PRICE] == [
        (GAP, dates[150], "missing data"), (SPLIT, dates[150], "suspected unadjusted split or bonus")]
    assert (BAD_PRICE, dates[150], "bad close") in [(i.ticker, i.date, i.kind) for i in source.issues]
    assert len(source.prices) == len(market())  # reported, never fixed


def test_folder_and_long_file_give_the_same_data(source_data, tmp_path):
    for ticker, df in market().groupby("ticker"):
        df.drop(columns="ticker").to_csv(tmp_path / f"{ticker}.csv", index=False)
    a, b = load_source(tmp_path, SMALL), load_source(source_data[0], SMALL)
    pd.testing.assert_frame_equal(a.prices, b.prices)
    assert a.issues == b.issues


def test_gap_of_exactly_the_limit_is_allowed(tmp_path):
    dates = [f"2024-01-{d:02d}" for d in range(1, 11)]
    rows = [(d, "A", 1, 1, 1, 1, 1) for d in dates]
    rows += [(d, t, 1, 1, 1, 1, 1) for t, n in (("B", 5), ("C", 6)) for d in [dates[0]] + dates[1 + n:]]
    pd.DataFrame(rows, columns=["date", "ticker", "open", "high", "low", "close", "volume"]).to_csv(
        tmp_path / "s.csv", index=False)
    assert [i.ticker for i in load_source(tmp_path / "s.csv", SMALL).issues] == ["C"]


def test_duplicate_dates_are_rejected(tmp_path):
    (tmp_path / "AAA.csv").write_text("date,open,high,low,close,volume\n" + "2024-01-01,1,1,1,1,1\n" * 2)
    with pytest.raises(Contract1Error, match="AAA.csv row 3: duplicate"):
        load_source(tmp_path, SMALL)


def test_empty_folder(tmp_path):
    with pytest.raises(InputError):
        load_source(tmp_path, SMALL)


def test_universe(tmp_path):
    f = tmp_path / "u.csv"
    f.write_text("Name,ticker,download_date\nx,BBB,2026-01-15\ny,AAA,2026-01-15\n")
    u = load_universe(f)
    assert (u.tickers, u.download_date) == (["AAA", "BBB"], "2026-01-15")


@pytest.mark.parametrize("text", ["", "symbol,download_date\nA,2026-01-15\n", "ticker\nA\n", "ticker,download_date\n",
                                  "ticker,download_date\nA,2026-01-15\nA,2026-01-15\n",
                                  "ticker,download_date\nA,2026-01-15\nB,2026-01-16\n", "ticker,download_date\nA,15/01/2026\n"])
def test_bad_universe(tmp_path, text):
    (tmp_path / "u.csv").write_text(text)
    with pytest.raises(InputError, match="u.csv"):
        load_universe(tmp_path / "u.csv")
