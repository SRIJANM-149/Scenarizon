import json
import re
import sys
from pathlib import Path

import pytest

import horizon_student
from horizon_student.cli import main

LOAD = """import csv, os, random, sys, time
rows = list(csv.DictReader(open(sys.argv[2])))
dates = sorted({r["date"] for r in rows})
close = {(r["date"], r["ticker"]): float(r["close"]) for r in rows}
def save(rows, head="date,ticker,weight"):
    open(sys.argv[4], "w").write("\\n".join([head] + [",".join(map(str, r)) for r in rows]) + "\\n")
"""


@pytest.fixture
def check(tmp_path):
    prices = tmp_path / "prices.csv"
    lines = ["date,ticker,open,high,low,close,volume"]
    for d in range(1, 29):
        for t, p in (("AAA", 100 + d * 7 % 11), ("BBB", 50 + d * 5 % 13)):
            lines.append(f"2024-02-{d:02d},{t},{p},{p},{p},{p},10")
    prices.write_text("\n".join(lines) + "\n")

    def run(code, *extra):
        (tmp_path / "s.py").write_text(LOAD + code)
        (tmp_path / "horizon.yaml").write_text("team: team-07\nstrategy: " + json.dumps(
            f'"{Path(sys.executable).as_posix()}" s.py --data {{prices}} --out {{weights}}') + "\n")
        return main(["--repo", str(tmp_path), "--prices", str(prices), *extra])
    return run


def test_good_strategy(check, capsys):
    assert check("save([(d, 'AAA', 0.2) for d in dates if close[d, 'AAA'] > 105])") == 0
    out = capsys.readouterr().out
    assert "result: OK" in out and "No look-ahead found by the truncation check" in out


@pytest.mark.parametrize("code,flag,detail", [
    ("save([(dates[0], 'AAA', 0.5)])", "CONSTRAINT_BREACH", "2024-02-01 AAA: weight above maximum (0.5)"),
    ("save([(d, 'AAA', 0.2) for d, n in zip(dates, dates[1:]) if close[n, 'AAA'] > close[d, 'AAA']])",
     "LOOKAHEAD_SUSPECT", "file cut at"),
    ("save([(dates[0], 'AAA', random.random() / 5)])", "NONDETERMINISTIC", "different weights"),
    ("print('my error', file=sys.stderr); sys.exit(3)", "CRASH", "my error"),
    ("save([], 'Date,Ticker,Weight')", "CRASH", "header must be date,ticker,weight"),
    ("time.sleep(60)", "TIMEOUT", "stopped after 2"),
])
def test_problems_are_named_and_explained(check, capsys, code, flag, detail):
    extra = ["--timeout", "2"] if flag == "TIMEOUT" else []
    assert check(code, *extra) == 1
    out = capsys.readouterr().out
    assert f"result: {flag}\n" in out and detail in out


def test_input_errors(check, capsys, tmp_path):
    assert check("save([])", "--eval-start", "1999-01-01") == 2
    assert main(["--repo", str(tmp_path / "none"), "--prices", str(tmp_path / "prices.csv")]) == 2
    assert main(["--repo", str(tmp_path), "--prices", "none.csv"]) == 2
    assert all(line.startswith("error: ") for line in capsys.readouterr().err.splitlines() if "WARNING" not in line)


def test_package_says_nothing_about_how_hidden_scenarios_are_made():
    package = Path(horizon_student.__file__).parent
    assert {f.stem for f in package.glob("*.py")} == {
        "__init__", "cli", "config", "contract1", "constraints", "execute", "lookahead", "manifest", "scenario"}
    text = "\n".join(f.read_text(encoding="utf-8") for f in package.glob("*.py"))
    text += (package.parent.parent / "README.md").read_text(encoding="utf-8")
    assert not re.search(r"nifty|universe|warm.?up|seed.file|generat|survivor|eval_years|window_(start|end)|2012|2025|backtest", text, re.I)
