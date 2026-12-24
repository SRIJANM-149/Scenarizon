"""Contract 1 reading and writing for the test strategies. Standard library only, so each run is fast."""
import argparse
import csv


def load():
    """Return (output path, dates, {ticker: closes}). The fixture market has every ticker on every date."""
    p = argparse.ArgumentParser()
    p.add_argument("--data", required=True)
    p.add_argument("--out", required=True)
    a = p.parse_args()
    dates, closes = set(), {}
    with open(a.data, newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            dates.add(row["date"])
            closes.setdefault(row["ticker"], []).append(float(row["close"]))
    return a.out, sorted(dates), closes


def save(out, rows, header=("date", "ticker", "weight")):
    with open(out, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(rows)


def month_starts(dates, first=20):
    return [i for i in range(first, len(dates)) if dates[i][:7] != dates[i - 1][:7]]


def top(closes, score, n=5):
    return sorted(closes, key=lambda t: (-score(closes[t]), t))[:n]
