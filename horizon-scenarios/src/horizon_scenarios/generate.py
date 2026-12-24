"""Build and validate scenarios S01, S02, ..."""
import hashlib
import json
import logging
import secrets
from dataclasses import asdict, dataclass
from pathlib import Path

import numpy as np
import pandas as pd

from . import __version__, contract1
from .config import Config, InputError
from .constraints import check_constraints
from .data import DataIssue, SourceData, load_source
from .metrics import compute_metrics
from .refbt import backtest
from .scenario import Scenario, file_sha256, load_scenario
from .universe import load_universe

log = logging.getLogger("horizon_scenarios")


def read_scenarios_manifest(folder) -> dict:
    path = Path(folder) / "manifest.json"
    if not path.is_file():
        raise InputError(f"no manifest.json in {folder}")
    try:
        manifest = json.loads(path.read_text(encoding="utf-8"))
        for entry in manifest["scenarios"].values():
            entry["prices_sha256"], entry["eval_start"]
        manifest["universe_date"]
    except (ValueError, KeyError, TypeError, AttributeError):
        raise InputError(f"{path}: not a scenario manifest") from None
    return manifest


# ---------------------------------------------------------------- generating

@dataclass(frozen=True)
class GenerateResult:
    scenario_ids: list[str]
    seed_created: bool
    issues: list[DataIssue]
    missing_tickers: list[str]  # in the universe file but not in the data


def _read_or_create_seed(path: Path) -> tuple[int, bool]:
    created = not path.exists()
    if created:
        with open(path, "x", encoding="utf-8", newline="\n") as f:
            f.write(f"{secrets.randbits(64)}\n")
        log.info("created seed file %s", path)
    text = path.read_text(encoding="utf-8").strip()
    if not (text.isascii() and text.isdigit() and int(text) < 2**64):
        raise InputError(f"{path}: expected one 64-bit whole number")
    return int(text), created


def _usable_rows(source: SourceData, tickers: list[str], calendar: list[str]) -> np.ndarray:
    """usable[i, j]: ticker j has a row with no reported issue on calendar date i."""
    dates, names = pd.Index(calendar), pd.Index(tickers)
    usable = np.zeros((len(dates), len(names)), dtype=bool)
    rows = source.prices[source.prices["date"].isin(dates) & source.prices["ticker"].isin(names)]
    usable[dates.get_indexer(rows["date"]), names.get_indexer(rows["ticker"])] = True
    for issue in source.issues:
        i, j = dates.get_indexer([issue.date])[0], names.get_indexer([issue.ticker])[0]
        if i >= 0 and j >= 0:
            usable[i, j] = False
    return usable


def _draw(rng: np.random.Generator, usable: np.ndarray, config: Config) -> tuple[int, int, np.ndarray] | str:
    """Return (first row, end row, chosen columns), or a message saying why no window worked."""
    shortest, longest = (int(y * config.trading_days_per_year) for y in (config.eval_years_min, config.eval_years_max))
    most = 0
    for _ in range(config.max_window_attempts):
        length = config.warmup_trading_days + int(rng.integers(shortest, longest + 1))
        if length > len(usable):
            continue
        first = int(rng.integers(0, len(usable) - length + 1))
        complete = np.flatnonzero(usable[first:first + length].all(axis=0))
        most = max(most, len(complete))
        if len(complete) >= config.stocks_per_scenario:
            return first, first + length, np.sort(rng.choice(complete, config.stocks_per_scenario, replace=False))
    return (f"no usable window in {config.max_window_attempts} attempts; at most {most} tickers had complete, "
            f"flag-free data and {config.stocks_per_scenario} are needed ({len(usable)} trading days between "
            f"{config.window_start} and {config.window_end})")


def _smoke_check(scenario: Scenario, config: Config) -> None:
    """Backtest holding cash and holding every stock equally, rebalanced monthly."""
    dates = sorted(scenario.prices["date"].unique())
    tickers = sorted(scenario.prices["ticker"].unique())
    weight = min(config.max_weight, 1 / len(tickers))
    months = [d for before, d in zip(dates, dates[1:]) if d[:7] != before[:7]]
    equal = pd.DataFrame([(d, t, weight) for d in months for t in tickers], columns=contract1.WEIGHT_COLUMNS)
    for name, weights in (("cash", equal.iloc[:0]), ("equal weight", equal)):
        result = backtest(scenario.prices, weights, config.cash, config.cost)
        metrics = compute_metrics(result.equity, scenario.eval_start, config, result.trades, result.open_equity)
        if check_constraints(weights, scenario.prices, config) or metrics.cagr is None or metrics.zero_vol != (name == "cash"):
            raise InputError(f"{scenario.id}: the {name} smoke strategy gave an impossible result: {metrics}")


