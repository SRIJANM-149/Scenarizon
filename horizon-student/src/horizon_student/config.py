"""The limits your strategy is checked against."""
from dataclasses import dataclass


class InputError(ValueError):
    """Something the caller supplied is missing or wrong."""


@dataclass(frozen=True)
class Config:
    max_weight: float = 0.20
    weight_sum_tol: float = 1e-9
    timeout_s: float = 300
    build_timeout_s: float = 1800
    runs_for_determinism: int = 2
    stderr_tail_lines: int = 50
    max_weights_mb: float = 50
    docker_cpus: float = 2
    docker_memory: str = "4g"
    lookahead_cuts: int = 5
    lookahead_tol: float = 1e-9
