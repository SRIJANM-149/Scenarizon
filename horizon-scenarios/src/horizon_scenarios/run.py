"""One team, all scenarios, end to end."""
import datetime as dt
import json
import logging
from dataclasses import asdict, dataclass
from pathlib import Path

from . import __version__
from .config import Config, InputError
from .constraints import check_constraints
from .contract1 import read_weights
from .execute import Execution, execute, image_id, prepare_strategy, repo_commit
from .generate import read_scenarios_manifest
from .lookahead import CLEAN, NOT_RUN, SUSPECT, Finding, LookaheadResult, check_strategy
from .manifest import read_manifest
from .metrics import compute_metrics
from .refbt import backtest
from .report import ScenarioResult, write_reports, write_scenario_files
from .scenario import Scenario, file_sha256, load_scenario

log = logging.getLogger("horizon_scenarios")


@dataclass(frozen=True)
class TeamRun:
    team: str
    results: list[ScenarioResult]
    lookahead: LookaheadResult
    out: Path

    @property
    def has_flags(self) -> bool:
        return self.lookahead.status not in (CLEAN, NOT_RUN) or any(r.flags != {"OK"} for r in self.results)


def _evaluate(scenario: Scenario, execution: Execution, lookahead: LookaheadResult, config: Config) -> ScenarioResult:
    flags, violations, result, metrics = set(execution.flags), [], None, None
    if execution.weights is not None:
        violations = check_constraints(execution.weights, scenario.prices, config)
        result = backtest(scenario.prices, execution.weights, config.cash, config.cost)
        metrics = compute_metrics(result.equity, scenario.eval_start, config, result.trades, result.open_equity)
    if violations:
        flags.add("CONSTRAINT_BREACH")
    if lookahead.status == SUSPECT:  # a strategy that reads the future does so in every scenario
        flags.add(SUSPECT)
    if not flags:
        flags = {"OK", "ZERO_VOL"} if metrics.zero_vol else {"OK"}
    dates = scenario.prices["date"]
    return ScenarioResult(scenario.id, scenario.sha256, (dates.min(), scenario.eval_start, dates.max()), flags,
                          execution, violations, result, metrics)


def _manifest_entry(r: ScenarioResult) -> dict:
    e = r.execution
    return {"prices_sha256": r.sha256, "flags": sorted(r.flags), "execution_flags": sorted(e.flags), "error": e.error,
            "wall_times": e.wall_times, "weights_sha256": e.hashes}


def _load_execution(folder: Path, entry: dict) -> Execution:
    weights = folder / "weights.csv"
    return Execution(set(entry["execution_flags"]), read_weights(weights) if weights.exists() else None,
                     entry["wall_times"], entry["weights_sha256"],
                     (folder / "stderr_tail.txt").read_text(encoding="utf-8"), entry["error"])


def _load_lookahead(path: Path) -> LookaheadResult:
    raw = json.loads(path.read_text(encoding="utf-8"))
    return LookaheadResult(**{**raw, "findings": [Finding(**f) for f in raw["findings"]]})


def run_team(repo, team: str, scenarios, out, config: Config, only: list[str] | None = None, local: bool = False,
             skip_lookahead: bool = False, resume: bool = False) -> TeamRun:
    scenarios, out = Path(scenarios), Path(out)
    named = read_manifest(repo).team
    if named != team:
        raise InputError(f"--team is {team} but horizon.yaml says {named}")

    scenarios_manifest = read_scenarios_manifest(scenarios)
    entries = scenarios_manifest["scenarios"]
    unknown = [sid for sid in only or [] if sid not in entries]
    if unknown:
        raise InputError(f"no such scenario: {', '.join(unknown)}")

    # What must be equal before results of an earlier run may be reused.
    identity = {"team": team, "package_version": __version__, "mode": "local" if local else "docker",
                "repo_commit": repo_commit(repo), "config": asdict(config)}
    manifest_path, done = out / "mentor" / "run_manifest.json", {}
    start_time = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
    if manifest_path.exists():
        if not resume:
            raise InputError(f"{out} already holds results; use --resume or another --out")
        earlier = json.loads(manifest_path.read_text(encoding="utf-8"))
        changed = [k for k in identity if earlier.get(k) != identity[k]]
        if changed:
            raise InputError(f"cannot resume {out}: {', '.join(changed)} changed since that run; use another --out")
        done, start_time = earlier["scenarios"], earlier["start_time"]

    check_id = next(iter(entries))  # S01
    wanted = [sid for sid in entries if sid in done or not only or sid in only]
    for sid in {*wanted, check_id}:
        if file_sha256(scenarios / sid / "prices.csv") != entries[sid]["prices_sha256"]:
            raise InputError(f"{sid}: prices.csv does not match the hash in manifest.json")
    done = {sid: e for sid, e in done.items() if sid in entries and e["prices_sha256"] == entries[sid]["prices_sha256"]}

    strategy = prepare_strategy(repo, config, local)

    lookahead, lookahead_path = LookaheadResult(NOT_RUN), out / "mentor" / "lookahead.json"
    if done and lookahead_path.exists():
        lookahead = _load_lookahead(lookahead_path)
    if lookahead.status == NOT_RUN and not skip_lookahead:
        log.info("look-ahead check on %s", check_id)
        lookahead = check_strategy(strategy, load_scenario(scenarios / check_id), config)

    results: dict[str, ScenarioResult] = {}
    run_manifest = {**identity, "image_id": image_id(strategy.image) if strategy.image else None,
                    "start_time": start_time, "end_time": None}

    def write():
        ordered = [results[sid] for sid in entries if sid in results]
        write_reports(out, team, ordered, lookahead,
                      {**run_manifest, "scenarios": {r.id: _manifest_entry(r) for r in ordered}},
                      scenarios_manifest["universe_date"], config)

    for sid in sorted(wanted, key=lambda s: s not in done):  # finished ones first, so no write ever drops them
        scenario = load_scenario(scenarios / sid)
        if sid in done:
            execution = _load_execution(out / "mentor" / "per_scenario" / sid, done[sid])
        else:
            log.info("running %s", sid)
            execution = execute(strategy, scenario.prices_path, config)
        results[sid] = _evaluate(scenario, execution, lookahead, config)
        write_scenario_files(out / "mentor", results[sid])
        if done.keys() <= results.keys():
            write()
    run_manifest["end_time"] = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
    write()
    return TeamRun(team, [results[sid] for sid in entries if sid in results], lookahead, out)
