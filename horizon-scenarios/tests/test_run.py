import csv
import dataclasses
import json
import shutil
import subprocess

import pytest

from conftest import SMALL
from horizon_scenarios.config import InputError
from horizon_scenarios.contract1 import read_prices, read_weights
from horizon_scenarios.run import run_team

EXPECTED_FLAGS = {
    "equal_weight.py": {"OK"},
    "cash_only.py": {"OK", "ZERO_VOL"},
    "lookahead_shift.py": {"LOOKAHEAD_SUSPECT"},
    "lookahead_center.py": {"LOOKAHEAD_SUSPECT"},
    "lookahead_zscore.py": {"LOOKAHEAD_SUSPECT"},
    "random_unseeded.py": {"NONDETERMINISTIC"},
    "overweight.py": {"CONSTRAINT_BREACH"},
    "leverage.py": {"CONSTRAINT_BREACH"},
    "short.py": {"CONSTRAINT_BREACH"},
    "slow.py": {"TIMEOUT"},
    "crash.py": {"CRASH"},
    "bad_output.py": {"CRASH"},
    "hardcoded.py": {"CONSTRAINT_BREACH"},
}


def go(repo, scenarios, out, config=SMALL, **kw):
    return run_team(repo, "team-07", scenarios, out, config, local=True, **kw)


def table(out):
    with open(out / "team" / "scenario_results.csv", newline="") as f:
        return {r["scenario"]: r for r in csv.DictReader(f)}


@pytest.mark.parametrize("script", EXPECTED_FLAGS)
def test_strategy_gets_exactly_its_flags_and_nothing_leaks(make_repo, scenarios, tmp_path, script):
    config = dataclasses.replace(SMALL, timeout_s=3) if script == "slow.py" else SMALL
    result = go(make_repo(script), scenarios, tmp_path / "out", config, only=["S01"])
    assert result.results[0].flags == EXPECTED_FLAGS[script], result.results[0].execution.error
    assert set(table(tmp_path / "out")["S01"]["flags"].split()) == EXPECTED_FLAGS[script]
    assert result.has_flags == (script != "equal_weight.py")
    assert_no_secrets(tmp_path / "out" / "team", scenarios)


def assert_no_secrets(team_folder, scenarios):
    files = [f for f in team_folder.rglob("*") if f.is_file()]
    assert {f.name for f in files} == {"scenario_results.csv", "summary.md"}
    for f in files:
        text = f.read_text(encoding="utf-8")
        for prices_csv in scenarios.glob("S*/prices.csv"):
            prices = read_prices(prices_csv)
            for secret in set(prices.ticker) | set(prices.date) | {"NOTINFILE"}:
                assert secret not in text, f"{secret} is in {f.name}"


def test_stderr_and_parse_errors_stay_out_of_the_team_files(make_repo, scenarios, tmp_path):
    code = ("import sys\nfrom _common import load, save\nout, dates, closes = load()\n"
            "print('LEAK', dates, list(closes), file=sys.stderr)\n"
            "save(out, [(dates[0], 'SYN001', 'x')])\n")
    go(make_repo(code), scenarios, tmp_path / "out", only=["S01"])
    assert_no_secrets(tmp_path / "out" / "team", scenarios)
    assert "LEAK" not in "".join(f.read_text() for f in (tmp_path / "out" / "team").iterdir())
    assert "LEAK" in (tmp_path / "out" / "mentor" / "mentor_summary.md").read_text(encoding="utf-8")


