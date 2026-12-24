"""horizon.yaml reader. Uses team, build and strategy; ignores every other key."""
import re
import shlex
from dataclasses import dataclass
from pathlib import Path

import yaml

from .config import InputError


@dataclass(frozen=True)
class TeamManifest:
    team: str
    build: str | None
    strategy: str


def check_team_name(team) -> str:
    # The name becomes part of a Docker image name.
    if not isinstance(team, str) or not re.fullmatch(r"[a-z0-9]+([_-][a-z0-9]+)*", team):
        raise InputError(f"horizon.yaml: team must be lower-case letters, digits, - or _, got {team!r}")
    return team


def split_command(name: str, command) -> list[str]:
    """Split a command line the way a POSIX shell would. No shell ever runs it."""
    if not isinstance(command, str):
        raise InputError(f"horizon.yaml: {name} must be one line of text")
    try:
        return shlex.split(command)
    except ValueError as e:
        raise InputError(f"horizon.yaml: {name}: {e}") from None


def read_manifest(repo) -> TeamManifest:
    path = Path(repo) / "horizon.yaml"
    if not path.is_file():
        raise InputError(f"no horizon.yaml in {repo}")
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8-sig"))
    except (yaml.YAMLError, UnicodeDecodeError) as e:
        raise InputError(f"horizon.yaml: not valid YAML: {e}") from None
    if not isinstance(raw, dict):
        raise InputError("horizon.yaml: expected 'name: value' lines")
    team, strategy = check_team_name(raw.get("team")), raw.get("strategy")
    split_command("strategy", strategy)
    if "{prices}" not in strategy or "{weights}" not in strategy:
        raise InputError("horizon.yaml: strategy must contain {prices} and {weights}")
    return TeamManifest(team, raw.get("build"), strategy)
