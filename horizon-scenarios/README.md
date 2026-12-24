# horizon-scenarios

This package takes one team's strategy program and runs it on 30 hidden historical scenarios. It backtests the weights
the program writes and reports Sharpe ratio, CAGR, maximum drawdown and turnover. It never compares teams.

For each scenario it:

1. copies `prices.csv` into an empty folder and runs the strategy twice;
2. checks the weights against the rules;
3. backtests the weights with the reference backtester;
4. computes metrics on the evaluation window.

Before the scenarios, it runs a look-ahead check on S01.

Private: the scenarios folder, the seed file and every `mentor/` folder. Only `team/` may be sent to a team.

## Install

Python 3.11 or later. Docker is needed for mentor runs, and not for `--local`.

```
pip install -e ".[dev]"
pytest
```

Docker tests skip themselves when Docker is not running. The first Docker test run downloads `python:3.12-slim`.

## Commands

Every command accepts `--config FILE`, a YAML file that overrides any value in `config.py`.

Build the scenarios. The seed file is created if it does not exist. `--out` must be empty or absent.

```
hscen scenarios generate --data data/ --universe nifty500.csv --seed-file generator_seed.txt --out scenarios/
```

Re-check the files and hashes against `manifest.json`.

```
hscen scenarios validate --scenarios scenarios/
```

Run one team. Add `--only S01,S05` for some scenarios, `--skip-lookahead` to skip that check, `--local` to run without
Docker, or `--resume` to keep the finished scenarios of an interrupted run.

```
hscen scenarios run --repo teams/team-07 --team team-07 --scenarios scenarios/ --out results/team-07
```

Run the look-ahead check on its own.

```
hscen scenarios lookahead --repo teams/team-07 --scenario scenarios/S01 --cuts 5
```

Run the reference backtester on its own, then compute metrics from the equity curve.

```
hscen scenarios backtest --prices prices.csv --weights weights.csv --out equity.csv
hscen scenarios metrics --equity equity.csv --eval-start 2019-01-01
```

Print the version.

```
hscen version
```

Exit codes: 0 success, 1 the run finished with flags, 2 usage or input error. Failed validation is 2.

## Input files

- **Source prices** (`--data`): a folder of `<TICKER>.csv` files with `date,open,high,low,close,volume`, or one CSV with
  `date,ticker,open,high,low,close,volume`. Volumes must be whole numbers.
- **Universe** (`--universe`): a CSV with a `ticker` column and a `download_date` column (YYYY-MM-DD, the same on every
  row). Other columns are ignored.
- **horizon.yaml** in the team repo. Only these three keys are read:

```yaml
team: team-07
build: docker build -t {image} .
strategy: ./strategy --data {prices} --out {weights}
```

Error messages count the header as row 1, as a spreadsheet does.

`generate` reports bad prices, one-day moves above 40%, and gaps of more than 5 trading days. It fixes nothing. A stock
is not used in any window that contains one of its reported dates.

## Backtester rules

| Rule | Behaviour |
| --- | --- |
| R1 | A weights row dated d is a target decided after the close of d. It executes at the open of the next trading date in prices.csv after d. |
| R2 | A date present in weights.csv is a rebalance date and its rows are the full target. A held ticker absent from that date's rows has target 0. |
| R3 | No rebalance on dates absent from weights.csv; holdings drift. |
| R4 | At the execution open, V = cash + Σ shares × open. Target shares = w × V / open. Fractional shares allowed. |
| R5 | Cost = cost × \|shares traded × open\|, buys and sells, from cash. |
| R6 | No trade, no cost (\|Δshares\| < 1e-12 is no trade). |
| R7 | A ticker with no row on the execution date is not traded; it keeps its shares; its target lapses. |
| R8 | Weights dated on or after the last price date never execute. |
| R9 | A weights date that isn't a trading date executes at the next trading open after it. |
| R10 | Equity each trading date = cash + Σ shares × close, last known close for a ticker without a row. |
| R11 | Sort inputs by date then ticker; row order doesn't matter. |
| R12 | Cash may dip below 0 by at most that rebalance's costs; no rescaling. |

## Flags

| Flag | Meaning |
| --- | --- |
| `OK` | The strategy ran and broke no rule. |
| `TIMEOUT` | A run took longer than `timeout_s` and was stopped. |
| `CRASH` | Non-zero exit, or weights.csv missing or not in Contract 1 format. |
| `NONDETERMINISTIC` | Repeat runs gave different weights. The first run is used. |
| `CONSTRAINT_BREACH` | At least one weight rule was broken. The backtest used the weights as given. |
| `ZERO_VOL` | Equity never moved, so Sharpe is empty. Appears together with `OK`. |
| `LOOKAHEAD_SUSPECT` | Past weights changed when later prices were hidden. Set on every scenario of the run. |

