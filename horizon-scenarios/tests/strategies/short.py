"""Bad: one negative weight."""
from _common import load, month_starts, save

out, dates, closes = load()
a, b = sorted(closes)[:2]
save(out, [row for i in month_starts(dates) for row in ((dates[i], a, 0.2), (dates[i], b, -0.1))])