def test_full_run_layout_and_numbers(make_repo, scenarios, tmp_path):
    out = tmp_path / "out"
    result = go(make_repo("equal_weight.py"), scenarios, out)
    assert [r.id for r in result.results] == ["S01", "S02"] and not result.has_flags
    rows = table(out)
    assert list(rows) == ["S01", "S02", "mean", "sd", "min", "median", "max", "sharpe_gt_0"]
    m = result.results[0].metrics
    assert float(rows["S01"]["sharpe"]) == pytest.approx(m.sharpe, abs=1e-4)
    assert float(rows["mean"]["cagr"]) == pytest.approx((m.cagr + result.results[1].metrics.cagr) / 2, abs=1e-4)
    assert rows["mean"]["flags"] == "excluded=0"

    mentor = out / "mentor"
    for name in ("weights.csv", "equity.csv", "trades.csv", "stderr_tail.txt"):
        assert (mentor / "per_scenario" / "S02" / name).is_file()
    assert (mentor / "constraints.csv").read_text().strip() == "scenario,date,ticker,rule,value"
    assert json.loads((mentor / "lookahead.json").read_text())["status"] == "CLEAN"
    manifest = json.loads((mentor / "run_manifest.json").read_text())
    assert manifest["end_time"] and manifest["scenarios"]["S01"]["wall_times"]

    summary = (out / "team" / "summary.md").read_text(encoding="utf-8")
    assert "Evidence for your presentation, not a ranking." in summary
    assert "No look-ahead found by the truncation check." in summary
    assert "Survivorship bias" in (mentor / "mentor_summary.md").read_text(encoding="utf-8")


def test_flagged_scenarios_are_shown_but_not_aggregated(make_repo, scenarios, tmp_path):
    result = go(make_repo("overweight.py"), scenarios, tmp_path / "out", skip_lookahead=True)
    rows = table(tmp_path / "out")
    assert rows["S01"]["sharpe"] and rows["mean"]["sharpe"] == ""
    assert rows["mean"]["flags"] == "excluded=2"
    assert result.lookahead.status == "NOT_RUN"
    assert "not run" in (tmp_path / "out" / "team" / "summary.md").read_text(encoding="utf-8")
    assert "weight above maximum" in (tmp_path / "out" / "mentor" / "constraints.csv").read_text()
    # The mentor decides whether these count, so the mentor file also has the aggregate that includes them.
    assert "including CONSTRAINT_BREACH" in (tmp_path / "out" / "mentor" / "mentor_summary.md").read_text(encoding="utf-8")


def test_one_failing_scenario_does_not_stop_the_run(make_repo, scenarios, tmp_path):
    first = read_prices(scenarios / "S01" / "prices.csv").date.min()
    code = ("from _common import load, save\nout, dates, closes = load()\n"
            f"assert dates[0] != {first!r}\nsave(out, [(dates[0], min(closes), 0.2)])\n")
    result = go(make_repo(code), scenarios, tmp_path / "out", skip_lookahead=True)
    assert [r.flags for r in result.results] == [{"CRASH"}, {"OK"}]


def test_resume_runs_only_what_is_missing(make_repo, scenarios, tmp_path):
    repo, out = make_repo("equal_weight.py"), tmp_path / "out"
    whole = go(repo, scenarios, tmp_path / "whole")
    go(repo, scenarios, out, only=["S01"])
    with pytest.raises(InputError, match="--resume"):
        go(repo, scenarios, out)
    before = json.loads((out / "mentor" / "run_manifest.json").read_text())["scenarios"]["S01"]
    # S01 must come from disk: put a recognisable weight there.
    path = out / "mentor" / "per_scenario" / "S01" / "weights.csv"
    path.write_text(path.read_text().replace("0.2", "0.1"), newline="\n")
    again = go(repo, scenarios, out, only=["S02"], resume=True)
    assert set(again.results[0].execution.weights.weight) == {0.1}
    assert again.results[1].metrics == whole.results[1].metrics
    after = json.loads((out / "mentor" / "run_manifest.json").read_text())["scenarios"]
    assert after["S01"] == before and list(after) == ["S01", "S02"]
    with pytest.raises(InputError, match="config"):
        go(repo, scenarios, out, dataclasses.replace(SMALL, cost=0.002), resume=True)


