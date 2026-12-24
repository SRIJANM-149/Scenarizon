import pandas as pd
import pytest

from horizon_scenarios.config import Config, InputError
from horizon_scenarios.metrics import Metrics, aggregate, compute_metrics

CFG = Config()


def curve(values, start="2024-01-01"):
    dates = [d.strftime("%Y-%m-%d") for d in pd.date_range(start, periods=len(values))]
    return pd.DataFrame({"date": dates, "equity": [float(v) for v in values]})


def test_constant_growth():
    # 252 returns of 0.1%: CAGR = 1.001**252 - 1 = 0.286434..., no drawdown, no volatility.
    m = compute_metrics(curve([100 * 1.001**i for i in range(253)]), "2024-01-01", CFG)
    assert m.cagr == pytest.approx(1.001**252 - 1)
    assert m.max_dd == 0
    assert m.sharpe is None and m.zero_vol


def test_known_drawdown_and_sharpe():
    # Peak 120, trough 90: 1 - 90/120 = 25%.
    m = compute_metrics(curve([100, 120, 90, 108]), "2024-01-01", CFG)
    assert m.max_dd == pytest.approx(25)
    # Returns 0.2, -0.25, 0.2: mean 0.05, sd sqrt((0.0225 + 0.09 + 0.0225)/2) = sqrt(0.0675).
    assert m.sharpe == pytest.approx(0.05 / 0.0675**0.5 * 252**0.5)
    assert m.cagr == pytest.approx(1.08 ** (252 / 3) - 1)


def test_only_the_evaluation_window_counts():
    # The crash from 1000 to 100 is in the warm-up.
    m = compute_metrics(curve([1000, 100, 110, 121.5]), "2024-01-02", CFG)
    assert m.max_dd == 0
    assert m.cagr == pytest.approx(1.215 ** (252 / 2) - 1)


def test_turnover():
    # Open equity 100 each day. Trades: 50 bought and 30 sold on day 2, one warm-up trade ignored.
    # (0 + 80/100 + 0) / 3 = 0.26667.
    equity = curve([100, 100, 101, 102])
    trades = pd.DataFrame({"date": ["2024-01-01", "2024-01-03", "2024-01-03"], "notional": [99.0, 50.0, -30.0]})
    m = compute_metrics(equity, "2024-01-02", CFG, trades=trades, open_equity=curve([100] * 4))
    assert m.turnover == pytest.approx(0.8 / 3)


def test_wiped_out_equity_has_no_sharpe_or_cagr():
    m = compute_metrics(curve([100, 50, -10, 20]), "2024-01-01", CFG)
    assert m.sharpe is None and m.cagr is None and not m.zero_vol
    assert m.max_dd == pytest.approx(110)


def test_too_short_window_is_an_input_error():
    with pytest.raises(InputError):
        compute_metrics(curve([100, 101, 102]), "2024-01-02", CFG)


def test_aggregate():
    rows = [Metrics(s, c, d, t, False) for s, c, d, t in [(1, 0.1, 10, 0.2), (-1, 0.3, 30, 0.4), (3, 0.2, 20, 0.6)]]
    a = aggregate(rows)
    assert a["mean"] == pytest.approx({"sharpe": 1, "cagr": 0.2, "max_dd": 20, "turnover": 0.4})
    assert a["sd"] == pytest.approx({"sharpe": 2, "cagr": 0.1, "max_dd": 10, "turnover": 0.2})
    assert (a["min"]["sharpe"], a["median"]["sharpe"], a["max"]["sharpe"]) == (-1, 1, 3)
    assert a["sharpe_gt_0"] == {"sharpe": 2}


def test_aggregate_of_nothing_is_empty():
    assert aggregate([])["mean"] == {"sharpe": None, "cagr": None, "max_dd": None, "turnover": None}
