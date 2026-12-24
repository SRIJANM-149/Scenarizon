import dataclasses
import json
import shutil

import pytest

from conftest import SMALL
from fixtures.make_fixtures import BAD_PRICE, GAP, SPLIT
from horizon_scenarios.config import InputError
from horizon_scenarios.contract1 import read_prices
from horizon_scenarios.generate import generate_scenarios, validate_scenarios
from horizon_scenarios.scenario import load_scenario


def files(folder):
    return {f.relative_to(folder).as_posix(): f.read_bytes() for f in folder.rglob("*") if f.is_file()}


def make(source_data, tmp_path, name, seed="12345", config=SMALL):
    (tmp_path / f"{name}.seed").write_text(seed)
    generate_scenarios(*source_data, tmp_path / f"{name}.seed", tmp_path / name, config)
    return files(tmp_path / name)


def test_same_seed_is_byte_identical_and_other_seed_is_not(source_data, scenarios, tmp_path):
    first = files(scenarios)
    assert set(first) == {"manifest.json"} | {f"S0{i}/{n}" for i in (1, 2) for n in ("prices.csv", "eval_start.txt", "tickers.txt")}
    assert make(source_data, tmp_path, "again") == first
    assert make(source_data, tmp_path, "other", seed="999")["S01/prices.csv"] != first["S01/prices.csv"]


def test_scenarios_are_independent_and_hold_complete_clean_data(source_data, scenarios, tmp_path):
    config = dataclasses.replace(SMALL, n_scenarios=12)
    out = make(source_data, tmp_path, "many", config=config)
    # The first two do not depend on how many follow.
    assert {k: v for k, v in out.items() if k[:3] in ("S01", "S02")} == {k: v for k, v in files(scenarios).items() if "/" in k}

    fault_date = sorted(read_prices_dates(source_data[0]))[150]
    windows_over_fault = 0
    for i in range(1, 13):
        s = load_scenario(tmp_path / "many" / f"S{i:02d}")
        rows = s.prices.groupby("ticker").date.apply(list)
        dates = sorted(s.prices.date.unique())
        assert len(rows) == 30
        assert all(r == dates for r in rows)
        assert dates.index(s.eval_start) == 40  # warm-up rows before the window, for every ticker
        assert int(0.4 * 252) <= len(dates) - 40 <= int(0.6 * 252)
        assert rows.index.tolist() == (tmp_path / "many" / s.id / "tickers.txt").read_text().split()
        if dates[0] <= fault_date <= dates[-1]:
            windows_over_fault += 1
            assert not {SPLIT, GAP, BAD_PRICE} & set(rows.index)
    assert windows_over_fault


def read_prices_dates(path):
    return read_prices(path, problems=[]).date.unique()


def test_manifest_holds_provenance_but_not_the_seed(scenarios):
    m = json.loads((scenarios / "manifest.json").read_text())
    assert m["universe_date"] == "2026-01-15" and m["config"]["n_scenarios"] == 2
    assert len(m["seed_sha256"]) == len(m["data_sha256"]) == len(m["scenarios"]["S01"]["prices_sha256"]) == 64
    assert "12345" not in json.dumps({k: v for k, v in m.items() if "sha256" not in k and k != "scenarios"})


def test_missing_seed_file_is_created(source_data, tmp_path):
    result = generate_scenarios(*source_data, tmp_path / "seed.txt", tmp_path / "out", SMALL)
    assert result.seed_created and 0 <= int((tmp_path / "seed.txt").read_text()) < 2**64


@pytest.mark.parametrize("seed", ["abc", "-1", str(2**64), ""])
def test_bad_seed(source_data, tmp_path, seed):
    with pytest.raises(InputError, match="64-bit"):
        make(source_data, tmp_path, "x", seed=seed)


def test_existing_scenarios_are_never_overwritten(source_data, scenarios, tmp_path):
    (tmp_path / "s.txt").write_text("1")
    with pytest.raises(InputError, match="not empty"):
        generate_scenarios(*source_data, tmp_path / "s.txt", scenarios, SMALL)


def test_clear_error_when_too_few_stocks_qualify(source_data, tmp_path):
    with pytest.raises(InputError, match=r"S01: .*50 attempts.*39 tickers|S01: .*50 attempts"):
        make(source_data, tmp_path, "x", config=dataclasses.replace(SMALL, stocks_per_scenario=40))
    with pytest.raises(InputError, match="S01: .*50 attempts"):
        make(source_data, tmp_path, "y", config=dataclasses.replace(SMALL, window_end="2019-03-01"))


def test_validate(scenarios, tmp_path):
    assert validate_scenarios(scenarios).problems == []
    copy = tmp_path / "copy"
    shutil.copytree(scenarios, copy)
    with open(copy / "S01" / "prices.csv", "ab") as f:
        f.write(b"\n")
    (copy / "S02" / "eval_start.txt").write_text("2019-01-01\n")
    (copy / "S03").mkdir()
    problems = validate_scenarios(copy).problems
    assert [p.split(":")[0] for p in problems] == ["S01", "S02", "S03"]
    shutil.rmtree(copy / "S01")
    assert any(p.startswith("S01") for p in validate_scenarios(copy).problems)
