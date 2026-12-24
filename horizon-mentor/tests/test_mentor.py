"""Cloning and the one-command run. The shared modules are tested in horizon-scenarios."""
import json
import subprocess
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from horizon_mentor.config import Config, InputError
from horizon_mentor.generate import generate_scenarios
from horizon_mentor.mentor import fetch_repo, main

STRATEGY = """import csv, sys
date, ticker = min((r["date"], r["ticker"]) for r in csv.DictReader(open(sys.argv[2])))
with open(sys.argv[4], "w") as f:
    f.write("date,ticker,weight\\n%s,%s,0.2\\n" % (date, ticker))
"""
SETTINGS = dict(n_scenarios=2, stocks_per_scenario=3, warmup_trading_days=10, eval_years_min=0.2, eval_years_max=0.3,
                window_start="2020-01-01", window_end="2020-12-31", timeout_s=30)


def git(repo, *args):
    return subprocess.run(["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@example.com",
                           "-c", "core.autocrlf=false", *args], check=True, capture_output=True, text=True).stdout.strip()


def docker_works():
    try:
        return subprocess.run(["docker", "info", "--format", "{{.OSType}}"], capture_output=True, text=True,
                              timeout=30).stdout.strip() == "linux"
    except (OSError, subprocess.TimeoutExpired):
        return False


@pytest.fixture
def origin(tmp_path):
    """A student's repo, as it would be on GitHub."""
    repo = tmp_path / "origin"
    repo.mkdir()
    (repo / "strategy.py").write_text(STRATEGY, newline="\n")
    (repo / "Dockerfile").write_text("FROM python:3.12-slim\n", newline="\n")
    write_yaml(repo, f'"{Path(sys.executable).as_posix()}"')
    git(repo, "init", "-q", "-b", "main")
    git(repo, "add", ".")
    git(repo, "commit", "-qm", "one")
    return repo


def write_yaml(repo, python):
    (repo / "horizon.yaml").write_text(
        "team: team-07\nbuild: docker build -t {image} .\n"
        f"strategy: {json.dumps(python + ' strategy.py --data {prices} --out {weights}')}\n", newline="\n")


@pytest.fixture
def args(tmp_path, origin):
    dates = pd.bdate_range("2020-01-01", periods=120).strftime("%Y-%m-%d")
    rng = np.random.default_rng(1)
    rows = [(d, f"T{i:02d}", c, c, c, c, 1) for i in range(4)
            for d, c in zip(dates, 100 * np.exp(np.cumsum(rng.normal(0, 0.01, 120))))]
    pd.DataFrame(rows, columns=["date", "ticker", "open", "high", "low", "close", "volume"]).to_csv(tmp_path / "p.csv", index=False)
    pd.DataFrame({"ticker": [f"T{i:02d}" for i in range(4)], "download_date": "2026-01-01"}).to_csv(tmp_path / "u.csv", index=False)
    generate_scenarios(tmp_path / "p.csv", tmp_path / "u.csv", tmp_path / "seed", tmp_path / "scenarios", Config(**SETTINGS))
    (tmp_path / "c.yaml").write_text(json.dumps(SETTINGS))
    return ["team", "--git", str(origin), "--team", "team-07", "--scenarios", str(tmp_path / "scenarios"),
            "--out", str(tmp_path / "out"), "--config", str(tmp_path / "c.yaml")]


def test_clones_and_runs(args, origin, tmp_path):
    assert main(args + ["--local"]) == 0
    manifest = json.loads((tmp_path / "out" / "mentor" / "run_manifest.json").read_text())
    assert manifest["repo_commit"] == git(origin, "rev-parse", "HEAD")
    assert (tmp_path / "out" / "team" / "summary.md").is_file()


@pytest.mark.docker
@pytest.mark.skipif(not docker_works(), reason="Docker is not available")
def test_clones_and_runs_in_docker(args, origin, tmp_path):
    write_yaml(origin, "python")
    git(origin, "commit", "-qam", "docker")
    assert main(args) == 0
    assert json.loads((tmp_path / "out" / "mentor" / "run_manifest.json").read_text())["mode"] == "docker"


def test_resume_keeps_the_commit_that_was_tested(args, origin, tmp_path):
    assert main(args + ["--local", "--only", "S01"]) == 0
    tested = git(origin, "rev-parse", "HEAD")
    git(origin, "commit", "-q", "--allow-empty", "-m", "pushed later")
    assert main(args + ["--local"]) == 2  # results exist: refused, and the clone is left alone
    assert git(tmp_path / "out" / "repo", "rev-parse", "HEAD") == tested
    assert main(args + ["--local", "--resume"]) == 0


def test_fetch_takes_the_newest_commit_or_the_named_one(origin, tmp_path):
    first = git(origin, "rev-parse", "HEAD")
    git(origin, "tag", "submission")
    (origin / "strategy.py").write_text("new", newline="\n")
    git(origin, "commit", "-qam", "two")
    fetch_repo(str(origin), tmp_path / "clone")
    assert (tmp_path / "clone" / "strategy.py").read_bytes() == b"new"
    fetch_repo(str(origin), tmp_path / "clone", "submission")
    assert git(tmp_path / "clone", "rev-parse", "HEAD") == first


def test_line_endings_are_not_changed(origin, tmp_path, monkeypatch):
    # Git for Windows defaults to CRLF checkouts, which break shell scripts inside a Linux container.
    monkeypatch.setenv("GIT_CONFIG_COUNT", "0")
    (tmp_path / "gitconfig").write_text("[core]\nautocrlf = true\n")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(tmp_path / "gitconfig"))
    fetch_repo(str(origin), tmp_path / "clone")
    assert b"\r" not in (tmp_path / "clone" / "strategy.py").read_bytes()


def test_bad_sources_are_input_errors(origin, tmp_path):
    with pytest.raises(InputError, match="git"):
        fetch_repo(str(tmp_path / "nowhere"), tmp_path / "a")
    with pytest.raises(InputError, match="git"):
        fetch_repo(str(origin), tmp_path / "b", "no-such-branch")
    with pytest.raises(InputError, match="git"):
        fetch_repo(str(origin), tmp_path / "c", "--upload-pack=calc")
    fetch_repo(str(origin), tmp_path / "d")
    with pytest.raises(InputError, match="another repo"):
        fetch_repo("https://example.com/other.git", tmp_path / "d")