def _write_text(path: Path, text: str) -> None:
    path.write_text(text, encoding="utf-8", newline="\n")


def generate_scenarios(data, universe, seed_file, out, config: Config) -> GenerateResult:
    """Write S01.. and manifest.json into out, which must be empty or absent."""
    out = Path(out)
    if out.exists() and any(out.iterdir()):
        raise InputError(f"{out} is not empty; scenarios are never overwritten")
    members = load_universe(universe)
    source = load_source(data, config)
    available = set(source.prices["ticker"])
    tickers = [t for t in members.tickers if t in available]
    calendar = sorted(d for d in source.prices["date"].unique() if config.window_start <= d <= config.window_end)
    usable = _usable_rows(source, tickers, calendar)
    seed, seed_created = _read_or_create_seed(Path(seed_file))

    # One child seed per scenario, so the draws of one never affect another.
    ids = [f"S{i:02d}" for i in range(1, config.n_scenarios + 1)]
    draws = {}
    for sid, child in zip(ids, np.random.SeedSequence(seed).spawn(len(ids))):
        draws[sid] = _draw(np.random.default_rng(child), usable, config)
        if isinstance(draws[sid], str):
            raise InputError(f"{sid}: {draws[sid]}")

    entries = {}
    for sid, (first, end, chosen) in draws.items():
        folder = out / sid
        folder.mkdir(parents=True)
        dates, names = calendar[first:end], [tickers[j] for j in chosen]
        prices = source.prices
        contract1.write_prices(prices[prices["date"].between(dates[0], dates[-1]) & prices["ticker"].isin(names)],
                               folder / "prices.csv")
        _write_text(folder / "eval_start.txt", dates[config.warmup_trading_days] + "\n")
        _write_text(folder / "tickers.txt", "\n".join(names) + "\n")
        scenario = load_scenario(folder)  # re-reads prices.csv through contract1
        _smoke_check(scenario, config)
        entries[sid] = {"prices_sha256": scenario.sha256, "eval_start": scenario.eval_start}

    # No timestamps and no paths: the same inputs must give the same bytes.
    _write_text(out / "manifest.json", json.dumps({
        "package_version": __version__,
        "seed_sha256": hashlib.sha256(str(seed).encode()).hexdigest(),  # of the number, so line endings do not matter
        "universe_date": members.download_date,
        "data_sha256": source.sha256,
        "config": asdict(config),
        "scenarios": entries,
    }, indent=2) + "\n")
    return GenerateResult(ids, seed_created, source.issues, sorted(set(members.tickers) - available))


# ---------------------------------------------------------------- validating

@dataclass(frozen=True)
class ValidationResult:
    checked: int
    problems: list[str]


def validate_scenarios(folder) -> ValidationResult:
    """Re-check every scenario folder against manifest.json."""
    folder = Path(folder)
    entries = read_scenarios_manifest(folder)["scenarios"]
    problems = []
    for sid, entry in entries.items():
        try:
            scenario = load_scenario(folder / sid)
            tickers = (folder / sid / "tickers.txt").read_text(encoding="utf-8").split("\n")[:-1]
        except (InputError, contract1.Contract1Error, OSError) as e:
            problems.append(f"{sid}: {e}")
            continue
        if scenario.sha256 != entry["prices_sha256"]:
            problems.append(f"{sid}: prices.csv does not match the hash in manifest.json")
        if scenario.eval_start != entry["eval_start"]:
            problems.append(f"{sid}: eval_start.txt does not match manifest.json")
        if tickers != sorted(scenario.prices["ticker"].unique()):
            problems.append(f"{sid}: tickers.txt does not match prices.csv")
    for extra in sorted(p.name for p in folder.iterdir() if p.is_dir() and p.name not in entries):
        problems.append(f"{extra}: not in manifest.json")
    return ValidationResult(len(entries), problems)
