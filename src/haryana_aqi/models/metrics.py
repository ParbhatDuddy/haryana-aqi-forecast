"""Evaluation metrics and quantile-crossing repair for Phase 4."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any

import numpy as np
from numpy.typing import NDArray


@dataclass(frozen=True)
class QuantileMetrics:
    """Point and probabilistic quantile evaluation metrics."""

    n_obs: int
    mae: float
    rmse: float
    pinball_q10: float
    pinball_q50: float
    pinball_q90: float
    coverage_80: float
    mean_interval_width: float
    raw_crossing_count: int

    def to_dict(self) -> dict[str, Any]:
        """Return JSON-serializable dictionary."""
        return asdict(self)


def pinball_loss(
    y_true: NDArray[np.float64],
    y_pred: NDArray[np.float64],
    alpha: float,
) -> float:
    """Compute mean pinball (quantile) loss for quantile level `alpha`."""
    diff = y_true - y_pred
    loss = np.maximum(alpha * diff, (alpha - 1.0) * diff)
    return float(np.mean(loss))


def enforce_non_crossing(
    q10: NDArray[np.float64],
    q50: NDArray[np.float64],
    q90: NDArray[np.float64],
) -> tuple[NDArray[np.float64], NDArray[np.float64], NDArray[np.float64], int]:
    """Sort quantile predictions per row to prevent crossing; return raw crossing count."""
    crossings = int(np.sum((q10 > q50) | (q50 > q90) | (q10 > q90)))
    stacked = np.column_stack([q10, q50, q90])
    sorted_q = np.sort(stacked, axis=1)
    return sorted_q[:, 0], sorted_q[:, 1], sorted_q[:, 2], crossings


def compute_quantile_metrics(
    y_true: NDArray[np.float64],
    q10: NDArray[np.float64],
    q50: NDArray[np.float64],
    q90: NDArray[np.float64],
) -> QuantileMetrics:
    """Compute MAE, RMSE, pinball losses, 80% coverage, width, and crossing count."""
    if len(y_true) == 0:
        return QuantileMetrics(0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0)

    q10_s, q50_s, q90_s, crossings = enforce_non_crossing(q10, q50, q90)
    err = y_true - q50_s
    mae = float(np.mean(np.abs(err)))
    rmse = float(np.sqrt(np.mean(err * err)))
    p10 = pinball_loss(y_true, q10_s, 0.1)
    p50 = pinball_loss(y_true, q50_s, 0.5)
    p90 = pinball_loss(y_true, q90_s, 0.9)
    cov80 = float(np.mean((y_true >= q10_s) & (y_true <= q90_s)))
    width = float(np.mean(q90_s - q10_s))
    return QuantileMetrics(
        n_obs=len(y_true),
        mae=round(mae, 4),
        rmse=round(rmse, 4),
        pinball_q10=round(p10, 4),
        pinball_q50=round(p50, 4),
        pinball_q90=round(p90, 4),
        coverage_80=round(cov80, 4),
        mean_interval_width=round(width, 4),
        raw_crossing_count=crossings,
    )
