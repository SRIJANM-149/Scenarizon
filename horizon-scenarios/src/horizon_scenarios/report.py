"""Write the results of one team. team/ is safe to send; mentor/ is private.

Nothing that identifies a scenario's contents (tickers, dates, window lengths, stderr, error text) may reach team/.
"""
import csv
import io
import json
import os
from collections import Counter
from dataclasses import asdict, dataclass
from pathlib import Path

from . import contract1
from .config import Config
from .constraints import Violation
from .execute import Execution
from .lookahead import CLEAN, INCONCLUSIVE, NOT_RUN, SUSPECT, LookaheadResult
from .metrics import METRIC_NAMES, Metrics, aggregate
from .refbt import BacktestResult

FLAG_ORDER = ["OK", "TIMEOUT", "CRASH", "NONDETERMINISTIC", "CONSTRAINT_BREACH", "ZERO_VOL", SUSPECT]


@dataclass
class ScenarioResult:
    id: str
    sha256: str
    window: tuple[str, str, str]  # first date, evaluation start, last date; mentor report only
    flags: set[str]
    execution: Execution
    violations: list[Violation]
    backtest: BacktestResult | None
    metrics: Metrics | None


def write_text(path: Path, text: str) -> None:
    """Replace the file in one step, so an interrupted run never leaves half a file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_name(path.name + ".part")
    part.write_text(text, encoding="utf-8", newline="\n")
    os.replace(part, path)


def _csv_text(rows) -> str:
    buffer = io.StringIO()
    csv.writer(buffer, lineterminator="\n").writerows(rows)
    return buffer.getvalue()


def _flags(flags: set[str]) -> str:
    return " ".join(sorted(flags, key=FLAG_ORDER.index))


def _number(value: float | None, config: Config) -> str:
    # Adding 0.0 turns -0.0 into 0.0.
    return "" if value is None else f"{round(value, config.report_decimals) + 0.0:.{config.report_decimals}f}"


def _table(results: list[ScenarioResult], config: Config, tolerated: frozenset[str] = frozenset({"OK"})) -> list[list[str]]:
    """One row per scenario, then the aggregate rows over scenarios whose flags are all tolerated."""
    rows = [["scenario", *METRIC_NAMES, "flags"]]
    for r in results:
        values = [_number(getattr(r.metrics, m), config) if r.metrics else "" for m in METRIC_NAMES]
        rows.append([r.id, *values, _flags(r.flags)])
    counted = [r.metrics for r in results if r.flags <= tolerated and r.metrics]
    for name, stats in aggregate(counted).items():
        if name == "sharpe_gt_0":
            values = [str(stats["sharpe"]), "", "", ""]
        else:
            values = [_number(stats[m], config) for m in METRIC_NAMES]
        rows.append([name, *values, f"excluded={len(results) - len(counted)}"])
    return rows


def _markdown(rows: list[list[str]]) -> str:
    head, *body = rows
    return "\n".join("| " + " | ".join(r) + " |" for r in [head, ["---"] * len(head), *body])


def _summary(title: str, results: list[ScenarioResult], lookahead: LookaheadResult, config: Config) -> str:
    look = {
        CLEAN: "No look-ahead found by the truncation check.",
        SUSPECT: "The truncation check found past weights that change when later prices are hidden. "
                 "A mentor will review the code.",
        INCONCLUSIVE: "The truncation check could not be completed, so it says nothing about look-ahead.",
        NOT_RUN: "The truncation check was not run.",
    }[lookahead.status]
    meanings = {
        "OK": "the strategy ran and broke no rule.",
        "TIMEOUT": f"a run took longer than {config.timeout_s:g} seconds and was stopped.",
        "CRASH": "a run exited with an error, or weights.csv was missing or not in Contract 1 format.",
        "NONDETERMINISTIC": "two runs on the same file gave different weights. The first run is used.",
        "CONSTRAINT_BREACH": "a weight rule was broken: long-only, the per-stock limit, no leverage, or a ticker or "
                             "date outside the file. The weights were tested as given.",
        "ZERO_VOL": "equity never moved, so there is no Sharpe ratio.",
        SUSPECT: "past weights changed when later prices were hidden.",
    }
    return f"""# {title}

Evidence for your presentation, not a ranking.

{_markdown(_table(results, config))}

