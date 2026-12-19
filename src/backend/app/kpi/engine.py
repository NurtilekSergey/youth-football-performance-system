"""KPI engine: per-player summary of field-test KPIs (FR-10, FR-11, FR-17).

Pure functions with no web or database dependencies, so they can be unit-tested
against a hand-calculated reference dataset (NFR-07, metric M8).
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import date
from typing import Iterable, Mapping, Sequence

from .catalogue import Direction, get_kpi
from .normalisation import Norm, cohort_norm, is_outlier, percentile, z_score

#: Fewer observations than this -> "insufficient data" (rule R-09).
MIN_OBSERVATIONS = 3


@dataclass(frozen=True)
class Observation:
    on_date: date
    value: float


@dataclass(frozen=True)
class Trend:
    first: float
    previous: float | None
    change_from_first: float
    change_from_previous: float | None
    improved: bool | None  # vs previous; None when no direction or no previous value


@dataclass(frozen=True)
class KpiResult:
    kpi_id: str
    latest: float | None
    latest_date: date | None
    n_observations: int
    z_score_cohort: float | None
    percentile: float | None
    cohort: str | None
    norm_source: str | None
    outlier: bool
    insufficient_data: bool
    trend: Trend | None

    def to_dict(self) -> dict:
        data = asdict(self)
        if self.latest_date is not None:
            data["latest_date"] = self.latest_date.isoformat()
        return data


def trend(kpi_id: str, observations: Sequence[Observation]) -> Trend | None:
    """Change over time of a player's own values (FR-10 c)."""
    if not observations:
        return None
    ordered = sorted(observations, key=lambda o: o.on_date)
    first, latest = ordered[0].value, ordered[-1].value
    prev = ordered[-2].value if len(ordered) > 1 else None
    change_prev = None if prev is None else latest - prev
    direction = get_kpi(kpi_id).direction
    improved: bool | None = None
    if change_prev is not None and direction is not Direction.MONITOR and change_prev != 0:
        improved = (change_prev > 0) == (direction is Direction.HIGHER)
    return Trend(
        first=first,
        previous=prev,
        change_from_first=latest - first,
        change_from_previous=change_prev,
        improved=improved,
    )


def summarise_kpi(
    kpi_id: str,
    observations: Sequence[Observation],
    norm: Norm | None,
    min_observations: int = MIN_OBSERVATIONS,
) -> KpiResult:
    """Raw latest value, z-score/percentile vs the norm and trend for one KPI."""
    get_kpi(kpi_id)  # validates the id
    ordered = sorted(observations, key=lambda o: o.on_date)
    latest = ordered[-1] if ordered else None
    z = pct = None
    if latest is not None and norm is not None:
        z = z_score(kpi_id, latest.value, norm)
        pct = percentile(z)
    return KpiResult(
        kpi_id=kpi_id,
        latest=latest.value if latest else None,
        latest_date=latest.on_date if latest else None,
        n_observations=len(ordered),
        z_score_cohort=z,
        percentile=pct,
        cohort=norm.cohort if norm else None,
        norm_source=norm.source if norm else None,
        outlier=z is not None and is_outlier(z),
        insufficient_data=len(ordered) < min_observations,
        trend=trend(kpi_id, ordered),
    )


def select_norm(
    kpi_id: str,
    age_group: str,
    maturity: str | None,
    reference_norms: Mapping[tuple[str, str, str | None], Norm],
    cohort_values: Iterable[float] = (),
) -> Norm | None:
    """Pick the norm in the documented order (KPI catalogue, section 3).

    1. published reference values for age group + maturity band, then age group only;
    2. the academy's own cohort (if it has at least MIN_COHORT_SIZE values).
    """
    if maturity is not None and (kpi_id, age_group, maturity) in reference_norms:
        return reference_norms[(kpi_id, age_group, maturity)]
    if (kpi_id, age_group, None) in reference_norms:
        return reference_norms[(kpi_id, age_group, None)]
    return cohort_norm(cohort_values, cohort=age_group)
