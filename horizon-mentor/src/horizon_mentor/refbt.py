"""Reference backtester: the answer key. Plain loops, one block per rule, rule IDs from the README table."""
from bisect import bisect_right
from dataclasses import dataclass

import pandas as pd

MIN_TRADE_SHARES = 1e-12  # R6


@dataclass(frozen=True)
class BacktestResult:
    equity: pd.DataFrame  # date, equity (at the close)
    trades: pd.DataFrame  # date, ticker, shares, price, notional, cost; sells are negative
    open_equity: pd.DataFrame  # date, equity (at the open, before that day's trades); used for turnover


def backtest(prices: pd.DataFrame, weights: pd.DataFrame, cash: float, cost: float) -> BacktestResult:
    # R11: sort both inputs, so row order cannot matter.
    prices = prices.sort_values(["date", "ticker"])
    weights = weights.sort_values(["date", "ticker"])

    bars: dict[str, dict[str, tuple[float, float]]] = {}  # date -> ticker -> (open, close)
    for date, ticker, open_, close in zip(prices["date"], prices["ticker"], prices["open"], prices["close"]):
        bars.setdefault(date, {})[ticker] = (open_, close)
    trading_dates = sorted(bars)

    # R2: all rows of one date together are the full target.
    decisions: dict[str, dict[str, float]] = {}
    for date, ticker, weight in zip(weights["date"], weights["ticker"], weights["weight"]):
        decisions.setdefault(date, {})[ticker] = weight

    # R1, R9: a decision dated d executes on the first trading date after d, whether or not d is one itself.
    # R8: with no trading date after d, it never executes.
    # Two decisions that reach the same open: the later one replaces the earlier one.
    targets: dict[str, dict[str, float]] = {}
    for date in sorted(decisions):
        position = bisect_right(trading_dates, date)
        if position < len(trading_dates):
            targets[trading_dates[position]] = decisions[date]

    shares: dict[str, float] = {}
    last_close: dict[str, float] = {}
    equity_rows, open_rows, trade_rows = [], [], []

    for today in trading_dates:
        bar = bars[today]

        # R4: portfolio value at the open. A held ticker with no row today counts at its last known close.
        value = cash
        for ticker in sorted(shares):
            price = bar[ticker][0] if ticker in bar else last_close[ticker]
            value += shares[ticker] * price
        open_rows.append((today, value))

        # R3: no decision for today means no trading, holdings drift.
        if today in targets:
            target = targets[today]
            for ticker in sorted(set(shares) | set(target)):
                # R7: no row today, so no trade; the shares stay and the target lapses.
                if ticker not in bar:
                    continue
                price = bar[ticker][0]

                # R4: target shares, fractions allowed. R2: a held ticker without a target row goes to 0.
                wanted = target.get(ticker, 0.0) * value / price
                change = wanted - shares.get(ticker, 0.0)

                # R6: no trade, no cost.
                if abs(change) < MIN_TRADE_SHARES:
                    continue

                # R5: cost on the traded value, buys and sells. R12: cash may go below 0, nothing is rescaled.
                notional = change * price
                fee = cost * abs(notional)
                cash -= notional + fee
                shares[ticker] = wanted
                trade_rows.append((today, ticker, change, price, notional, fee))
            shares = {t: s for t, s in shares.items() if s != 0}

        # R10: equity at the close, using the last known close for a ticker without a row.
        for ticker, (_, close) in bar.items():
            last_close[ticker] = close
        equity = cash
        for ticker in sorted(shares):
            equity += shares[ticker] * last_close[ticker]
        equity_rows.append((today, equity))

    return BacktestResult(
        equity=pd.DataFrame(equity_rows, columns=["date", "equity"]),
        trades=pd.DataFrame(trade_rows, columns=["date", "ticker", "shares", "price", "notional", "cost"]),
        open_equity=pd.DataFrame(open_rows, columns=["date", "equity"]),
    )
