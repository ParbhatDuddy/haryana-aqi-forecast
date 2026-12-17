"""Phase 4 baseline and LightGBM quantile forecasting package."""

from haryana_aqi.models.baselines import (
    evaluate_climatology_baseline,
    evaluate_persistence_baseline,
    evaluate_same_hour_yesterday_baseline,
)
from haryana_aqi.models.metrics import (
    QuantileMetrics,
    compute_quantile_metrics,
    enforce_non_crossing,
)
from haryana_aqi.models.splits import (
    DEFAULT_CV_FOLDS,
    FINAL_HOLDOUT_SPLIT,
    PurgedSplit,
    apply_purged_split,
)
from haryana_aqi.models.trainer import (
    EXPERIMENT_CONFIGS,
    run_phase4_experiments,
)

__all__ = [
    "DEFAULT_CV_FOLDS",
    "EXPERIMENT_CONFIGS",
    "FINAL_HOLDOUT_SPLIT",
    "PurgedSplit",
    "QuantileMetrics",
    "apply_purged_split",
    "compute_quantile_metrics",
    "enforce_non_crossing",
    "evaluate_climatology_baseline",
    "evaluate_persistence_baseline",
    "evaluate_same_hour_yesterday_baseline",
    "run_phase4_experiments",
]
