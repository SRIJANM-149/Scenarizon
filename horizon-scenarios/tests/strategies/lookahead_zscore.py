"""Bad: z-score against the mean and deviation of the whole file."""
from statistics import fmean, pstdev

from _common import load, save, top

out, dates, closes = load()
stats = {t: (fmean(c), pstdev(c)) for t, c in closes.items()}
rows = []
for i in range(20, len(dates)):
    z = {t: [(stats[t][0] - c[i]) / stats[t][1]] for t, c in closes.items()}
    rows += [(dates[i], t, 0.2) for t in top(z, lambda v: v[0])]
save(out, rows)
