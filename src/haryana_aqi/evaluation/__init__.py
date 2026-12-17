"""Phase 5 comprehensive evaluation package."""

from haryana_aqi.evaluation.aqi import (
    AqiCategoryMetrics,
    classify_pm25_array,
    compute_aqi_category_metrics,
    pm25_to_cpcb_category,
)
from haryana_aqi.evaluation.evaluator import run_phase5_evaluation
from haryana_aqi.evaluation.report import generate_phase5_artifacts

__all__ = [
    "AqiCategoryMetrics",
    "classify_pm25_array",
    "compute_aqi_category_metrics",
    "generate_phase5_artifacts",
    "pm25_to_cpcb_category",
    "run_phase5_evaluation",
]
