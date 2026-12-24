"""Hidden scenario system: run a team strategy on hidden scenarios, backtest its weights, report metrics."""
__version__ = "0.1.0"

from .config import Config, InputError
from .contract1 import Contract1Error
from .generate import generate_scenarios, validate_scenarios
from .lookahead import lookahead_check
from .metrics import compute_metrics
from .refbt import backtest
from .run import run_team

__all__ = ["Config", "Contract1Error", "InputError", "backtest", "compute_metrics", "generate_scenarios",
           "lookahead_check", "run_team", "validate_scenarios"]
