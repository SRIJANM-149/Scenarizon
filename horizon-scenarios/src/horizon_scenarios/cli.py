"""Command line. Every command is a thin wrapper over a function in the public API."""
import argparse
import dataclasses
import logging
import sys

import pandas as pd

from . import __version__
from .config import Config, InputError
from .contract1 import Contract1Error, read_prices, read_rows, read_weights
from .generate import generate_scenarios, validate_scenarios
from .lookahead import CLEAN, lookahead_check
from .metrics import METRIC_NAMES, compute_metrics
from .refbt import backtest
from .run import run_team


def _generate(args, config) -> int:
    result = generate_scenarios(args.data, args.universe, args.seed_file, args.out, config)
    if result.seed_created:
        print(f"created seed file {args.seed_file}; keep it private and back it up")
    for i in result.issues:
        print(f"data issue: {i.ticker} {i.date} {i.kind} {i.detail}".rstrip())
    if result.missing_tickers:
        print(f"{len(result.missing_tickers)} universe tickers have no price data: {' '.join(result.missing_tickers)}")
    print(f"wrote {len(result.scenario_ids)} scenarios to {args.out}")
    return 0


def _validate(args, config) -> int:
    result = validate_scenarios(args.scenarios)
    for problem in result.problems:
        print(problem)
    print(f"checked {result.checked} scenarios, {len(result.problems)} problems")
    return 2 if result.problems else 0


def _lookahead(args, config) -> int:
    if args.cuts is not None:
        config = dataclasses.replace(config, lookahead_cuts=args.cuts)
    result = lookahead_check(args.repo, args.scenario, config, local=args.local)
    print("CLEAN: no look-ahead found by the truncation check" if result.status == CLEAN else result.status)
    for f in result.findings:
        print(f"cut {f.cut}: {f.date} {f.ticker} full={f.weight_full!r} cut={f.weight_cut!r}")
    if result.reason:
        print(result.reason)
    return 0 if result.status == CLEAN else 1


def _run(args, config) -> int:
    only = args.only.split(",") if args.only else None
    result = run_team(args.repo, args.team, args.scenarios, args.out, config, only=only, local=args.local,
                      skip_lookahead=args.skip_lookahead, resume=args.resume)
    for r in result.results:
        print(r.id, *sorted(r.flags))
    print(f"look-ahead check: {result.lookahead.status}")
    print(f"results in {args.out}")
    return 1 if result.has_flags else 0


def _backtest(args, config) -> int:
    result = backtest(read_prices(args.prices), read_weights(args.weights), config.cash, config.cost)
    result.equity.to_csv(args.out, index=False, lineterminator="\n")
    print(f"{len(result.trades)} trades, final equity {result.equity['equity'].iloc[-1]:.2f}, wrote {args.out}")
    return 0


def _metrics(args, config) -> int:
    try:
        rows = [(date, float(value)) for _, (date, value) in read_rows(args.equity, ["date", "equity"])]
    except Contract1Error:
        raise
    except ValueError as e:
        raise InputError(f"{args.equity}: {e}") from None
    metrics = compute_metrics(pd.DataFrame(rows, columns=["date", "equity"]), args.eval_start, config)
    for name in METRIC_NAMES[:-1]:  # an equity curve alone has no trades, so no turnover
        value = getattr(metrics, name)
        print(f"{name}: {'' if value is None else value}")
    if metrics.zero_vol:
        print("ZERO_VOL")
    return 0


def _handler(command):
    """Load the config, run the command, and turn input errors into one line and exit code 2."""
    def run(args) -> int:
        try:
            return command(args, Config.from_yaml(args.config) if args.config else Config())
        except (InputError, Contract1Error, OSError) as e:
            print(f"error: {e}", file=sys.stderr)
            return 2
    return run


def register(subparsers) -> None:
    """Add the `scenarios` command to any argparse subparsers object. Dispatch with args.func(args) -> exit code."""
    scenarios = subparsers.add_parser("scenarios", help="hidden scenarios: generate, run a team, report")
    commands = scenarios.add_subparsers(dest="scenarios_command", required=True, metavar="COMMAND")

    def add(name: str, command, help_text: str, *required: str):
        p = commands.add_parser(name, help=help_text, description=help_text)
        for option in required:
            p.add_argument(option, required=True)
        p.add_argument("--config", help="YAML file that overrides Config defaults")
        p.set_defaults(func=_handler(command))
        return p

    add("generate", _generate, "build the scenarios", "--data", "--universe", "--seed-file", "--out")
    add("validate", _validate, "re-check scenario files against the manifest", "--scenarios")
    p = add("lookahead", _lookahead, "truncation check on one scenario", "--repo", "--scenario")
    p.add_argument("--cuts", type=int, help="number of cut dates")
    p.add_argument("--local", action="store_true", help="run without Docker; network is not blocked")
    p = add("run", _run, "run one team on all scenarios", "--repo", "--team", "--scenarios", "--out")
    p.add_argument("--only", help="comma-separated scenario IDs, e.g. S01,S05")
    p.add_argument("--local", action="store_true", help="run without Docker; network is not blocked")
    p.add_argument("--skip-lookahead", action="store_true")
    p.add_argument("--resume", action="store_true", help="keep finished scenarios in --out and run the rest")
    add("backtest", _backtest, "reference backtester on its own", "--prices", "--weights", "--out")
    add("metrics", _metrics, "metrics of an equity curve", "--equity", "--eval-start")


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    parser = argparse.ArgumentParser(prog="hscen")
    subparsers = parser.add_subparsers(required=True, metavar="COMMAND")
    register(subparsers)
    version = subparsers.add_parser("version", help="print the package version")
    version.set_defaults(func=lambda args: print(__version__) or 0)
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
