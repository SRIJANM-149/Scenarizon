"""NIFTY 500 constituent list: a CSV with `ticker` and `download_date` columns. Other columns are ignored."""
import csv
import datetime as dt
from dataclasses import dataclass
from pathlib import Path

from .config import InputError


@dataclass(frozen=True)
class Universe:
    tickers: list[str]  # sorted
    download_date: str


def load_universe(path) -> Universe:
    name = Path(path).name
    try:
        with open(path, encoding="utf-8-sig", newline="") as f:
            reader = csv.DictReader(f)
            missing = {"ticker", "download_date"} - set(reader.fieldnames or [])
            if missing:
                raise InputError(f"{name}: missing column {', '.join(sorted(missing))}")
            rows = [((r["ticker"] or "").strip(), (r["download_date"] or "").strip()) for r in reader]
    except (UnicodeDecodeError, csv.Error) as e:
        raise InputError(f"{name}: not a UTF-8 CSV file: {e}") from None
    tickers, dates = [t for t, _ in rows], {d for _, d in rows}
    if not tickers or "" in tickers:
        raise InputError(f"{name}: no tickers, or a row with an empty ticker")
    if len(set(tickers)) != len(tickers):
        raise InputError(f"{name}: a ticker is listed twice")
    if len(dates) != 1:
        raise InputError(f"{name}: download_date must be the same on every row")
    date = dates.pop()
    try:
        dt.datetime.strptime(date, "%Y-%m-%d")
    except ValueError:
        raise InputError(f"{name}: download_date must be YYYY-MM-DD, got {date!r}") from None
    return Universe(sorted(tickers), date)