`cagr` is a fraction (0.12 is 12%). `max_dd` is a percentage (12 is 12%). `turnover` is the mean traded value per day as a
fraction of equity. The rows below the scenarios cover only scenarios with no flag other than OK; `excluded` counts
the rest. `sharpe_gt_0` is the number of those scenarios with a Sharpe ratio above 0.

## Look-ahead check

{look}

## Flags

{chr(10).join(f"- `{name}`: {meanings[name]}" for name in FLAG_ORDER)}
"""


def _indent(text: str) -> str:
    """Show text as a code block. Needed for all text a strategy can influence: a link could leak hidden data."""
    return "\n".join("    " + line for line in text.splitlines())


def _mentor_summary(team: str, results: list[ScenarioResult], lookahead: LookaheadResult, universe_date: str,
                    config: Config) -> str:
    parts = [_summary(f"{team}: mentor summary (private)", results, lookahead, config)]
    if any("CONSTRAINT_BREACH" in r.flags for r in results):
        with_breaches = _table(results, config, frozenset({"OK", "CONSTRAINT_BREACH"}))
        parts.append("## Aggregates including CONSTRAINT_BREACH scenarios\n\nWhether these results count is a mentor "
                     "decision.\n\n" + _markdown([with_breaches[0], *with_breaches[1 + len(results):]]))
    parts.append("## Windows\n\n" + _markdown(
        [["scenario", "first date", "evaluation start", "last date", "seconds per run"]]
        + [[r.id, *r.window, ", ".join(f"{t:.1f}" for t in r.execution.wall_times)] for r in results]))
    lines = [f"- cut {f.cut}: first difference on {f.date}, {f.ticker}: {f.weight_full!r} with the full file, "
             f"{f.weight_cut!r} with the cut file" for f in lookahead.findings]
    if lookahead.reason:
        lines.append(f"Could not compare:\n\n{_indent(lookahead.reason)}")
    parts.append("## Look-ahead findings\n\n" + ("\n".join(lines) or "None."))
    counts = Counter((r.id, v.rule) for r in results for v in r.violations)
    parts.append("## Violations\n\n" + (_markdown([["scenario", "rule", "count"]] + [[*k, str(n)] for k, n in counts.items()])
                                        + "\n\nEvery violation is in constraints.csv." if counts else "None."))
    failed = [r for r in results if r.execution.error]
    parts.append("## Crashes and timeouts\n\n" + ("\n\n".join(
        f"{r.id}:\n\n{_indent(r.execution.error)}\n\n{_indent(r.execution.stderr_tail)}".rstrip() for r in failed) or "None."))
    parts.append(f"""## Survivorship bias

Stocks are drawn from the NIFTY 500 list downloaded on {universe_date}. Companies that left the index or were delisted
before then can never be drawn, so historical returns in these scenarios are biased upwards.""")
    return "\n\n".join(p.strip() for p in parts) + "\n"


def write_scenario_files(mentor: Path, r: ScenarioResult) -> None:
    folder = mentor / "per_scenario" / r.id
    folder.mkdir(parents=True, exist_ok=True)
    for name in ("weights.csv", "equity.csv", "trades.csv"):  # left over from an earlier version of this scenario
        (folder / name).unlink(missing_ok=True)
    write_text(folder / "stderr_tail.txt", r.execution.stderr_tail)
    if r.execution.weights is not None:
        contract1.write_weights(r.execution.weights, folder / "weights.csv")
    if r.backtest:
        r.backtest.equity.to_csv(folder / "equity.csv", index=False, lineterminator="\n")
        r.backtest.trades.to_csv(folder / "trades.csv", index=False, lineterminator="\n")


def write_reports(out: Path, team: str, results: list[ScenarioResult], lookahead: LookaheadResult, run_manifest: dict,
                  universe_date: str, config: Config) -> None:
    mentor = out / "mentor"
    write_text(mentor / "run_manifest.json", json.dumps(run_manifest, indent=2) + "\n")
    write_text(mentor / "lookahead.json", json.dumps(asdict(lookahead), indent=2) + "\n")
    write_text(mentor / "constraints.csv", _csv_text(
        [["scenario", "date", "ticker", "rule", "value"]]
        + [[r.id, v.date, v.ticker, v.rule, v.value] for r in results for v in r.violations]))
    write_text(mentor / "mentor_summary.md", _mentor_summary(team, results, lookahead, universe_date, config))
    write_text(out / "team" / "scenario_results.csv", _csv_text(_table(results, config)))
    write_text(out / "team" / "summary.md", _summary(f"{team}: hidden scenario results", results, lookahead, config))
