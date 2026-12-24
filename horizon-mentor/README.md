# horizon-mentor

Clones a team's repo and runs it on the hidden scenarios, on your own laptop. It needs nothing else from Event Horizon.

**Keep private:** the scenarios folder, the seed file, the price data and every `mentor/` results folder.

## Install

You need Python 3.11 or later, git, and Docker Desktop running.

```
pip install -e ".[dev]"
```

## Once: build the scenarios

```
hsmentor scenarios generate --data data/ --universe nifty500.csv --seed-file generator_seed.txt --out scenarios/
```

`--data` is a folder of `<TICKER>.csv` files with `date,open,high,low,close,volume`. `nifty500.csv` needs the columns
`ticker` and `download_date`.

## For each team

```
hsmentor team --git https://github.com/ORG/team-07 --team team-07 --scenarios scenarios/ --out results/team-07
```

This clones the default branch into `results/team-07/repo`, builds its Docker image, checks for look-ahead, and runs all
scenarios. Send the team only `results/team-07/team/`. Read `results/team-07/mentor/mentor_summary.md` yourself.

| Option | Use |
| --- | --- |
| `--ref NAME` | Run a branch, a tag or a full commit hash, e.g. the commit at the deadline |
| `--only S01,S05` | Run some scenarios |
| `--resume` | Finish an interrupted run, on the commit it started with |
| `--skip-lookahead` | Skip the look-ahead check |
| `--local` | Run without Docker. The team's code can then read your files, including the scenarios. Read it first |

Clone with `--git` rather than running a folder a team sent you: a copied folder can carry its own git settings.

Private repos use the git login already on this laptop. Submodules are not fetched. To test a newer commit, use a new
`--out`.

**C++ and Rust teams:** the repo is mounted over the container's working directory, so a binary built in the image must be
installed to an absolute path, and `horizon.yaml` must use it, e.g. `/usr/local/bin/strategy --data {prices} --out {weights}`.

`hsmentor scenarios ...` also has `run` (for a folder you already have), `validate`, `lookahead`, `backtest` and `metrics`.
Rules, flags, output files and assumptions are described in the horizon-scenarios README.

## Changing the code

Only `mentor.py` belongs to this package. The other modules are copies: change them in `horizon-scenarios`, then run
`python sync.py` in the parent folder.
