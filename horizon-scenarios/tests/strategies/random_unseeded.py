"""Bad: different picks on every run."""
import random

from _common import load, month_starts, save

out, dates, closes = load()
save(out, [(dates[i], t, 0.2) for i in month_starts(dates) for t in random.sample(sorted(closes), 5)])
