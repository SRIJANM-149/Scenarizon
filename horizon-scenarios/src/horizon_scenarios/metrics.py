"""Sharpe, CAGR, max drawdown, turnover, and their aggregates across scenarios."""
import math
from dataclasses import dataclass

import numpy as np
import pandas as pd

from .config import Config, InputError

METRIC_NAMES = ["sharpe", "cagr", "max_dd", "turnover"]


@dataclass(frozen=True)
class Metrics:
    sharpe: float | None  # None when volatility is 0 or equity reached 0
    cagr: float | None  # fraction, 0.12 = 12%
    max_dd: float  # positive percentage, 12.0 = 12%
    turnover: float | None  # fraction of equity per day; None without trades
    zero_vol: bool


def compute_metrics(equity: pd.DataFrame, eval_start: str, config: Config,
                    trades: pd.DataFrame | None = None, open_equity: pd.DataFrame | None = None) -> Metrics:
    """Metrics on dates >= eval_start. Turnover needs both trades and open_equity from the backtest."""
    e = equity.loc[equity["date"] >= eval_start, "equity"].to_numpy(dtype=float)
    if len(e) < 3:
        raise InputError(f"the evaluation window from {eval_start} has {len(e)} dates, at least 3 are needed")

    sharpe = cagr = None
    zero_vol = False
    # Returns mean nothing once equity has been at or below 0. Only a rule-breaking strategy gets there.
    if np.isfinite(e).all() and (e > 0).all():
        r = e[1:] / e[:-1] - 1
        sd = r.std(ddof=1)
        zero_vol = bool(sd <= config.zero_vol_tol)
        if not zero_vol:
            sharpe = float(r.mean() / sd * math.sqrt(config.sharpe_annualisation))
        cagr = float((e[-1] / e[0]) ** (config.trading_days_per_year / len(r)) - 1)

    max_dd = float((1 - e / np.maximum.accumulate(e)).max() * 100)

    turnover = None
    if trades is not None and open_equity is not None:
        opens = open_equity[open_equity["date"] >= eval_start].set_index("date")["equity"]
        traded = trades["notional"].abs().groupby(trades["date"]).sum().reindex(opens.index, fill_value=0.0)
        turnover = float((traded / opens).mean())
    return Metrics(sharpe, cagr, max_dd, turnover, zero_vol)


def aggregate(rows: list[Metrics]) -> dict[str, dict[str, float | None]]:
    """mean, sd, min, median and max of each metric, and the number of rows with Sharpe above 0."""
    out: dict[str, dict] = {s: {} for s in ("mean", "sd", "min", "median", "max")}
    for name in METRIC_NAMES:
        v = np.array([getattr(m, name) for m in rows if getattr(m, name) is not None], dtype=float)
        for stat, fn in (("mean", np.mean), ("min", np.min), ("median", np.median), ("max", np.max)):
            out[stat][name] = float(fn(v)) if len(v) else None
        out["sd"][name] = float(v.std(ddof=1)) if len(v) > 1 else None
    out["sharpe_gt_0"] = {"sharpe": sum(1 for m in rows if m.sharpe is not None and m.sharpe > 0)}
    return out
