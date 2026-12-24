import pytest

from horizon_scenarios.config import Config, InputError


def test_defaults_match_the_brief():
    c = Config()
    assert (c.n_scenarios, c.stocks_per_scenario, c.cash, c.cost, c.max_weight) == (30, 30, 1_000_000, 0.001, 0.20)
    assert (c.timeout_s, c.window_start, c.window_end) == (300, "2012-01-01", "2025-12-31")


def test_yaml_overrides_and_unquoted_dates(tmp_path):
    f = tmp_path / "c.yaml"
    f.write_text("timeout_s: 3\nwindow_start: 2015-01-01\n")
    c = Config.from_yaml(f)
    assert (c.timeout_s, c.window_start, c.cost) == (3, "2015-01-01", 0.001)


@pytest.mark.parametrize("text", ["nope: 1", "timeout_s: fast", "cost: -1", "runs_for_determinism: 0", "- 1",
                                  "eval_years_min: 5", "n_scenarios: 2.5", "window_start: soon", "cash: .nan", "a: [", "docker_memory: 4"])
def test_bad_yaml_is_an_input_error(tmp_path, text):
    f = tmp_path / "c.yaml"
    f.write_text(text)
    with pytest.raises(InputError):
        Config.from_yaml(f)
