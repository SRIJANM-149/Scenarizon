"""Bad: ranks by the next day's return."""
from _common import load, save, top

out, dates, closes = load()
save(out, [(dates[i], t, 0.2) for i in range(len(dates) - 1) for t in top(closes, lambda c: c[i + 1] / c[i])])
