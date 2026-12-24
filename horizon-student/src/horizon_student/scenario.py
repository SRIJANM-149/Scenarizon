"""One scenario folder: prices.csv and eval_start.txt."""
import hashlib
from dataclasses import dataclass
from pathlib import Path

import pandas as pd

from . import contract1
from .config import InputError


@dataclass(frozen=True)
class Scenario:
    id: str
    prices_path: Path
    prices: pd.DataFrame
    eval_start: str
    sha256: str


def file_sha256(path) -> str:
    with open(path, "rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def load_scenario(folder) -> Scenario:
    folder = Path(folder)
    prices_path = folder / "prices.csv"
    prices = contract1.read_prices(prices_path)
    eval_start = (folder / "eval_start.txt").read_text(encoding="utf-8").strip()
    if eval_start not in set(prices["date"]):
        raise InputError(f"{folder.name}: eval_start.txt is not a date in prices.csv")
    return Scenario(folder.name, prices_path, prices, eval_start, file_sha256(prices_path))
