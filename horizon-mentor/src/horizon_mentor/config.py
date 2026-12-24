"""Every tunable value, in one frozen dataclass."""
import datetime as dt
import math
from dataclasses import dataclass, fields
from pathlib import Path

import yaml


class InputError(ValueError):
    """Something the caller supplied is missing or wrong."""


@dataclass(frozen=True)
class Config:
    # Scenario generation
    n_scenarios: int = 30
    stocks_per_scenario: int = 30
    eval_years_min: float = 2  # PROPOSED
    eval_years_max: float = 4  # PROPOSED
    warmup_trading_days: int = 252  # PROPOSED
    window_start: str = "2012-01-01"  # PROPOSED
    window_end: str = "2025-12-31"  # PROPOSED
    trading_days_per_year: int = 252  # window lengths and CAGR
    max_window_attempts: int = 50
    # Source data checks
    split_move: float = 0.40
    max_gap_days: int = 5
    # Backtest and weight rules
    cash: float = 1_000_000
    cost: float = 0.001
    max_weight: float = 0.20
    weight_sum_tol: float = 1e-9
    # Metrics
    sharpe_annualisation: float = 252  # PROPOSED, risk-free rate 0
    zero_vol_tol: float = 1e-12
    report_decimals: int = 4
    # Running a strategy
    timeout_s: float = 300
    build_timeout_s: float = 1800
    runs_for_determinism: int = 2
    stderr_tail_lines: int = 50
    max_weights_mb: float = 50
    docker_cpus: float = 2
    docker_memory: str = "4g"
    # Look-ahead check
    lookahead_cuts: int = 5
    lookahead_tol: float = 1e-9

    def __post_init__(self):
        for f in fields(self):
            value = getattr(self, f.name)
            if f.type is str:
                ok = isinstance(value, str)
            else:
                kinds = int if f.type is int else (int, float)
                ok = isinstance(value, kinds) and not isinstance(value, bool) and math.isfinite(value) and value >= 0
            if not ok:
                raise InputError(f"config: bad value for {f.name}: {value!r}")
        for name in ("n_scenarios", "stocks_per_scenario", "max_window_attempts", "runs_for_determinism",
                     "lookahead_cuts", "trading_days_per_year"):
            if getattr(self, name) < 1:
                raise InputError(f"config: {name} must be at least 1")
        for name in ("window_start", "window_end"):
            try:
                dt.datetime.strptime(getattr(self, name), "%Y-%m-%d")
            except ValueError:
                raise InputError(f"config: {name} must be YYYY-MM-DD") from None
        if self.eval_years_min > self.eval_years_max:
            raise InputError("config: eval_years_min is above eval_years_max")

    @classmethod
    def from_yaml(cls, path) -> "Config":
        try:
            raw = yaml.safe_load(Path(path).read_text(encoding="utf-8-sig")) or {}
        except (yaml.YAMLError, UnicodeDecodeError) as e:
            raise InputError(f"{path}: not valid YAML: {e}") from None
        if not isinstance(raw, dict):
            raise InputError(f"{path}: expected 'name: value' lines")
        unknown = [str(k) for k in raw if k not in {f.name for f in fields(cls)}]
        if unknown:
            raise InputError(f"{path}: unknown config fields: {', '.join(unknown)}")
        # YAML turns an unquoted 2012-01-01 into a date object.
        return cls(**{k: v.isoformat() if isinstance(v, dt.date) else v for k, v in raw.items()})
