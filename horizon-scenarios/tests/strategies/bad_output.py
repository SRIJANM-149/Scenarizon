"""Bad: wrong header."""
from _common import load, save

save(load()[0], [], header=("Date", "Symbol", "Weight"))
