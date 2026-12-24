import pandas as pd

from fixtures.make_fixtures import case_frames
from horizon_scenarios.config import Config
from horizon_scenarios.constraints import check_constraints

PRICES = case_frames("halted_on_execution_date")[0]  # A and B, 2024-01-01 to 2024-01-05


def rules(*rows):
    w = pd.DataFrame(rows, columns=["date", "ticker", "weight"])
    return [(v.date, v.ticker, v.rule) for v in check_constraints(w, PRICES, Config())]


def test_clean_weights():
    assert rules(("2024-01-01", "A", 0.2), ("2024-01-01", "B", 0.2 + 1e-12)) == []


def test_each_rule_names_date_and_ticker():
    assert rules(("2024-01-01", "A", -0.1)) == [("2024-01-01", "A", "negative weight")]
    assert rules(("2024-01-01", "B", 0.21)) == [("2024-01-01", "B", "weight above maximum")]
    assert rules(("2024-01-01", "X", 0.1)) == [("2024-01-01", "X", "ticker not in prices.csv")]
    assert rules(("2023-12-31", "A", 0.1)) == [("2023-12-31", "A", "date outside prices.csv")]
    assert rules(("2024-01-06", "A", 0.1)) == [("2024-01-06", "A", "date outside prices.csv")]


def test_sum_above_one():
    rows = [("2024-01-02", t, 0.2) for t in "ABCDEF"]
    assert ("2024-01-02", "", "weights sum above 1") in rules(*rows)
    assert ("2024-01-02", "", "weights sum above 1") not in rules(*rows[:5])


def test_every_violation_is_listed():
    assert len(rules(("2024-01-01", "A", -0.1), ("2024-01-02", "A", -0.1), ("2024-01-02", "B", 0.9))) == 3


def test_date_between_trading_dates_is_allowed():
    holiday = case_frames("holiday_decision")
    assert check_constraints(holiday[1].assign(weight=0.1), holiday[0], Config()) == []
