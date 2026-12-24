"""Run a team strategy, in Docker or as a local subprocess, with a time limit and a determinism check."""
import hashlib
import logging
import os
import shutil
import signal
import subprocess
import tempfile
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path

import pandas as pd

from . import contract1
from .config import Config, InputError
from .manifest import read_manifest, split_command

log = logging.getLogger("horizon_scenarios")


@dataclass(frozen=True)
class Strategy:
    repo: Path
    command: list[str]  # still holds {prices} and {weights}
    image: str | None  # None means local mode


@dataclass
class Execution:
    flags: set[str]
    weights: pd.DataFrame | None  # from the first run; None if it produced nothing usable
    wall_times: list[float] = field(default_factory=list)
    hashes: list[str] = field(default_factory=list)
    stderr_tail: str = ""  # never for a team report
    error: str = ""  # never for a team report


# ---------------------------------------------------------------- preparing

def repo_commit(repo) -> str | None:
    """HEAD of the team repo, with -dirty for uncommitted changes. None without git."""
    def git(*args):
        # fsmonitor names a program to run, and a copied repo can bring its own git config.
        return subprocess.run(["git", "-C", str(repo), "-c", "core.fsmonitor=false", *args], capture_output=True,
                              text=True, check=True).stdout.strip()
    try:
        return git("rev-parse", "HEAD") + ("-dirty" if git("status", "--porcelain", "--", ".") else "")
    except (OSError, subprocess.CalledProcessError):
        return None


def image_id(image: str) -> str | None:
    done = subprocess.run(["docker", "image", "inspect", "--format", "{{.Id}}", image], capture_output=True, text=True)
    return done.stdout.strip() if done.returncode == 0 else None


def build_command(repo: Path, build, image: str) -> list[str]:
    """Check the team's build line and fill in the image name.

    It runs on this machine with network access, so only options that stay inside the repo are accepted. Another build
    context or --output could read or write any file here, the hidden scenarios included.
    """
    def refuse(why: str):
        raise InputError(f"horizon.yaml: build: {why}; use docker build -t {{image}} [-f FILE] [--build-arg NAME=VALUE] .")

    command = split_command("build", build)
    if command[:2] != ["docker", "build"]:
        refuse("not a docker build command")
    tags = contexts = 0
    rest = iter(command[2:])
    for part in rest:
        if part == ".":
            contexts += 1
        elif part in ("-t", "--tag") and next(rest, None) == "{image}":
            tags += 1
        elif part in ("-f", "--file"):
            name = next(rest, None)
            if name is None or not (repo / name).resolve().is_relative_to(repo.resolve()):
                refuse("the Dockerfile must be inside the repo")
        elif part == "--build-arg":
            if "=" not in next(rest, ""):  # a bare name would pass on this machine's environment variable
                refuse("--build-arg needs NAME=VALUE")
        else:
            refuse(f"{part!r} is not accepted")
    if tags != 1 or contexts != 1:
        refuse("it needs -t {image} and the context . exactly once")
    return [image if part == "{image}" else part for part in command]


def _build(repo: Path, team: str, build, config: Config) -> str:
    commit = repo_commit(repo)
    clean = commit is not None and not commit.endswith("-dirty")
    image = f"hscen-{team}:{commit[:12] if clean else 'dev'}"
    command = build_command(repo, build, image)
    try:
        if clean and image_id(image):  # an image tagged with a clean commit cannot be stale
            return image
        log.info("building %s", image)
        done = subprocess.run(command, cwd=repo, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=config.build_timeout_s)
    except FileNotFoundError:
        raise InputError("docker is not installed; use --local to run without it") from None
    except subprocess.TimeoutExpired:
        raise InputError(f"docker build took more than {config.build_timeout_s} s") from None
    if done.returncode != 0:
        tail = "\n".join(done.stderr.splitlines()[-config.stderr_tail_lines:])
        raise InputError(f"docker build failed with exit code {done.returncode}:\n{tail}")
    return image


def prepare_strategy(repo, config: Config, local: bool) -> Strategy:
    """Read horizon.yaml and, in Docker mode, build the image if needed."""
    repo = Path(repo).resolve()
    manifest = read_manifest(repo)
    command = split_command("strategy", manifest.strategy)
    if local:
        log.warning("local mode does not block network access or access to other files on this machine")
        return Strategy(repo, command, None)
    return Strategy(repo, command, _build(repo, manifest.team, manifest.build, config))


# ---------------------------------------------------------------- one run

def _fill(command: list[str], prices: str, weights: str) -> list[str]:
    return [part.replace("{prices}", prices).replace("{weights}", weights) for part in command]


