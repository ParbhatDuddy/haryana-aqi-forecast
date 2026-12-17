"""Phase 3 leakage-safe feature engineering package."""

from haryana_aqi.features.pipeline import build_feature_dataset
from haryana_aqi.features.report import generate_phase3_artifacts
from haryana_aqi.features.schemas import (
    FEATURE_SCHEMA,
    SUPPORTED_HORIZONS,
    FeatureBuildSummary,
    FeatureColumnSpec,
)

__all__ = [
    "FEATURE_SCHEMA",
    "SUPPORTED_HORIZONS",
    "FeatureBuildSummary",
    "FeatureColumnSpec",
    "build_feature_dataset",
    "generate_phase3_artifacts",
]
