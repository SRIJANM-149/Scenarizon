"""Load the source price data and report suspicious rows. Nothing is ever fixed here."""
import hashlib
from dataclasses import dataclass
from pathlib import Path

import pandas as pd

from .config import Config, InputError
from .contract1 import read_prices


@dataclass(frozen=True)
class DataIssue:
    ticker: str
    date: str
    kind: str
    detail: str = ""


@dataclass(frozen=True)
class SourceData:
    prices: pd.DataFrame  # Contract 1 columns, sorted by date then ticker
    issues: list[DataIssue]  # sorted by ticker then date
    sha256: str


def load_source(path, config: Config) -> SourceData:
    """path is a folder of <TICKER>.csv files, or one long CSV in Contract 1 format."""
    path = Path(path)
    problems: list[tuple[str, str, str]] = []
    digest = hashlib.sha256()
    if path.is_dir():
        files = sorted(path.glob("*.csv"), key=lambda f: f.name)
        if not files:
            raise InputError(f"no .csv files in {path}")
        frames = []
        for f in files:
            digest.update(f.name.encode() + b"\0" + f.read_bytes())
            frames.append(read_prices(f, ticker=f.stem, problems=problems))
        prices = pd.concat(frames, ignore_index=True)
    else:
        digest.update(path.read_bytes())
        prices = read_prices(path, problems=problems)

    issues = [DataIssue(*p) for p in problems]
    # The trading calendar is every date on which any ticker has a row.
    position = {d: i for i, d in enumerate(sorted(prices["date"].unique()))}
    for ticker, df in prices.sort_values("date").groupby("ticker"):
        dates, closes = df["date"].tolist(), df["close"].tolist()
        for before, today, c0, c1 in zip(dates, dates[1:], closes, closes[1:]):
            missing = position[today] - position[before] - 1
            if missing > config.max_gap_days:
                issues.append(DataIssue(ticker, today, "missing data", f"{missing} trading days after {before}"))
            if c0 > 0 and c1 > 0 and abs(c1 / c0 - 1) > config.split_move:
                issues.append(DataIssue(ticker, today, "suspected unadjusted split or bonus", f"{c1 / c0 - 1:+.1%} in one day"))
    return SourceData(prices.sort_values(["date", "ticker"], ignore_index=True),
                      sorted(issues, key=lambda i: (i.ticker, i.date, i.kind)), digest.hexdigest())
