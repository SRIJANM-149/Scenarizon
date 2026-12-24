"""Truncation check: hide the future and see whether past weights change.

It can show that a strategy reads the future. It cannot prove that one does not.
"""
import tempfile
from dataclasses import dataclass, field, replace
from pathlib import Path

import pandas as pd

from . import contract1
from .config import Config, InputError
from .execute import Strategy, execute, prepare_strategy
from .scenario import Scenario, load_scenario

CLEAN, SUSPECT, INCONCLUSIVE, NOT_RUN = "CLEAN", "LOOKAHEAD_SUSPECT", "INCONCLUSIVE", "NOT_RUN"


@dataclass(frozen=True)
class Finding:
    cut: str
    date: str
    ticker: str
    weight_full: float
    weight_cut: float


@dataclass(frozen=True)
class LookaheadResult:
    status: str
    scenario: str = ""
    cuts: list[str] = field(default_factory=list)
    findings: list[Finding] = field(default_factory=list)  # first difference of each cut
    reason: str = ""  # why the check is inconclusive, never for a team report


def cut_dates(dates: list[str], cuts: int) -> list[str]:
    return [dates[len(dates) * k // (cuts + 1)] for k in range(1, cuts + 1)]


def _first_difference(full: pd.DataFrame, part: pd.DataFrame, cut: str, tol: float) -> Finding | None:
    a, b = ({(d, t): w for d, t, w in df[["date", "ticker", "weight"]].itertuples(index=False) if d <= cut}
            for df in (full, part))
    for key in sorted(a.keys() | b.keys()):
        if abs(a.get(key, 0.0) - b.get(key, 0.0)) > tol:  # a missing row counts as weight 0
            return Finding(cut, *key, a.get(key, 0.0), b.get(key, 0.0))
    return None


def check_strategy(strategy: Strategy, scenario: Scenario, config: Config) -> LookaheadResult:
    dates = sorted(d for d in scenario.prices["date"].unique() if d >= scenario.eval_start)
    if len(dates) <= config.lookahead_cuts:
        raise InputError(f"{scenario.id}: the evaluation window is too short for {config.lookahead_cuts} cuts")
    cuts = cut_dates(dates, config.lookahead_cuts)

    full = execute(strategy, scenario.prices_path, config)
    if full.flags:  # a strategy that differs between identical runs would look like look-ahead
        return LookaheadResult(INCONCLUSIVE, scenario.id, cuts, [],
                               f"full file: {', '.join(sorted(full.flags))} {full.error}".strip())
    once = replace(config, runs_for_determinism=1)  # the full file has just been run repeatedly
    findings, failures = [], []
    with tempfile.TemporaryDirectory(prefix="hscen-") as tmp:
        for cut in cuts:
            path = Path(tmp) / "prices.csv"
            contract1.write_prices(scenario.prices[scenario.prices["date"] <= cut], path)
            part = execute(strategy, path, once)
            if part.flags:
                failures.append(f"file cut at {cut}: {', '.join(sorted(part.flags))} {part.error}".strip())
                continue
            finding = _first_difference(full.weights, part.weights, cut, config.lookahead_tol)
            if finding:
                findings.append(finding)
    status = SUSPECT if findings else INCONCLUSIVE if failures else CLEAN
    return LookaheadResult(status, scenario.id, cuts, findings, "; ".join(failures))


def lookahead_check(repo, scenario_dir, config: Config, local: bool = False) -> LookaheadResult:
    """Run the truncation check of one team repo on one scenario folder."""
    scenario = load_scenario(scenario_dir)
    return check_strategy(prepare_strategy(repo, config, local), scenario, config)
