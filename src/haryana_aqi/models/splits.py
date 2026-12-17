"""Chronological expanding-window validation splits with >=72h purge/embargo."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import numpy as np
from numpy.typing import NDArray


@dataclass(frozen=True)
class PurgedSplit:
    """Purged chronological train/eval split preventing cross-horizon leakage."""

    name: str
    train_end_utc: datetime
    eval_start_utc: datetime
    eval_end_utc: datetime
    embargo_hours: int = 72

    def __post_init__(self) -> None:
        min_eval_start = self.train_end_utc + timedelta(hours=self.embargo_hours)
        if self.eval_start_utc < min_eval_start:
            raise ValueError(
                f"Split {self.name!r} violates {self.embargo_hours}h embargo: "
                f"eval_start_utc={self.eval_start_utc} < {min_eval_start}"
            )
        if self.eval_end_utc < self.eval_start_utc:
            raise ValueError(f"Split {self.name!r} has eval_end_utc < eval_start_utc")


DEFAULT_CV_FOLDS: tuple[PurgedSplit, ...] = (
    PurgedSplit(
        name="cv_fold_1_winter",
        train_end_utc=datetime(2025, 12, 31, 23, 30, tzinfo=UTC),
        eval_start_utc=datetime(2026, 1, 4, 0, 30, tzinfo=UTC),
        eval_end_utc=datetime(2026, 3, 31, 23, 30, tzinfo=UTC),
        embargo_hours=72,
    ),
    PurgedSplit(
        name="cv_fold_2_summer",
        train_end_utc=datetime(2026, 3, 31, 23, 30, tzinfo=UTC),
        eval_start_utc=datetime(2026, 4, 4, 0, 30, tzinfo=UTC),
        eval_end_utc=datetime(2026, 6, 30, 23, 30, tzinfo=UTC),
        embargo_hours=72,
    ),
    PurgedSplit(
        name="cv_fold_3_monsoon_early_oct",
        train_end_utc=datetime(2026, 6, 30, 23, 30, tzinfo=UTC),
        eval_start_utc=datetime(2026, 7, 4, 0, 30, tzinfo=UTC),
        eval_end_utc=datetime(2026, 10, 11, 23, 30, tzinfo=UTC),
        embargo_hours=72,
    ),
)

FINAL_HOLDOUT_SPLIT = PurgedSplit(
    name="final_holdout_post_monsoon_2026",
    train_end_utc=datetime(2026, 10, 11, 23, 30, tzinfo=UTC),
    eval_start_utc=datetime(2026, 10, 15, 0, 30, tzinfo=UTC),
    eval_end_utc=datetime(2026, 12, 17, 10, 30, tzinfo=UTC),
    embargo_hours=72,
)


def apply_purged_split(
    issue_ts_us: NDArray[np.int64],
    target_ts_us: NDArray[np.int64],
    split: PurgedSplit,
) -> tuple[NDArray[np.bool_], NDArray[np.bool_]]:
    """Return boolean (train_mask, eval_mask) with strict target-cutoff and embargo.

    `issue_ts_us` and `target_ts_us` are int64 UTC epoch-microsecond arrays.
    """
    train_end_us = int(split.train_end_utc.timestamp() * 1_000_000)
    eval_start_us = int(split.eval_start_utc.timestamp() * 1_000_000)
    eval_end_us = int(split.eval_end_utc.timestamp() * 1_000_000)

    train_mask = (target_ts_us <= train_end_us) & (issue_ts_us <= train_end_us)
    eval_mask = (issue_ts_us >= eval_start_us) & (issue_ts_us <= eval_end_us)
    return train_mask, eval_mask
