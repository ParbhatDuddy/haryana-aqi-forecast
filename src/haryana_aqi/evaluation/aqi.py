"""Indian CPCB PM2.5 AQI-category mapping and classification accuracy metrics."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import asdict, dataclass
from typing import Any

import numpy as np
from numpy.typing import NDArray

from haryana_aqi.config import CpcbBreakpoint


@dataclass(frozen=True)
class AqiCategoryMetrics:
    """CPCB PM2.5 category agreement metrics."""

    n_obs: int
    exact_accuracy: float
    within_one_accuracy: float
    severe_support: int
    severe_pred_count: int
    severe_recall: float | None
    severe_precision: float | None
    categories: list[str]
    confusion_matrix: list[list[int]]

    def to_dict(self) -> dict[str, Any]:
        """Return JSON-serializable dictionary."""
        return asdict(self)


def pm25_to_cpcb_category(value: float, breakpoints: Sequence[CpcbBreakpoint]) -> str:
    """Map a single PM2.5 concentration (ug/m3) to its CPCB category."""
    clamped = max(0.0, float(value))
    for bp in breakpoints:
        if bp.pm25_max is None or clamped <= bp.pm25_max:
            return bp.category
    return breakpoints[-1].category


def classify_pm25_array(
    values: NDArray[np.float64],
    breakpoints: Sequence[CpcbBreakpoint],
) -> NDArray[np.int64]:
    """Vectorized mapping of PM2.5 array to breakpoint index `0..len(breakpoints)-1`."""
    clamped = np.maximum(0.0, values)
    idx = np.full(len(clamped), len(breakpoints) - 1, dtype=np.int64)
    # Assign from highest threshold down or lowest up cleanly
    assigned = np.zeros(len(clamped), dtype=np.bool_)
    for i, bp in enumerate(breakpoints):
        mask = ~assigned if bp.pm25_max is None else (~assigned) & (clamped <= bp.pm25_max)
        idx[mask] = i
        assigned |= mask
    return idx


def compute_aqi_category_metrics(
    y_true: NDArray[np.float64],
    y_pred: NDArray[np.float64],
    breakpoints: Sequence[CpcbBreakpoint],
) -> AqiCategoryMetrics:
    """Compute exact, +/-1 category accuracy, Severe precision/recall, and confusion matrix."""
    cats = [bp.category for bp in breakpoints]
    k = len(cats)
    if len(y_true) == 0:
        return AqiCategoryMetrics(
            n_obs=0,
            exact_accuracy=0.0,
            within_one_accuracy=0.0,
            severe_support=0,
            severe_pred_count=0,
            severe_recall=None,
            severe_precision=None,
            categories=cats,
            confusion_matrix=[[0] * k for _ in range(k)],
        )

    t_idx = classify_pm25_array(y_true, breakpoints)
    p_idx = classify_pm25_array(y_pred, breakpoints)

    exact = np.count_nonzero(t_idx == p_idx) / len(t_idx)
    within1 = np.count_nonzero(np.abs(t_idx - p_idx) <= 1) / len(t_idx)

    cm = [[0] * k for _ in range(k)]
    t_list: list[int] = t_idx.tolist()
    p_list: list[int] = p_idx.tolist()
    for ti, pi in zip(t_list, p_list, strict=True):
        cm[ti][pi] += 1

    sev_i = k - 1
    sev_true = t_idx == sev_i
    sev_pred = p_idx == sev_i
    sev_tp = int(np.count_nonzero(sev_true & sev_pred))
    sev_sup = int(np.count_nonzero(sev_true))
    sev_pc = int(np.count_nonzero(sev_pred))
    sev_rec = round(sev_tp / sev_sup, 4) if sev_sup > 0 else None
    sev_prec = round(sev_tp / sev_pc, 4) if sev_pc > 0 else None

    return AqiCategoryMetrics(
        n_obs=len(y_true),
        exact_accuracy=round(exact, 4),
        within_one_accuracy=round(within1, 4),
        severe_support=sev_sup,
        severe_pred_count=sev_pc,
        severe_recall=sev_rec,
        severe_precision=sev_prec,
        categories=cats,
        confusion_matrix=cm,
    )
