"""Docker mode. The team image is python:3.12-slim with nothing added; the scripts use the standard library."""
import dataclasses
import shutil
import subprocess
import time

import pandas as pd
import pytest

from conftest import SMALL, STRATEGIES
from horizon_scenarios.execute import execute, prepare_strategy
from horizon_scenarios.run import run_team


def docker_works() -> bool:
    try:
        return subprocess.run(["docker", "info", "--format", "{{.OSType}}"], capture_output=True, text=True,
                              timeout=30).stdout.strip() == "linux"
    except (OSError, subprocess.TimeoutExpired):
        return False


pytestmark = [pytest.mark.docker, pytest.mark.skipif(not docker_works(), reason="Docker is not available")]
LANGUAGES = STRATEGIES.parent / "languages"
COMMAND = "python strategy.py --data {prices} --out {weights}"


def docker_repo(make_repo, source, dockerfile="FROM python:3.12-slim\n", team="team-07"):
    repo = make_repo(source, team=team, command=COMMAND)
    (repo / "Dockerfile").write_text(dockerfile)
    return repo


def run(repo, prices_csv, config=SMALL):
    return execute(prepare_strategy(repo, config, local=False), prices_csv, config)


def containers(image):
    return subprocess.run(["docker", "ps", "-aq", "--filter", f"ancestor={image}"], capture_output=True, text=True).stdout.split()


def test_end_to_end_matches_local_mode(make_repo, scenarios, tmp_path):
    repo = docker_repo(make_repo, "equal_weight.py")
    docker = run_team(repo, "team-07", scenarios, tmp_path / "docker", SMALL, only=["S01"], skip_lookahead=True)
    assert docker.results[0].flags == {"OK"}, docker.results[0].execution
    (repo / "horizon.yaml").unlink()
    local = run_team(make_repo("equal_weight.py"), "team-07", scenarios, tmp_path / "local", SMALL, only=["S01"],
                     skip_lookahead=True, local=True)
    assert docker.results[0].metrics == local.results[0].metrics


def test_no_network_read_only_repo_and_only_prices_visible(make_repo, prices_csv):
    code = ("import os, socket, sys\n"
            "assert os.listdir('/data') == ['prices.csv'], os.listdir('/data')\n"
            "assert os.getcwd() == '/repo'\n"
            "try:\n    open('/repo/x', 'w')\n    sys.exit('the repo is writable')\nexcept OSError:\n    pass\n"
            "try:\n    socket.create_connection(('1.1.1.1', 53), timeout=3)\n    sys.exit('the network is reachable')\n"
            "except OSError:\n    pass\n"
            "open(sys.argv[4], 'w').write('date,ticker,weight\\n')\n")
    ex = run(docker_repo(make_repo, code), prices_csv)
    assert ex.flags == set(), ex.stderr_tail


def test_image_with_another_user_and_an_entrypoint(make_repo, prices_csv):
    dockerfile = 'FROM python:3.12-slim\nUSER nobody\nENTRYPOINT ["false"]\n'
    ex = run(docker_repo(make_repo, "equal_weight.py", dockerfile), prices_csv)
    assert ex.flags == set(), ex.stderr_tail


def test_timeout_removes_the_container(make_repo, prices_csv):
    strategy = prepare_strategy(docker_repo(make_repo, "slow.py", "FROM python:3.12-slim\nLABEL test=timeout\n", team="team-slow"), SMALL, local=False)
    start = time.perf_counter()
    ex = execute(strategy, prices_csv, dataclasses.replace(SMALL, timeout_s=3))
    assert ex.flags == {"TIMEOUT"} and time.perf_counter() - start < 20
    assert containers(strategy.image) == []


def test_crash_keeps_stderr(make_repo, prices_csv):
    ex = run(docker_repo(make_repo, "crash.py"), prices_csv)
    assert ex.flags == {"CRASH"} and ex.stderr_tail.endswith("line 79")


@pytest.mark.parametrize("language", ["cpp", "rust", "r"])
def test_other_languages_give_the_same_weights_as_python(make_repo, prices_csv, tmp_path, language):
    repo = tmp_path / language
    shutil.copytree(LANGUAGES / language, repo)
    ex = run(repo, prices_csv)
    assert ex.flags == set(), ex.error + ex.stderr_tail
    python = execute(prepare_strategy(make_repo("equal_weight.py"), SMALL, local=True), prices_csv, SMALL)
    pd.testing.assert_frame_equal(ex.weights.sort_values(["date", "ticker"], ignore_index=True),
                                  python.weights.sort_values(["date", "ticker"], ignore_index=True))
