"""hscheck: run your strategy on your own prices.csv and report every rule it breaks."""
import argparse
import logging
import sys
from pathlib import Path

from .config import Config, InputError
from .constraints import check_constraints
from .contract1 import Contract1Error, read_prices
from .execute import execute, prepare_strategy
from .lookahead import CLEAN, SUSPECT, check_strategy
from .scenario import Scenario, file_sha256


def check(repo, prices_path, config: Config, eval_start: str | None = None, docker: bool = False) -> list[str]:
    """Run every check, print what was found, and return the flags. No flags means OK."""
    prices = read_prices(prices_path)
    eval_start = eval_start or prices["date"].min()
    if eval_start not in set(prices["date"]):
        raise InputError(f"--eval-start {eval_start} is not a date in {Path(prices_path).name}")
    strategy = prepare_strategy(repo, config, local=not docker)

    run = execute(strategy, prices_path, config)
    flags = set(run.flags)
    print("seconds per run: " + ", ".join(f"{t:.1f}" for t in run.wall_times))
    if "NONDETERMINISTIC" in flags:
        print("two runs on the same file gave different weights; fix the random seed")
    if run.error:
        print(f"the strategy failed: {run.error}")
        print(run.stderr_tail)
    if run.weights is not None:
        print(f"weights.csv: {len(run.weights)} rows on {run.weights['date'].nunique()} dates")
        for v in check_constraints(run.weights, prices, config):
            flags.add("CONSTRAINT_BREACH")
            print(f"{v.date} {v.ticker}".strip() + f": {v.rule} ({v.value:g})")

    if run.flags:
        print("look-ahead check skipped until the problem above is fixed")
    else:
        look = check_strategy(strategy, Scenario("check", Path(prices_path), prices, eval_start, file_sha256(prices_path)), config)
        if look.status == CLEAN:
            print("No look-ahead found by the truncation check. This does not prove there is none.")
        elif look.status == SUSPECT:
            flags.add(SUSPECT)
        else:
            flags.add("CRASH")
            print(f"the strategy failed on a shorter file: {look.reason}")
        for f in look.findings:
            print(f"file cut at {f.cut}: on {f.date} the weight of {f.ticker} is {f.weight_cut:g}, "
                  f"but {f.weight_full:g} when later prices are in the file")
    return sorted(flags)


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    p = argparse.ArgumentParser(prog="hscheck", description="Check your strategy before you submit it.")
    p.add_argument("--repo", default=".", help="folder with horizon.yaml; default: this folder")
    p.add_argument("--prices", required=True, help="a prices.csv in Contract 1 format")
    p.add_argument("--eval-start", help="put the look-ahead cuts after this date; default: the first date")
    p.add_argument("--timeout", type=float, default=Config.timeout_s, help="seconds per run; default: %(default)s")
    p.add_argument("--docker", action="store_true", help="build and run your Docker image, as the mentors do")
    args = p.parse_args(argv)
    try:
        flags = check(args.repo, args.prices, Config(timeout_s=args.timeout), args.eval_start, args.docker)
    except (InputError, Contract1Error, OSError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    print("result: " + (" ".join(flags) or "OK"))
    return 1 if flags else 0


if __name__ == "__main__":
    sys.exit(main())
