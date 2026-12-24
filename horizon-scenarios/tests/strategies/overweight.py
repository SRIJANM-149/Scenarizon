"""Bad: half the portfolio in one stock."""
from _common import load, month_starts, save

out, dates, closes = load()
save(out, [(dates[i], min(closes), 0.5) for i in month_starts(dates)])
