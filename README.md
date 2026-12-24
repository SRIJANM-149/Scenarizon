<div align="center">

```
███████╗ ██████╗███████╗███╗   ██╗ █████╗ ██████╗ ██╗███████╗ ██████╗ ███╗   ██╗
██╔════╝██╔════╝██╔════╝████╗  ██║██╔══██╗██╔══██╗██║╚══███╔╝██╔═══██╗████╗  ██║
███████╗██║     █████╗  ██╔██╗ ██║███████║██████╔╝██║  ███╔╝ ██║   ██║██╔██╗ ██║
╚════██║██║     ██╔══╝  ██║╚██╗██║██╔══██║██╔══██╗██║ ███╔╝  ██║   ██║██║╚██╗██║
███████║╚██████╗███████╗██║ ╚████║██║  ██║██║  ██║██║███████╗╚██████╔╝██║ ╚████║
╚══════╝ ╚═════╝╚══════╝╚═╝  ╚═══╝╚═╝  ╚═╝╚═╝  ╚═╝╚═╝╚══════╝ ╚═════╝ ╚═╝  ╚═══╝
```

### Your backtest looks amazing. Let's see it survive 30 markets it has never met.

[![tests](https://github.com/SRIJANM-149/Scenarizon/actions/workflows/tests.yml/badge.svg)](https://github.com/SRIJANM-149/Scenarizon/actions/workflows/tests.yml)
![Python](https://img.shields.io/badge/python-3.11+-3776AB?style=flat-square&logo=python&logoColor=white)
![Docker](https://img.shields.io/badge/sandbox-Docker-2496ED?style=flat-square&logo=docker&logoColor=white)
![Languages](https://img.shields.io/badge/strategies_in-any_language-111111?style=flat-square)

</div>

---

Scenarizon takes a trading strategy, **in any language**, and drops it into 30 historical markets. It isn't told which
stocks. It isn't told which years. The network is cut. Then it answers three questions:

1. **Did it play by the rules?** Long-only, no leverage, at most 20% in one stock.
2. **Did it peek at the future?** We delete the future and see if the past changes.
3. **What did it make, after costs?** Sharpe, CAGR, max drawdown and turnover, 30 times over.

It was built for *Singularity*, the quant track of **Genesis 2.0** (CEV × ACM SVNIT), where teams of students build
trading systems in Python, R, C++ and Rust.

## 🎬 The whole thing in one picture

```mermaid
flowchart LR
    A["Team repo<br/>any language"] -->|git clone| B["Docker build"]
    B --> C{"Look-ahead<br/>check"}
    C --> D["Sandbox<br/>no network, 2 CPUs, 4 GB"]
    S[("30 hidden<br/>scenarios")] -->|prices.csv only| D
    D -->|"runs twice"| E["weights.csv"]
    E --> F["Rule checks"]
    E --> G["Reference<br/>backtester"]
    G --> H["Metrics"]
    F --> I["team/<br/>safe to send"]
    H --> I
    F --> J["mentor/<br/>private"]
    H --> J
```

The contract is one command. If your program can read a CSV and write a CSV, it can play:

```
./strategy --data prices.csv --out weights.csv
```

| | Columns |
| --- | --- |
| in: `prices.csv` | `date,ticker,open,high,low,close,volume` |
| out: `weights.csv` | `date,ticker,weight` |

## 🕵️ How to catch a time traveller

A strategy that uses tomorrow's price looks like genius. So we take tomorrow away.

```mermaid
sequenceDiagram
    participant X as Scenarizon
    participant S as Strategy
    X->>S: the full price file
    S-->>X: weights A
    loop 5 cut dates
        X->>S: the same file, with everything after the cut deleted
        S-->>X: weights B
        X->>X: compare A and B up to the cut
    end
    Note over X: Past weights changed? LOOKAHEAD_SUSPECT
```

An honest strategy can't tell the difference. One that peeks changes its mind about the past. The check can't prove
innocence, so the report never claims it: it says "no look-ahead found by the truncation check".

## 🦹 The rogues' gallery

A checker nobody has tried to fool is just a hopeful script. These strategies live in the tests, and each must get
**exactly** the flags shown:

| Strategy | Its crime | Verdict |
| --- | --- | --- |
| `equal_weight` | None. Top 5 by momentum, monthly | `OK` |
| `cash_only` | Did nothing, legally | `OK` `ZERO_VOL` |
| `lookahead_shift` | Reads tomorrow's close | `LOOKAHEAD_SUSPECT` |
| `lookahead_center` | "It's just a centred moving average" | `LOOKAHEAD_SUSPECT` |
| `lookahead_zscore` | Normalises with the whole file | `LOOKAHEAD_SUSPECT` |
| `random_unseeded` | Different answer every run | `NONDETERMINISTIC` |
| `overweight` | Half the portfolio in one stock | `CONSTRAINT_BREACH` |
| `leverage` | Invests 140% of its money | `CONSTRAINT_BREACH` |
| `short` | Negative weights | `CONSTRAINT_BREACH` |
| `hardcoded` | Trades a stock that isn't there | `CONSTRAINT_BREACH` |
| `slow` | Takes a nap | `TIMEOUT` |
| `crash` | Falls over | `CRASH` |
| `bad_output` | Invents its own CSV header | `CRASH` |

## ⚙️ The backtester: 12 rules, no tricks

Plain loops, under 100 lines, every rule labelled in the code. The ones that hurt most:

- **R1.** Decide after today's close, trade at **tomorrow's open**. No buying at the price that gave you the idea.
- **R5.** 0.1% cost on every buy *and* every sell.
- **R7.** Stock halted? You're stuck with it.
- **R11.** Shuffle the input rows and the answer is the same.

$$\text{Sharpe} = \frac{\bar r}{s_r}\sqrt{252} \qquad \text{CAGR} = \left(\frac{E_{end}}{E_{start}}\right)^{252/N} - 1 \qquad \text{MaxDD} = \max_t\left(1 - \frac{E_t}{\max_{s \le t} E_s}\right)$$

Expected results in the tests were worked out by hand, not copied from the code. All 12 rules are in
[horizon-scenarios](horizon-scenarios/README.md#backtester-rules).

## 🌍 "Any language" was tested, not assumed

The same strategy, written in **C++, Rust and R**, was cloned, built and run in Docker on 30 synthetic scenarios.
The three result files came out **byte-for-byte identical**. The source is in
[tests/languages](horizon-scenarios/tests/languages).

## 📦 Three packages

| Folder | Who it's for | Command |
| --- | --- | --- |
| [`horizon-student/`](horizon-student/README.md) | Builders: find your bugs before a mentor does | `hscheck --prices prices.csv` |
| [`horizon-mentor/`](horizon-mentor/README.md) | Reviewers: clone a repo and run all 30 | `hsmentor team --git URL ...` |
| [`horizon-scenarios/`](horizon-scenarios/README.md) | The core, which plugs into a bigger CLI | `register(subparsers)` |

Each installs on its own. Shared code is edited in `horizon-scenarios/` and copied by `python sync.py`; CI fails if a
copy drifts.

## 🚀 Try it

Check your own strategy:

```
git clone https://github.com/SRIJANM-149/Scenarizon
pip install -e Scenarizon/horizon-student
cd your-strategy-repo
hscheck --prices prices.csv
```

Your repo needs a `horizon.yaml`:

```yaml
team: team-07
build: docker build -t {image} .
strategy: ./strategy --data {prices} --out {weights}
```

Run your own 30-scenario gauntlet, with your own price data:

```
pip install -e Scenarizon/horizon-mentor
hsmentor scenarios generate --data prices/ --universe nifty500.csv --seed-file seed.txt --out scenarios/
hsmentor team --git https://github.com/ORG/team-07 --team team-07 --scenarios scenarios/ --out results/team-07
```

## 🎲 Where the hidden scenarios come from

```mermaid
flowchart LR
    A["Daily prices<br/>NIFTY 500"] --> B["Flag bad data<br/>never fix it"]
    B --> C["Secret 64-bit seed"]
    C --> D["Random window<br/>1 year warm-up + 2 to 4 years"]
    D --> E["30 random stocks<br/>with complete data"]
    E --> F["S01 ... S30<br/>SHA-256 on each"]
```

Same seed and data, same bytes. **The real scenarios, their seed and the price data are not in this repo**, and never
will be. That's what makes them hidden.

## 🧊 Read this before you brag

- **Survivorship bias.** Stocks come from today's index, so companies that failed are missing and returns look better
  than they were.
- **No ranking.** Scenarizon never compares teams. Results are evidence, not a leaderboard.
- **`OK` is not a trophy.** It means no broken rule was found.
- **Not investment advice.** It's a test bench for students.

---

<div align="center">
<i>A backtest is guilty until proven innocent. This is the courtroom.</i>
</div>
