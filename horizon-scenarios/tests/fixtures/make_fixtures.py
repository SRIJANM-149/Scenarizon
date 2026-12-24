"""All synthetic fixtures. Run `python tests/fixtures/make_fixtures.py` to rewrite tests/fixtures/cases/.

CASES holds the inputs of the hand-computed backtester cases. The expected equity is typed into
tests/test_refbt.py, never here. write_market() makes a random-walk market for the end-to-end tests.
"""
from pathlib import Path

import numpy as np
import pandas as pd

CASES_DIR = Path(__file__).parent / "cases"

# prices: "date ticker open close"; high, low and volume are filled in. weights: "date ticker weight".
CASES = {
    "one_stock_no_cost": dict(cash=1000, cost=0, prices="""
        2024-01-01 A 100 100
        2024-01-02 A 100 110
        2024-01-03 A 110 120
        2024-01-04 A 120 125
        2024-01-05 A 125 130""", weights="2024-01-01 A 1"),
    "round_trip_with_cost": dict(cash=1000, cost=0.001, prices="""
        2024-01-01 A 100 100
        2024-01-02 A 100 110
        2024-01-03 A 110 115
        2024-01-04 A 120 120
        2024-01-05 A 120 120""", weights="""
        2024-01-01 A 1
        2024-01-03 A 0"""),
    "next_open_gap": dict(cash=1000, cost=0, prices="""
        2024-01-01 A 100 100
        2024-01-02 A 105 105
        2024-01-03 A 105 110.25""", weights="2024-01-01 A 1"),
    "same_day_return_trap": dict(cash=1000, cost=0, prices="""
        2024-01-01 A 100 100
        2024-01-02 A 100 110
        2024-01-03 A 110 110
        2024-01-04 A 110 121""", weights="2024-01-02 A 1"),
    "last_date_never_executes": dict(cash=1000, cost=0, prices="""
        2024-01-01 A 100 100
        2024-01-02 A 100 110
        2024-01-03 A 110 120""", weights="2024-01-03 A 1"),
    "absent_ticker_is_sold": dict(cash=1000, cost=0, prices="""
        2024-01-01 A 100 100
        2024-01-01 B 50 50
        2024-01-02 A 100 110
        2024-01-02 B 50 50
        2024-01-03 A 110 110
        2024-01-03 B 50 50
        2024-01-04 A 120 130
        2024-01-04 B 50 55""", weights="""
        2024-01-01 A 1
        2024-01-03 B 0.5"""),
    "halted_on_execution_date": dict(cash=1000, cost=0, prices="""
        2024-01-01 A 100 100
        2024-01-01 B 100 100
        2024-01-02 A 100 100
        2024-01-02 B 100 100
        2024-01-03 A 105 110
        2024-01-03 B 100 100
        2024-01-04 B 100 104
        2024-01-05 A 90 90
        2024-01-05 B 104 104""", weights="""
        2024-01-01 A 0.5
        2024-01-01 B 0.5
        2024-01-03 A 0
        2024-01-03 B 0.25"""),
    "holiday_decision": dict(cash=1000, cost=0, prices="""
        2024-01-05 A 100 100
        2024-01-08 A 100 105
        2024-01-09 A 105 110""", weights="2024-01-06 A 1"),
    "two_decisions_one_open": dict(cash=1000, cost=0.001, prices="""
        2024-01-05 A 100 100
        2024-01-08 A 100 110
        2024-01-09 A 110 110""", weights="""
        2024-01-05 A 1
        2024-01-06 A 0"""),
    # cost is 2**-7 and every number is exact in binary, so the second target is met exactly.
    "same_target_twice": dict(cash=1000, cost=0.0078125, prices="""
        2024-01-01 A 100 100
        2024-01-02 A 100 100
        2024-01-03 A 99.21875 99.21875""", weights="""
        2024-01-01 A 0.5
        2024-01-02 A 0.5"""),
    "empty_weights": dict(cash=1000, cost=0.001, prices="""
        2024-01-01 A 100 100
        2024-01-02 A 100 110""", weights=""),
}


def case_frames(name: str) -> tuple[pd.DataFrame, pd.DataFrame, float, float]:
    case = CASES[name]
    prices = pd.DataFrame([(d, t, float(o), max(float(o), float(c)), min(float(o), float(c)), float(c), 1000)
                           for d, t, o, c in map(str.split, case["prices"].strip().splitlines())],
                          columns=["date", "ticker", "open", "high", "low", "close", "volume"])
    weights = pd.DataFrame([(d, t, float(w)) for d, t, w in map(str.split, case["weights"].strip().splitlines())],
                           columns=["date", "ticker", "weight"])
    return prices, weights, case["cash"], case["cost"]


def write_cases(folder: Path) -> None:
    for name in CASES:
        prices, weights, cash, cost = case_frames(name)
        (folder / name).mkdir(parents=True, exist_ok=True)
        prices.to_csv(folder / name / "prices.csv", index=False, lineterminator="\n")
        weights.to_csv(folder / name / "weights.csv", index=False, lineterminator="\n")
        (folder / name / "params.yaml").write_text(f"cash: {cash}\ncost: {cost}\n", newline="\n")


# Tickers in the synthetic market with a planted fault.
SPLIT, GAP, BAD_PRICE = "FAULTSPLIT", "FAULTGAP", "FAULTPRICE"


def market(n_good: int = 36, n_days: int = 300, seed: int = 7) -> pd.DataFrame:
    """Random-walk OHLCV on business days, plus three faulty tickers."""
    rng = np.random.default_rng(seed)
    dates = [d.strftime("%Y-%m-%d") for d in pd.bdate_range("2019-01-01", periods=n_days)]
    frames = []
    for ticker in [f"SYN{i:03d}" for i in range(n_good)] + [SPLIT, GAP, BAD_PRICE]:
        close = 100 * np.exp(np.cumsum(rng.normal(0.0003, 0.015, n_days)))
        if ticker == SPLIT:
            close[150:] /= 2
        open_ = close * np.exp(rng.normal(0, 0.003, n_days))
        df = pd.DataFrame({"date": dates, "ticker": ticker, "open": open_, "high": np.maximum(open_, close) * 1.005,
                           "low": np.minimum(open_, close) * 0.995, "close": close,
                           "volume": rng.integers(1_000, 100_000, n_days)})
        if ticker == GAP:
            df = df.drop(index=range(140, 150))
        if ticker == BAD_PRICE:
            df.loc[150, "close"] = 0.0
        frames.append(df)
    return pd.concat(frames, ignore_index=True)


def write_market(folder: Path) -> tuple[Path, Path]:
    """Write source.csv and nifty500.csv, and return their paths."""
    df = market()
    source, universe = folder / "source.csv", folder / "nifty500.csv"
    df.to_csv(source, index=False, lineterminator="\n")
    pd.DataFrame({"ticker": df.ticker.unique(), "download_date": "2026-01-15"}).to_csv(universe, index=False)
    return source, universe


if __name__ == "__main__":
    write_cases(CASES_DIR)