def _docker_command(strategy: Strategy, folder: Path, container: str, config: Config) -> list[str]:
    program, *args = _fill(strategy.command, "/data/prices.csv", "/data/weights.csv")
    return ["docker", "run", "--rm", "--name", container, "--network", "none",
            "--cpus", str(config.docker_cpus), "--memory", config.docker_memory,
            "--mount", f"type=bind,source={strategy.repo},target=/repo,readonly",
            "--mount", f"type=bind,source={folder},target=/data",
            "--workdir", "/repo", "--entrypoint", program, strategy.image, *args]


def _local_command(strategy: Strategy, folder: Path) -> list[str]:
    program, *args = _fill(strategy.command, str(folder / "prices.csv"), str(folder / "weights.csv"))
    if "/" in program:  # ./strategy is relative to the repo, not to where hscen was started
        program = str(strategy.repo / program)
    return [shutil.which(program) or program, *args]


def _kill(process: subprocess.Popen, container: str | None) -> None:
    if container:
        subprocess.run(["docker", "rm", "--force", container], capture_output=True)
    if os.name == "nt":
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(process.pid)], capture_output=True)
    else:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
    process.wait()


def _tail(path: Path, lines: int) -> str:
    with open(path, "rb") as f:
        f.seek(max(0, path.stat().st_size - 1_000_000))  # a runaway log must not fill memory
        return "\n".join(f.read().decode("utf-8", errors="replace").splitlines()[-lines:])


def _run_once(strategy: Strategy, prices_path: Path, config: Config) -> Execution:
    # ignore_cleanup_errors: a container may leave files owned by root, a killed process may still hold one open.
    with tempfile.TemporaryDirectory(prefix="hscen-", ignore_cleanup_errors=True) as tmp:
        folder = Path(tmp).resolve() / "data"
        folder.mkdir()
        shutil.copyfile(prices_path, folder / "prices.csv")  # contents only: no original name or timestamps
        stderr_path = folder.parent / "stderr.txt"
        container = None
        if strategy.image:
            container = f"hscen-{uuid.uuid4().hex}"
            folder.chmod(0o777)  # the image may run as another user
            command = _docker_command(strategy, folder, container, config)
        else:
            command = _local_command(strategy, folder)

        flag, error = None, ""
        start = time.perf_counter()
        with open(stderr_path, "wb") as stderr:
            try:
                # Without __pycache__ the repo stays clean in git, which --resume relies on.
                process = subprocess.Popen(command, cwd=strategy.repo, stdin=subprocess.DEVNULL,
                                           env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"},
                                           stdout=subprocess.DEVNULL, stderr=stderr, start_new_session=True)
                try:
                    code = process.wait(timeout=config.timeout_s)
                    if code != 0:
                        flag, error = "CRASH", f"exit code {code}"
                except subprocess.TimeoutExpired:
                    flag, error = "TIMEOUT", f"stopped after {config.timeout_s} s"
                    _kill(process, container)
                except BaseException:  # Ctrl-C must not leave the strategy running
                    _kill(process, container)
                    raise
            except OSError as e:
                flag, error = "CRASH", f"could not start: {e}"
        result = Execution(set(), None, [time.perf_counter() - start], [], _tail(stderr_path, config.stderr_tail_lines))

        weights_path = folder / "weights.csv"
        if flag is None:
            # A link could point at a file outside the folder.
            if weights_path.is_symlink() or not weights_path.is_file():
                flag, error = "CRASH", "no weights.csv was written"
            elif weights_path.stat().st_size > config.max_weights_mb * 1_000_000:
                flag, error = "CRASH", f"weights.csv is larger than {config.max_weights_mb:g} MB"
            else:
                content = weights_path.read_bytes().replace(b"\r\n", b"\n")
                result.hashes.append(hashlib.sha256(content).hexdigest())
                try:
                    result.weights = contract1.read_weights(weights_path)
                except contract1.Contract1Error as e:
                    flag, error = "CRASH", str(e)
        if flag:
            result.flags.add(flag)
            result.error = error
        return result


# ---------------------------------------------------------------- all runs of one scenario

def execute(strategy: Strategy, prices_path, config: Config) -> Execution:
    """Run the strategy runs_for_determinism times. Stops at the first run that fails."""
    first = _run_once(strategy, Path(prices_path), config)
    for _ in range(config.runs_for_determinism - 1):
        if first.flags - {"NONDETERMINISTIC"}:
            break
        again = _run_once(strategy, Path(prices_path), config)
        first.wall_times += again.wall_times
        first.hashes += again.hashes
        first.flags |= again.flags
        if again.flags:
            first.stderr_tail, first.error = again.stderr_tail, f"a repeat run failed: {again.error}"
        if again.flags or again.hashes != first.hashes[:1]:
            first.flags.add("NONDETERMINISTIC")
    return first
