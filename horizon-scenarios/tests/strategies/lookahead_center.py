"""Bad: ranks by a 20-day mean centred on today, so it reads 10 days ahead."""
from _common import load, save, top

out, dates, closes = load()


def score(c, i):
    window = c[i - 10:i + 10]
    return sum(window) / len(window) / c[i]


save(out, [(dates[i], t, 0.2) for i in range(20, len(dates)) for t in top(closes, lambda c: score(c, i))])
