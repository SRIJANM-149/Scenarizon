# horizon-student

Checks your strategy program on your own machine before you submit it. It runs your program the way the mentors do and
names every rule it breaks.

## Install

You need Python 3.11 or later. Your strategy can be in any language.

```
pip install -e .
```

## Use

Put `horizon.yaml` in your repo:

```yaml
team: team-07
build: docker build -t {image} .
strategy: ./strategy --data {prices} --out {weights}
```

Then run this in your repo, with any `prices.csv` that has the columns `date,ticker,open,high,low,close,volume`:

```
hscheck --prices prices.csv
```

Before you submit, run it once more with Docker, because that is how the mentors run it:

```
hscheck --prices prices.csv --docker
```

The exit code is 0 for OK, 1 for a problem in your strategy, 2 for a wrong path or file.

## What the results mean

| Result | Meaning | What to do |
| --- | --- | --- |
| `OK` | No problem found | |
| `TIMEOUT` | A run took longer than 300 seconds | Make it faster |
| `CRASH` | It exited with an error, or `weights.csv` is missing or malformed | Read the error printed above the result |
| `NONDETERMINISTIC` | Two runs gave different weights | Fix the random seed; do not depend on the clock |
| `CONSTRAINT_BREACH` | A negative weight, more than 0.20 in one stock, a sum above 1, or a ticker or date that is not in the file | Fix the lines listed |
| `LOOKAHEAD_SUSPECT` | A past weight changed when later prices were removed | Use only prices up to the date of each weight |

`weights.csv` has the columns `date,ticker,weight`. A weight dated d may use prices up to the close of d.

`OK` does not prove that there is no look-ahead. Mentors also read the code.

If you rebalance on the last trading day of the month and find that day by looking at the file, the check can report
look-ahead. Rebalance on the first trading day of the month instead.

## C++ and Rust with Docker

Your repo is mounted read-only over the container's working directory, so a program compiled in the image is hidden.
Install it outside the repo:

```dockerfile
COPY . /build
RUN cd /build && make && cp strategy /usr/local/bin/strategy
```

```yaml
strategy: /usr/local/bin/strategy --data {prices} --out {weights}
```
