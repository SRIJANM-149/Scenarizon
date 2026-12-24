"""hsmentor: clone a team's repo and run it on the hidden scenarios. Every other module is copied by ../sync.py."""
import argparse
import logging
import os
import subprocess
import sys
from pathlib import Path

from .cli import _handler, _run, register
from .config import InputError


def _git(folder: Path, *args: str) -> str:
    try:
        # Without a terminal prompt, a missing login is an error instead of a hang.
        done = subprocess.run(["git", "-C", str(folder), *args], capture_output=True, text=True, encoding="utf-8",
                              errors="replace", env={**os.environ, "GIT_TERMINAL_PROMPT": "0"})
    except FileNotFoundError:
        raise InputError("git is not installed") from None
    if done.returncode != 0:
        raise InputError(f"git {args[0]} failed: {' '.join(done.stderr.split())}")
    return done.stdout.strip()


def fetch_repo(url: str, folder, ref: str = "HEAD") -> None:
    """Put one commit of url into folder: the default branch, or a named branch, tag or full commit hash."""
    folder = Path(folder)
    if not (folder / ".git").exists():
        folder.mkdir(parents=True, exist_ok=True)
        _git(folder, "init", "--quiet")
        # Windows line endings would break a team's shell scripts inside the Linux container.
        _git(folder, "config", "core.autocrlf", "false")
        _git(folder, "remote", "add", "--", "origin", url)
    elif _git(folder, "config", "remote.origin.url") != url:
        raise InputError(f"{folder} holds a clone of another repo; use another --out")
    _git(folder, "fetch", "--quiet", "--depth", "1", "--", "origin", ref)
    _git(folder, "checkout", "--quiet", "--force", "--detach", "FETCH_HEAD")


def _team(args, config) -> int:
    out = Path(args.out)
    args.repo = out / "repo"
    # Once there are results, the clone must stay at the commit that produced them.
    if not (out / "mentor" / "run_manifest.json").exists():
        fetch_repo(args.git, args.repo, args.ref)
    return _run(args, config)


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    parser = argparse.ArgumentParser(prog="hsmentor")
    commands = parser.add_subparsers(required=True, metavar="COMMAND")
    p = commands.add_parser("team", help="clone a team's repo and run it on the hidden scenarios")
    p.add_argument("--git", required=True, help="address of the team's repo, as for git clone")
    p.add_argument("--team", required=True, help="team name, as in the team's horizon.yaml")
    p.add_argument("--scenarios", required=True, help="scenarios folder")
    p.add_argument("--out", required=True, help="results folder for this team; the clone goes to OUT/repo")
    p.add_argument("--ref", default="HEAD", help="branch, tag or full commit hash; default: the default branch")
    p.add_argument("--only", help="comma-separated scenario IDs, e.g. S01,S05")
    p.add_argument("--local", action="store_true", help="run without Docker: the team's code can read your files")
    p.add_argument("--skip-lookahead", action="store_true")
    p.add_argument("--resume", action="store_true", help="finish an interrupted run, on the commit it started with")
    p.add_argument("--config", help="YAML file that overrides Config defaults")
    p.set_defaults(func=_handler(_team))
    register(commands)
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