def test_finished_scenarios_survive_an_interrupted_run(make_repo, scenarios, tmp_path, monkeypatch):
    import horizon_scenarios.run as run
    real, calls = run.execute, []

    def second_call_dies(*args):
        calls.append(1)
        if len(calls) == 2:
            raise KeyboardInterrupt
        return real(*args)
    monkeypatch.setattr(run, "execute", second_call_dies)
    with pytest.raises(KeyboardInterrupt):
        go(make_repo("equal_weight.py"), scenarios, tmp_path / "out", skip_lookahead=True)
    assert table(tmp_path / "out")["S01"]["flags"] == "OK"
    assert len(read_weights(tmp_path / "out" / "mentor" / "per_scenario" / "S01" / "weights.csv"))
    monkeypatch.undo()
    result = go(make_repo("equal_weight.py"), scenarios, tmp_path / "out", skip_lookahead=True, resume=True)
    assert [r.flags for r in result.results] == [{"OK"}, {"OK"}]


def test_input_errors(make_repo, scenarios, tmp_path):
    repo = make_repo("cash_only.py")
    with pytest.raises(InputError, match="team"):
        run_team(repo, "team-08", scenarios, tmp_path / "out", SMALL, local=True)
    with pytest.raises(InputError, match="S99"):
        go(repo, scenarios, tmp_path / "out", only=["S99"])
    changed = tmp_path / "changed"
    shutil.copytree(scenarios, changed)
    with open(changed / "S01" / "prices.csv", "ab") as f:
        f.write(b"\n")
    with pytest.raises(InputError, match="S01.*manifest"):
        go(repo, changed, tmp_path / "out")
    assert not (tmp_path / "out").exists()


def test_local_run_leaves_a_git_repo_clean_so_resume_works(make_repo, scenarios, tmp_path, monkeypatch):
    monkeypatch.delenv("PYTHONDONTWRITEBYTECODE", raising=False)
    repo = make_repo("equal_weight.py")
    git = ["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "core.autocrlf=false"]
    for args in (["init", "-q"], ["add", "."], ["commit", "-qm", "x"]):
        subprocess.run(git + args, check=True, capture_output=True)
    go(repo, scenarios, tmp_path / "out", only=["S01"], skip_lookahead=True)
    assert len(go(repo, scenarios, tmp_path / "out", skip_lookahead=True, resume=True).results) == 2


@pytest.mark.parametrize("row", ["(dates[0], '![x](https://example.com/' + min(closes) + ')', 0.2)",
                                 "('![x](https://example.com/' + min(closes) + ')', 'SYN001', 0.2)"])
def test_strategy_text_cannot_become_a_link_in_the_mentor_summary(make_repo, scenarios, tmp_path, row):
    # An image link would send hidden data out as soon as a mentor opens the file.
    code = f"from _common import load, save\nout, dates, closes = load()\nsave(out, [{row}])\n"
    result = go(make_repo(code), scenarios, tmp_path / "out", only=["S01"])
    assert result.results[0].flags == {"CRASH"}
    text = (tmp_path / "out" / "mentor" / "mentor_summary.md").read_text(encoding="utf-8")
    linked = [line for line in text.splitlines() if "example.com" in line]
    assert linked and all(line.startswith("    ") for line in linked)  # indented: shown as plain code


def test_look_ahead_findings_are_one_code_block():
    # After a list item, an indented line is ordinary text again, so findings and failures must share one block.
    from horizon_scenarios.lookahead import SUSPECT, Finding, LookaheadResult
    from horizon_scenarios.report import _mentor_summary
    look = LookaheadResult(SUSPECT, "S01", ["2020-01-02"], [Finding("2020-01-02", "2020-01-01", "www.x.example.com", 0.2, 0.0)],
                           "CRASH bad date '![x](https://example.com/y)'")
    section = _mentor_summary("team-07", [], look, "2026-01-15", SMALL).split("## Look-ahead findings\n\n")[1].split("\n\n## ")[0]
    assert "www.x.example.com" in section and "![x]" in section
    assert all(line.startswith("    ") for line in section.splitlines())
