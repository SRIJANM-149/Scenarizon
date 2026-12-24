import json
import shutil
import sys
from pathlib import Path

import pytest

from fixtures.make_fixtures import market, write_market
from horizon_scenarios import contract1
from horizon_scenarios.config import Config

STRATEGIES = Path(__file__).parent / "strategies"

# A small version of the real setup: 30 stocks, 40 warm-up days, windows of 100 to 150 days.
SMALL = Config(n_scenarios=2, warmup_trading_days=40, eval_years_min=0.4, eval_years_max=0.6,
               window_start="2019-01-01", window_end="2020-12-31", timeout_s=30)


@pytest.fixture
def make_repo(tmp_path):
    """Build a team repo around one script. `source` is a file in tests/strategies or Python code."""
    def make(source: str, team: str = "team-07", command: str | None = None) -> Path:
        repo = tmp_path / f"repo of {team}"  # a space in the path, on purpose
        repo.mkdir(exist_ok=True)
        if source.endswith(".py"):
            shutil.copy(STRATEGIES / source, repo / "strategy.py")
        else:
            (repo / "strategy.py").write_text(source, encoding="utf-8")
        shutil.copy(STRATEGIES / "_common.py", repo)
        command = command or f'"{Path(sys.executable).as_posix()}" strategy.py --data {{prices}} --out {{weights}}'
        (repo / "horizon.yaml").write_text(
            f"team: {team}\nbuild: docker build -t {{image}} .\nstrategy: {json.dumps(command)}\nother: [ignored]\n")
        return repo
    return make


@pytest.fixture(scope="session")
def prices_csv(tmp_path_factory):
    df = market()
    df = df[df.ticker.str.startswith("SYN0") & (df.ticker < "SYN030") & (df.date < "2019-09-01")]
    path = tmp_path_factory.mktemp("prices") / "prices.csv"
    contract1.write_prices(df, path)
    return path


@pytest.fixture(scope="session")
def source_data(tmp_path_factory):
    return write_market(tmp_path_factory.mktemp("market"))


@pytest.fixture(scope="session")
def scenario_dir(prices_csv, tmp_path_factory):
    folder = tmp_path_factory.mktemp("one") / "S01"
    folder.mkdir()
    shutil.copy(prices_csv, folder / "prices.csv")
    dates = sorted(contract1.read_prices(prices_csv).date.unique())
    (folder / "eval_start.txt").write_text(dates[40] + "\n")
    return folder


@pytest.fixture(scope="session")
def scenarios(source_data, tmp_path_factory):
    """Two generated scenarios, S01 and S02."""
    from horizon_scenarios.generate import generate_scenarios
    folder = tmp_path_factory.mktemp("generated")
    (folder / "seed.txt").write_text("12345\n")
    generate_scenarios(*source_data, folder / "seed.txt", folder / "scenarios", SMALL)
    return folder / "scenarios"