Aggregates cover only scenarios whose flags are exactly `OK`. The aggregate rows say how many were excluded.

## Look-ahead check

The strategy runs on the full file and on copies that end at each of 5 cut dates. Weights up to the cut must be equal.
The result is `CLEAN`, `LOOKAHEAD_SUSPECT` or `INCONCLUSIVE` (the strategy failed, or differs between identical runs).

Read the findings before acting on them:

- It cannot prove a strategy is clean. It sees only look-ahead that changes a weight dated on or before one of the cuts.
  A monthly strategy that reads one day ahead can pass. More `--cuts` makes this less likely.
- It can flag an honest strategy that rebalances on the last trading day of the month and finds that day by looking at
  the file. In a cut file, the cut date looks like the last day of its month.
- A missing row counts as weight 0. So "sell everything" and "no rebalance" look the same to the check.

## Output

```
results/team-07/
├── team/                        safe to send
│   ├── scenario_results.csv     cagr is a fraction, max_dd is a percentage
│   └── summary.md
└── mentor/                      private
    ├── run_manifest.json        versions, config, hashes, commit, image, times
    ├── per_scenario/S01/        weights.csv, equity.csv, trades.csv, stderr_tail.txt
    ├── constraints.csv          every violation
    ├── lookahead.json
    └── mentor_summary.md
```

Files are rewritten after every scenario. After an interruption, `--resume` runs the missing scenarios. It refuses if the
team commit, config, package version or mode has changed.

## Docker mode

- The image is built with the `build` line. It runs on the mentor's machine with network access, so only
  `docker build -t {image} [-f FILE] [--build-arg NAME=VALUE] .` is accepted, with the Dockerfile inside the repo. An image built from a clean git commit is reused; otherwise it is rebuilt.
- The strategy runs with no network, 2 CPUs and 4 GB. The repo is mounted read-only at `/repo` and is the working
  directory. `/data` holds only `prices.csv`.
- **Compiled languages:** a binary built inside the image is not in the mounted repo, so `./strategy` will not find it.
  Install it to an absolute path in the Dockerfile and use that path, e.g.
  `strategy: /usr/local/bin/strategy --data {prices} --out {weights}`.

`--local` runs the program directly on this machine. It blocks neither the network nor access to other files, including
the scenarios folder. Use it only with code you have read.

## Adding it to horizon-private

```python
from horizon_scenarios.cli import register

register(subparsers)          # the object returned by parser.add_subparsers()
args = parser.parse_args()
sys.exit(args.func(args))     # each command sets func and returns its exit code
```

The functions behind the commands are in `horizon_scenarios`: `generate_scenarios`, `validate_scenarios`, `run_team`,
`lookahead_check`, `backtest`, `compute_metrics`. They print nothing and never exit. `backtest` and `compute_metrics` take
data frames; the others take paths and a `Config`. Logs go to the logger `horizon_scenarios`.

If the scenarios folder is stored in git, add `scenarios/** -text` to `.gitattributes`. Otherwise Windows checkouts change
the line endings and the hashes stop matching.

## Assumptions to confirm

Marked PROPOSED in the brief:

1. Evaluation windows of 2 to 4 years, with a 252-day warm-up, between 2012-01-01 and 2025-12-31.
2. Sharpe uses √252 and a risk-free rate of 0.

Chosen here because the brief was silent:

3. Two weights dates that reach the same open (Friday and Saturday): the later one is used.
4. A held stock with no row on the execution date counts at its last close in V (R4).
5. R7 can break R12. If a halted stock cannot be sold while others are bought, cash can go further below 0 than the costs.
   This cannot happen in generated scenarios, where every stock has a row on every date.
6. `ZERO_VOL` is shown only when there is no other flag. The brief's test table expects `hardcoded.py` to get
   `CONSTRAINT_BREACH` alone, although its equity never moves.
7. Volatility below 1e-12 (`zero_vol_tol`) counts as 0, because rounding makes an exact 0 rare.
8. Sharpe and CAGR are empty if equity reaches 0 or less.
9. Turnover averages over every date in the evaluation window, including the first.
10. The per-stock limit uses the same tolerance as the sum limit, 1e-9.
11. The trading calendar is every date on which any stock has a row. One stray date in one file makes every other stock
    incomplete in windows that contain it.
12. A run that fails after an earlier run of the same scenario succeeded gets its own flag and `NONDETERMINISTIC`.
13. The smoke strategies run on new scenarios are built in: hold cash, and hold all 30 stocks equally, monthly.
14. Team files show 4 decimals (`report_decimals`). Docker builds stop after 1800 s (`build_timeout_s`).
15. A weights.csv above 50 MB (`max_weights_mb`) is a `CRASH`.
16. Tickers may hold only letters, digits, `&`, `.`, `_` and `-`, and start with a letter or digit. Anything else could
    become a formula or a link in the reports.
