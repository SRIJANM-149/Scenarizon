import pytest

from conftest import SMALL
from horizon_scenarios import contract1
from horizon_scenarios.lookahead import cut_dates, lookahead_check


def test_cut_dates_are_evenly_spaced_inside_the_window():
    assert cut_dates([str(i) for i in range(100, 160)], 5) == ["110", "120", "130", "140", "150"]


@pytest.mark.parametrize("script", ["lookahead_shift.py", "lookahead_center.py", "lookahead_zscore.py"])
def test_look_ahead_is_found(make_repo, scenario_dir, script):
    result = lookahead_check(make_repo(script), scenario_dir, SMALL, local=True)
    assert result.status == "LOOKAHEAD_SUSPECT" and len(result.cuts) == 5
    f = result.findings[0]
    assert f.date <= f.cut and f.weight_cut != f.weight_full and f.ticker.startswith("SYN")


@pytest.mark.parametrize("script", ["equal_weight.py", "cash_only.py", "overweight.py", "short.py"])
def test_no_false_alarm(make_repo, scenario_dir, script):
    result = lookahead_check(make_repo(script), scenario_dir, SMALL, local=True)
    assert (result.status, result.findings) == ("CLEAN", [])


def test_finding_names_the_first_difference(make_repo, scenario_dir):
    # Writes one row dated the 10th date, with a weight that depends on the number of dates in the file.
    code = ("from _common import load, save\n"
            "out, dates, closes = load()\n"
            "save(out, [(dates[9], 'SYN001', len(dates) / 1000)])\n")
    f = lookahead_check(make_repo(code), scenario_dir, SMALL, local=True).findings[0]
    dates = sorted(contract1.read_prices(scenario_dir / "prices.csv").date.unique())
    assert (f.date, f.ticker, f.weight_full) == (dates[9], "SYN001", len(dates) / 1000)
    assert f.weight_cut == (dates.index(f.cut) + 1) / 1000


@pytest.mark.parametrize("script,reason", [("random_unseeded.py", "NONDETERMINISTIC"), ("crash.py", "CRASH")])
def test_check_that_cannot_be_completed_is_neither_clean_nor_suspect(make_repo, scenario_dir, script, reason):
    result = lookahead_check(make_repo(script), scenario_dir, SMALL, local=True)
    assert result.status == "INCONCLUSIVE" and reason in result.reason


def test_failure_on_a_shortened_file_is_inconclusive(make_repo, scenario_dir):
    code = ("import sys\nfrom _common import load, save\n"
            "out, dates, closes = load()\n"
            "assert len(dates) > 170\nsave(out, [])\n")
    result = lookahead_check(make_repo(code), scenario_dir, SMALL, local=True)
    assert result.status == "INCONCLUSIVE" and "CRASH" in result.reason
