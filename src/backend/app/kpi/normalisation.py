"""Cohort norms, z-scores and percentiles (KPI catalogue, section 3; FR-10, FR-17).

Sign convention: a positive z-score always means *better than the cohort*,
so for "lower is better" KPIs (sprint, agility) the sign is flipped.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Iterable, Sequence

from .catalogue import Direction, get_kpi

#: Minimum cohort size for z-scores (placeholder from the KPI catalogue).
MIN_COHORT_SIZE = 15
#: |z| above this value is flagged as an outlier, never silently dropped (FR-17).
OUTLIER_Z = 3.0


@dataclass(frozen=True)
class Norm:
    """Mean and standard deviation of a KPI for one cohort."""

    mean: float
    sd: float
    n: int
    cohort: str  # e.g. "U14" or "U14/circa_phv"
    source: str  # "reference" (published table) or "cohort" (academy's own data)


def mean(values: Sequence[float]) -> float:
    if not values:
        raise ValueError("mean of empty sequence")
    return math.fsum(values) / len(values)


def sample_sd(values: Sequence[float]) -> float:
    """Sample standard deviation (n - 1 in the denominator)."""
    n = len(values)
    if n < 2:
        raise ValueError("standard deviation needs at least 2 values")
    m = mean(values)
    return math.sqrt(math.fsum((v - m) ** 2 for v in values) / (n - 1))


def cohort_norm(values: Iterable[float], cohort: str, min_size: int = MIN_COHORT_SIZE) -> Norm | None:
    """Build a norm from the academy's own cohort, or None if the cohort is too small."""
    vals = list(values)
    if len(vals) < max(min_size, 2):
        return None
    sd = sample_sd(vals)
    if sd == 0:
        return None
    return Norm(mean=mean(vals), sd=sd, n=len(vals), cohort=cohort, source="cohort")


def z_score(kpi_id: str, value: float, norm: Norm) -> float:
    """z-score of a value against a norm, signed so that positive = better."""
    if norm.sd <= 0:
        raise ValueError("norm standard deviation must be positive")
    z = (value - norm.mean) / norm.sd
    if get_kpi(kpi_id).direction is Direction.LOWER:
        z = -z
    return z


def percentile(z: float) -> float:
    """Percentile (0-100) of a z-score under the normal distribution."""
    return 50.0 * (1.0 + math.erf(z / math.sqrt(2.0)))


def is_outlier(z: float, limit: float = OUTLIER_Z) -> bool:
    return abs(z) > limit
