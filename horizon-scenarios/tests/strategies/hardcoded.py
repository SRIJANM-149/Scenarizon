"""Bad: only trades a ticker that is not in the file."""
from _common import load, month_starts, save

out, dates, closes = load()
save(out, [(dates[i], "NOTINFILE", 0.2) for i in month_starts(dates)])
