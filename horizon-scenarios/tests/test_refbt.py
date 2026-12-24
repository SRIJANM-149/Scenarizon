"""Every expected number below comes from the calculation in the comment beside it."""
import pandas as pd
import pytest
from hypothesis import given, settings, strategies as st

from fixtures.make_fixtures import CASES, CASES_DIR, case_frames, write_cases
from horizon_scenarios.refbt import backtest

EXPECTED = {
    # Buy 1000/100 = 10 shares at the 01-02 open. Then 10 x close.
    "one_stock_no_cost": [1000, 1100, 1200, 1250, 1300],
    # Buy 10 x 100 = 1000, cost 1, cash -1. Equity 1100-1, 1150-1.
    # Sell 10 x 120 = 1200, cost 1.2. Cash -1 + 1200 - 1.2 = 1197.8.
    "round_trip_with_cost": [1000, 1099, 1149, 1197.8, 1197.8],
    # Buy 1000/105 shares at the open, not 10 at the close. 1000 x 110.25/105 = 1050 (a close fill gives 1102.5).
    "next_open_gap": [1000, 1000, 1050],
    # Decided after the +10% close of 01-02, bought at 110. Only 121/110 is earned.
    "same_day_return_trap": [1000, 1000, 1000, 1100],
    "last_date_never_executes": [1000, 1000, 1000],
    # 10 A. On 01-04 V = 10 x 120 = 1200. Sell A, buy 600/50 = 12 B, cash 600. Close 600 + 12 x 55 = 1260.
    "absent_ticker_is_sold": [1000, 1100, 1100, 1260],
    # 5 A and 5 B, cash 0. 01-03 close 5x110 + 5x100 = 1050.
    # 01-04: A has no row. V = 5x110 + 5x100 = 1050. B target 0.25 x 1050/100 = 2.625, sell 2.375, cash 237.5.
    # Close 237.5 + 5x110 + 2.625x104 = 1060.5. 01-05: A's target lapsed, 237.5 + 5x90 + 273 = 960.5.
    "halted_on_execution_date": [1000, 1000, 1050, 1060.5, 960.5],
    # Decided Saturday, 10 shares bought at Monday's open.
    "holiday_decision": [1000, 1050, 1100],
    # Friday says 1, Saturday says 0, both reach Monday's open. The later decision stands: no trade.
    "two_decisions_one_open": [1000, 1000, 1000],
    # Buy 5 x 100 = 500, cost 500/128 = 3.90625, cash 496.09375. Equity 996.09375.
    # 01-03: 5 x 99.21875 = 496.09375, half of V, so no trade. Equity 992.1875.
    "same_target_twice": [1000, 996.09375, 992.1875],
    "empty_weights": [1000, 1000],
}


@pytest.mark.parametrize("name", CASES)
def test_hand_computed_equity(name):
    equity = backtest(*case_frames(name)).equity
    assert equity.equity.tolist() == pytest.approx(EXPECTED[name], abs=1e-9)


def test_committed_case_files_match_the_script(tmp_path):
    write_cases(tmp_path)
    for f in tmp_path.rglob("*.*"):
        assert (CASES_DIR / f.relative_to(tmp_path)).read_bytes() == f.read_bytes()


def test_both_sides_are_charged():
    trades = backtest(*case_frames("round_trip_with_cost")).trades
    assert trades.to_dict("records") == [
        {"date": "2024-01-02", "ticker": "A", "shares": 10, "price": 100, "notional": 1000, "cost": 1},
        {"date": "2024-01-04", "ticker": "A", "shares": -10, "price": 120, "notional": -1200, "cost": 1.2}]


def test_same_target_twice_trades_once():
    assert backtest(*case_frames("same_target_twice")).trades.date.tolist() == ["2024-01-02"]


def test_open_equity_is_value_before_the_days_trades():
    result = backtest(*case_frames("absent_ticker_is_sold"))
    assert result.open_equity.equity.tolist() == [1000, 1000, 1100, 1200]


def test_loop_is_not_quadratic_in_dates():
    # 1000 dates x 30 stocks with daily weights must stay practical for 30 scenarios.
    import time
    dates = [d.strftime("%Y-%m-%d") for d in pd.bdate_range("2015-01-01", periods=1000)]
    p = pd.DataFrame([(d, f"T{i}", 10.0, 10.0, 10.0, 10.0, 1) for d in dates for i in range(30)],
                     columns=["date", "ticker", "open", "high", "low", "close", "volume"])
    w = pd.DataFrame([(d, f"T{i}", 1 / 30) for d in dates for i in range(30)], columns=["date", "ticker", "weight"])
    start = time.perf_counter()
    backtest(p, w, 1000, 0.001)
    assert time.perf_counter() - start < 10


DATES = [f"2024-01-{d:02d}" for d in range(1, 9)]
price = st.floats(1, 1000)


@st.composite
def markets(draw):
    prices, weights = [], []
    for d in DATES:
        for t in "ABC":
            if draw(st.integers(0, 9)) or (d == DATES[0]):  # some rows are missing: a halted stock
                o, c = draw(price), draw(price)
                prices.append((d, t, o, max(o, c), min(o, c), c, 1))
            if draw(st.booleans()):
                weights.append((d, t, draw(st.floats(0, 0.33))))
    return (pd.DataFrame(prices, columns=["date", "ticker", "open", "high", "low", "close", "volume"]),
            pd.DataFrame(weights, columns=["date", "ticker", "weight"]).astype({"weight": float}))


@settings(max_examples=40, deadline=None)
@given(markets())
def test_cash_changes_only_by_traded_notional_when_cost_is_zero(market):
    prices, weights = market
    result = backtest(prices, weights, 1000, 0)
    for day in result.equity.itertuples():
        done = result.trades[result.trades.date <= day.date]
        held = done.groupby("ticker").shares.sum()
        last_close = prices[prices.date <= day.date].sort_values("date").groupby("ticker").close.last()
        cash = day.equity - sum(held[t] * last_close[t] for t in held.index)
        assert cash == pytest.approx(1000 - done.notional.sum(), abs=1e-6)


@settings(max_examples=40, deadline=None)
@given(markets())
def test_equity_moves_only_with_prices_on_no_trade_days(market):
    prices, weights = market
    result = backtest(prices, weights, 1000, 0.001)
    trade_dates = set(result.trades.date)
    closes = prices.pivot(index="date", columns="ticker", values="close").ffill()
    equity = result.equity.set_index("date").equity
    for before, day in zip(closes.index, closes.index[1:]):
        if day in trade_dates:
            continue
        held = result.trades[result.trades.date < day].groupby("ticker").shares.sum()
        move = sum(held[t] * (closes.loc[day, t] - closes.loc[before, t]) for t in held.index)
        assert equity[day] - equity[before] == pytest.approx(move, abs=1e-6)


@settings(max_examples=40, deadline=None)
@given(markets(), st.randoms(use_true_random=False))
def test_row_order_does_not_matter(market, rnd):
    prices, weights = market
    a = backtest(prices, weights, 1000, 0.001)
    order_p, order_w = list(range(len(prices))), list(range(len(weights)))
    rnd.shuffle(order_p), rnd.shuffle(order_w)
    b = backtest(prices.iloc[order_p], weights.iloc[order_w], 1000, 0.001)
    pd.testing.assert_frame_equal(a.equity, b.equity, check_exact=True)
    pd.testing.assert_frame_equal(a.trades, b.trades, check_exact=True)
