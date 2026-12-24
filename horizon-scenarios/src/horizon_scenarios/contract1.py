"""Contract 1: read, write and validate prices.csv and weights.csv. Uses nothing else from this package.

Dates stay ISO strings throughout: they sort and compare correctly and are written back unchanged.
Row numbers count the header as row 1, as a spreadsheet shows them.
"""
import csv
import datetime as dt
import math
import re
from functools import lru_cache
from pathlib import Path

import pandas as pd

PRICE_COLUMNS = ["date", "ticker", "open", "high", "low", "close", "volume"]
WEIGHT_COLUMNS = ["date", "ticker", "weight"]


class Contract1Error(ValueError):
    """A file breaks Contract 1. The message is one line: file, row, problem."""


@lru_cache(maxsize=20_000)
def _is_iso_date(text: str) -> bool:
    if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", text):
        return False
    try:
        dt.date.fromisoformat(text)
        return True
    except ValueError:
        return False


def _number(text: str) -> float:
    try:
        return float(text)
    except ValueError:
        return math.nan


def read_rows(path, header: list[str]):
    """Yield (row number, fields), after checking encoding, header and field count."""
    path = Path(path)
    n = 1
    try:
        with open(path, encoding="utf-8-sig", newline="") as f:
            reader = csv.reader(f)
            found = next(reader, [])
            if found != header:
                raise Contract1Error(f"{path.name} row 1: header must be {','.join(header)}")
            for n, row in enumerate(reader, start=2):
                if not row:
                    continue
                if len(row) != len(header):
                    raise Contract1Error(f"{path.name} row {n}: expected {len(header)} fields, found {len(row)}")
                yield n, row
    except UnicodeDecodeError:
        raise Contract1Error(f"{path.name} row {n}: not UTF-8 text") from None
    except csv.Error as e:
        raise Contract1Error(f"{path.name} row {n}: {e}") from None


def _check_key(name: str, n: int, date: str, ticker: str, seen: set) -> None:
    if not _is_iso_date(date):
        raise Contract1Error(f"{name} row {n}: bad date {date!r}")
    # Team output ends up in spreadsheets and Markdown, so nothing that could be a formula or a link is allowed.
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9&._-]*", ticker):
        raise Contract1Error(f"{name} row {n}: bad ticker {ticker!r}")
    if (date, ticker) in seen:
        raise Contract1Error(f"{name} row {n}: duplicate {ticker} on {date}")
    seen.add((date, ticker))


def _price_problem(o: float, h: float, l: float, c: float) -> str | None:
    for label, value in (("open", o), ("high", h), ("low", l), ("close", c)):
        if not 0 < value < math.inf:
            return f"bad {label}"
    if h < max(o, c):
        return "high below open or close"
    if l > min(o, c):
        return "low above open or close"
    return None


def read_prices(path, ticker: str | None = None, problems: list | None = None) -> pd.DataFrame:
    """Read a prices file.

    ticker: the file has no ticker column and every row belongs to this ticker.
    problems: collect bad price values as (ticker, date, problem) instead of raising on the first.
    """
    name = Path(path).name
    header = PRICE_COLUMNS if ticker is None else [c for c in PRICE_COLUMNS if c != "ticker"]
    rows, seen = [], set()
    for n, row in read_rows(path, header):
        if ticker is not None:
            row.insert(1, ticker)
        date, tick, *prices, volume = row
        _check_key(name, n, date, tick, seen)
        prices = [_number(p) for p in prices]
        problem = _price_problem(*prices)
        if problem and problems is None:
            raise Contract1Error(f"{name} row {n}: {problem} on {date}")
        if problem:
            problems.append((tick, date, problem))
        if not (volume.isascii() and volume.isdigit()):
            raise Contract1Error(f"{name} row {n}: bad volume on {date}")
        rows.append((date, tick, *prices, int(volume)))
    if not rows:
        raise Contract1Error(f"{name} row 2: no data rows")
    return pd.DataFrame(rows, columns=PRICE_COLUMNS).astype({"date": object, "ticker": object})


def read_weights(path) -> pd.DataFrame:
    """Read a weights file. A header with no rows is valid: the strategy never trades."""
    name = Path(path).name
    rows, seen = [], set()
    for n, (date, ticker, text) in read_rows(path, WEIGHT_COLUMNS):
        _check_key(name, n, date, ticker, seen)
        weight = _number(text)
        if not math.isfinite(weight):
            raise Contract1Error(f"{name} row {n}: bad weight on {date}")
        rows.append((date, ticker, weight))
    return pd.DataFrame(rows, columns=WEIGHT_COLUMNS).astype({"date": object, "ticker": object, "weight": float})


def _write(df: pd.DataFrame, path, columns: list[str]) -> None:
    # pandas writes floats with repr precision by default.
    df[columns].sort_values(["date", "ticker"]).to_csv(path, index=False, encoding="utf-8", lineterminator="\n")


def write_prices(df: pd.DataFrame, path) -> None:
    _write(df, path, PRICE_COLUMNS)


def write_weights(df: pd.DataFrame, path) -> None:
    _write(df, path, WEIGHT_COLUMNS)
