"""Weight rule checks. Reports violations; never changes the weights."""
import math
from dataclasses import dataclass

import pandas as pd

from .config import Config


@dataclass(frozen=True)
class Violation:
    date: str
    ticker: str  # empty when the rule is about the whole date
    rule: str
    value: float


def check_constraints(weights: pd.DataFrame, prices: pd.DataFrame, config: Config) -> list[Violation]:
    tickers = set(prices["ticker"])
    first, last = prices["date"].min(), prices["date"].max()
    found = []
    by_date: dict[str, list[float]] = {}
    for date, ticker, weight in weights.sort_values(["date", "ticker"])[["date", "ticker", "weight"]].itertuples(index=False):
        by_date.setdefault(date, []).append(weight)
        if weight < 0:
            found.append(Violation(date, ticker, "negative weight", weight))
        if weight > config.max_weight + config.weight_sum_tol:
            found.append(Violation(date, ticker, "weight above maximum", weight))
        if ticker not in tickers:
            found.append(Violation(date, ticker, "ticker not in prices.csv", weight))
        if not first <= date <= last:
            found.append(Violation(date, ticker, "date outside prices.csv", weight))
    for date, values in by_date.items():
        total = math.fsum(values)
        if total > 1 + config.weight_sum_tol:
            found.append(Violation(date, "", "weights sum above 1", total))
    return sorted(found, key=lambda v: (v.date, v.ticker, v.rule))
