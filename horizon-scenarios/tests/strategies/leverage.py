"""Bad: seven stocks at 0.2 sum to 1.4."""
from _common import load, month_starts, save

out, dates, closes = load()
save(out, [(dates[i], t, 0.2) for i in month_starts(dates) for t in sorted(closes)[:7]])
