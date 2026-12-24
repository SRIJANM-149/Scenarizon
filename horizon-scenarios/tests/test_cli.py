import argparse
import time

import pytest

from conftest import SMALL
from fixtures.make_fixtures import CASES_DIR
from horizon_scenarios import __version__
from horizon_scenarios.cli import main, register


@pytest.fixture
def small_yaml(tmp_path):
    import dataclasses
    import yaml
    path = tmp_path / "small.yaml"
    path.write_text(yaml.safe_dump(dataclasses.asdict(SMALL)))
    return str(path)


def test_register_on_a_parser_this_package_did_not_create(make_repo, scenarios, tmp_path, small_yaml):
    parser = argparse.ArgumentParser(prog="horizon-private")
    sub = parser.add_subparsers(required=True)
    sub.add_parser("something-else")
    register(sub)
    args = parser.parse_args(["scenarios", "run", "--repo", str(make_repo("equal_weight.py")), "--team", "team-07",
                              "--scenarios", str(scenarios), "--out", str(tmp_path / "out"), "--local", "--config", small_yaml])
    start = time.perf_counter()
    assert args.func(args) == 0
    assert time.perf_counter() - start < 30
    assert (tmp_path / "out" / "team" / "summary.md").is_file()


def test_exit_code_1_with_flags(make_repo, scenarios, tmp_path, small_yaml):
    assert main(["scenarios", "run", "--repo", str(make_repo("crash.py")), "--team", "team-07", "--only", "S01",
                 "--scenarios", str(scenarios), "--out", str(tmp_path / "o"), "--local", "--skip-lookahead",
                 "--config", small_yaml]) == 1


def test_lookahead_exit_codes(make_repo, scenarios, small_yaml, capsys):
    args = ["scenarios", "lookahead", "--scenario", str(scenarios / "S01"), "--local", "--config", small_yaml, "--cuts", "2"]
    assert main(args + ["--repo", str(make_repo("cash_only.py"))]) == 0
    assert "no look-ahead found by the truncation check" in capsys.readouterr().out.lower()
    assert main(args + ["--repo", str(make_repo("lookahead_shift.py"))]) == 1
    assert "LOOKAHEAD_SUSPECT" in capsys.readouterr().out


def test_generate_then_validate(source_data, tmp_path, small_yaml, capsys):
    out = tmp_path / "s"
    assert main(["scenarios", "generate", "--data", str(source_data[0]), "--universe", str(source_data[1]),
                 "--seed-file", str(tmp_path / "seed.txt"), "--out", str(out), "--config", small_yaml]) == 0
    text = capsys.readouterr().out
    assert "created" in text and "FAULTGAP" in text
    assert main(["scenarios", "validate", "--scenarios", str(out)]) == 0
    (out / "S01" / "tickers.txt").write_text("X\n")
    assert main(["scenarios", "validate", "--scenarios", str(out)]) == 2


def test_backtest_then_metrics(tmp_path, capsys):
    case = CASES_DIR / "one_stock_no_cost"
    (tmp_path / "c.yaml").write_text("cash: 1000\ncost: 0\n")
    out = tmp_path / "equity.csv"
    assert main(["scenarios", "backtest", "--prices", str(case / "prices.csv"), "--weights", str(case / "weights.csv"),
                 "--out", str(out), "--config", str(tmp_path / "c.yaml")]) == 0
    assert out.read_bytes().splitlines()[-1] == b"2024-01-05,1300.0"
    capsys.readouterr()
    assert main(["scenarios", "metrics", "--equity", str(out), "--eval-start", "2024-01-01"]) == 0
    assert "max_dd" in capsys.readouterr().out


def test_input_errors_are_exit_code_2_and_one_line(tmp_path, capsys):
    assert main(["scenarios", "validate", "--scenarios", str(tmp_path)]) == 2
    assert main(["scenarios", "backtest", "--prices", "nope.csv", "--weights", "nope.csv", "--out", "x"]) == 2
    assert main(["scenarios", "metrics", "--equity", str(CASES_DIR / "one_stock_no_cost" / "prices.csv"),
                 "--eval-start", "2024-01-01"]) == 2
    assert all(line.startswith("error: ") for line in capsys.readouterr().err.splitlines())
    with pytest.raises(SystemExit) as e:
        main(["scenarios", "run"])
    assert e.value.code == 2


def test_version(capsys):
    assert main(["version"]) == 0
    assert capsys.readouterr().out.strip() == __version__
