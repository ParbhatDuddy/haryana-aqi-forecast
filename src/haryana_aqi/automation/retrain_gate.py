"""Metric gate for weekly automated model retraining."""

from __future__ import annotations


def should_promote_model(
    *,
    candidate_mae: float,
    incumbent_mae: float | None,
    min_improvement: float = 0.0,
) -> bool:
    """Return True iff candidate model beats or matches incumbent within `min_improvement`.

    Never promotes a worse model when `incumbent_mae` is known.
    """
    if candidate_mae < 0.0 or candidate_mae != candidate_mae:
        return False
    if incumbent_mae is None:
        return True
    return candidate_mae <= (incumbent_mae - min_improvement)
