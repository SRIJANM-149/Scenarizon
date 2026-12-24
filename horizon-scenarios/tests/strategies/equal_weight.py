"""Top 5 by 20-day momentum, 0.2 each, monthly."""
from _common import load, month_starts, save, top

out, dates, closes = load()
save(out, [(dates[i], t, 0.2) for i in month_starts(dates) for t in top(closes, lambda c: c[i] / c[i - 20])])
