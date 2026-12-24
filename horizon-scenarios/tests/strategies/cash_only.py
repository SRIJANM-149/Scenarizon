"""Never trades."""
from _common import load, save

save(load()[0], [])
