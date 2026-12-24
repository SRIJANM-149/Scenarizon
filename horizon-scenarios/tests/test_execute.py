import dataclasses
import os
import time

import pytest

from conftest import SMALL
from horizon_scenarios.config import InputError
from horizon_scenarios.execute import build_command, execute, prepare_strategy
from horizon_scenarios.manifest import read_manifest


def run(repo, prices_csv, config=SMALL):
    return execute(prepare_strategy(repo, config, local=True), prices_csv, config)


def test_good_strategy(make_repo, prices_csv):
    ex = run(make_repo("equal_weight.py"), prices_csv)
    assert ex.flags == set()
    assert len(ex.weights) and len(ex.wall_times) == 2 and len(set(ex.hashes)) == 1


def test_folder_holds_only_a_copy_of_prices(make_repo, prices_csv):
    before = prices_csv.read_bytes()
    code = ("import os, sys\n"
            "data, out = sys.argv[2], sys.argv[4]\n"
            "assert os.listdir(os.path.dirname(data)) == ['prices.csv'], os.listdir(os.path.dirname(data))\n"
            "assert os.path.basename(data) == 'prices.csv'\n"
            "open(data, 'w').write('spoiled')\n"
            "open(out, 'w').write('date,ticker,weight\\n')\n")
    ex = run(make_repo(code), prices_csv)
    assert ex.flags == set(), ex.stderr_tail
    assert prices_csv.read_bytes() == before


def test_timeout_kills_the_whole_process_tree(make_repo, prices_csv, tmp_path):
    marker = tmp_path / "alive"
    code = ("import subprocess, sys\n"
            "child = 'import sys, time; time.sleep(4); open(sys.argv[1], chr(119))'\n"
            f"subprocess.run([sys.executable, '-c', child, {str(marker)!r}])\n")
    start = time.perf_counter()
    ex = run(make_repo(code), prices_csv, dataclasses.replace(SMALL, timeout_s=1.5))
    assert ex.flags == {"TIMEOUT"} and ex.weights is None
    assert len(ex.wall_times) == 1  # no second run after a timeout
    assert time.perf_counter() - start < 4
    time.sleep(4)
    assert not marker.exists()


def test_crash_keeps_last_50_lines_of_stderr(make_repo, prices_csv):
    ex = run(make_repo("crash.py"), prices_csv)
    assert ex.flags == {"CRASH"}
    lines = ex.stderr_tail.splitlines()
    assert lines[0] == "line 30" and lines[49] == "line 79"
    assert "exit code 1" in ex.error


@pytest.mark.parametrize("code,error", [
    ("pass", "no weights.csv"),
    ("import sys; open(sys.argv[4], 'w').write('date,ticker,weight\\n2019-01-01,A,x\\n')", "row 2: bad weight"),
])
def test_missing_or_bad_output_is_a_crash(make_repo, prices_csv, code, error):
    ex = run(make_repo(code), prices_csv)
    assert ex.flags == {"CRASH"} and error in ex.error


def test_command_that_cannot_start_is_a_crash(make_repo, prices_csv):
    ex = run(make_repo("pass", command="./missing --data {prices} --out {weights}"), prices_csv)
    assert ex.flags == {"CRASH"} and "could not start" in ex.error


def test_linked_output_is_refused(make_repo, prices_csv, tmp_path):
    secret = tmp_path / "secret.csv"
    secret.write_text("date,ticker,weight\n")
    try:
        os.symlink(secret, tmp_path / "probe")
    except OSError:
        pytest.skip("this account cannot create symbolic links")
    ex = run(make_repo(f"import os, sys; os.symlink({str(secret)!r}, sys.argv[4])"), prices_csv)
    assert ex.flags == {"CRASH"}


def test_nondeterministic_keeps_the_first_run(make_repo, prices_csv, tmp_path):
    count = tmp_path / "count"
    code = ("import os, sys\n"
            f"n = {str(count)!r}\n"
            "w = 0.2 if os.path.exists(n) else 0.1\n"
            "open(n, 'w').close()\n"
            "open(sys.argv[4], 'w').write(f'date,ticker,weight\\n2019-01-01,A,{w}\\n')\n")
    ex = run(make_repo(code), prices_csv)
    assert ex.flags == {"NONDETERMINISTIC"}
    assert ex.weights.weight.tolist() == [0.1]


def test_line_endings_alone_are_not_a_difference(make_repo, prices_csv, tmp_path):
    count = tmp_path / "count"
    code = ("import os, sys\n"
            f"n = {str(count)!r}\n"
            "end = b'\\r\\n' if os.path.exists(n) else b'\\n'\n"
            "open(n, 'w').close()\n"
            "open(sys.argv[4], 'wb').write(b'date,ticker,weight' + end)\n")
    assert run(make_repo(code), prices_csv).flags == set()


@pytest.mark.parametrize("text", ["team: a\n", "- 1\n", "team: a\nstrategy: run {prices}\n", "team: A/../b\nstrategy: x {prices} {weights}\n",
                                  "team: a\nstrategy: 'x \" {prices} {weights}'\n", "a: ["])
def test_bad_horizon_yaml(tmp_path, text):
    (tmp_path / "horizon.yaml").write_text(text)
    with pytest.raises(InputError, match="horizon.yaml"):
        read_manifest(tmp_path)


def test_missing_horizon_yaml(tmp_path):
    with pytest.raises(InputError, match="horizon.yaml"):
        read_manifest(tmp_path)


@pytest.mark.parametrize("build", [
    "rm -rf /", "docker run {image}", "docker build .", "docker build -t {image}", "docker build -t {image} ..",
    "docker build -t {image} /", "docker build -t {image} https://example.com/x.git", "docker build -t {image} -o ../../x .",
    "docker build -t {image} --output=type=local,dest=/tmp .", "docker build -t {image} -f ../Dockerfile .",
    "docker build -t {image} --secret id=x,src=/etc/passwd .", "docker build -t {image} --build-context s=/ .",
    "docker build -t {image} --build-arg HOME .", "docker build -t {image} -t other .", "docker build -t {image} -f"])
def test_docker_mode_only_runs_docker_build(make_repo, build):
    repo = make_repo("cash_only.py")
    (repo / "horizon.yaml").write_text(f"team: team-07\nbuild: {build}\nstrategy: ./s {{prices}} {{weights}}\n")
    with pytest.raises(InputError, match="build"):
        prepare_strategy(repo, SMALL, local=False)


def test_ordinary_docker_build_lines_are_accepted(tmp_path):
    (tmp_path / "docker").mkdir()
    (tmp_path / "docker" / "Dockerfile").write_text("FROM scratch\n")
    line = "docker build -t {image} -f docker/Dockerfile --build-arg MODE=fast ."
    assert build_command(tmp_path, line, "img:1") == [
        "docker", "build", "-t", "img:1", "-f", "docker/Dockerfile", "--build-arg", "MODE=fast", "."]
    assert build_command(tmp_path, "docker build . --tag {image}", "img:1") == ["docker", "build", ".", "--tag", "img:1"]


def test_huge_output_is_a_crash_and_is_not_read(make_repo, prices_csv):
    code = "import sys; open(sys.argv[4], 'w').write('date,ticker,weight\\n' + 'x' * 2_000_000)"
    ex = run(make_repo(code), prices_csv, dataclasses.replace(SMALL, max_weights_mb=1))
    assert ex.flags == {"CRASH"} and "larger than 1 MB" in ex.error
