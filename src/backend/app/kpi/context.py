"""Context variables needed to interpret every KPI (KPI catalogue, section 1)."""
from __future__ import annotations

from datetime import date
from enum import Enum


class MaturityBand(str, Enum):
    PRE_PHV = "pre_phv"
    CIRCA_PHV = "circa_phv"
    POST_PHV = "post_phv"
    NOT_ESTIMABLE = "not_estimable"


#: Band limits in % of predicted adult height. PLACEHOLDER values commonly used in
#: bio-banding studies; the final method is an open question for DIP-23.
PAH_CIRCA_FROM = 88.0
PAH_POST_FROM = 95.0


def chronological_age(birth_date: date, on_date: date) -> float:
    """Age in years (with decimals) at a given date."""
    if on_date < birth_date:
        raise ValueError("date is before birth date")
    return (on_date - birth_date).days / 365.25


def age_group(birth_date: date, season_year: int) -> str:
    """Season age category, e.g. a player born in 2012 is U14 in season 2026.

    Uses the common calendar-year rule (season year minus birth year).
    """
    years = season_year - birth_date.year
    if years <= 0:
        raise ValueError("season year must be after the birth year")
    return f"U{years}"


def relative_age_quartile(birth_date: date, cutoff_month: int = 1) -> int:
    """Birth quartile within the selection year (1 = born just after the cut-off)."""
    if not 1 <= cutoff_month <= 12:
        raise ValueError("cutoff_month must be 1..12")
    months_after_cutoff = (birth_date.month - cutoff_month) % 12
    return months_after_cutoff // 3 + 1


def maturity_band(percent_predicted_adult_height: float | None) -> MaturityBand:
    """Maturity band from % of predicted adult height (FR-04)."""
    pah = percent_predicted_adult_height
    if pah is None or not 50.0 <= pah <= 100.0:
        return MaturityBand.NOT_ESTIMABLE
    if pah < PAH_CIRCA_FROM:
        return MaturityBand.PRE_PHV
    if pah < PAH_POST_FROM:
        return MaturityBand.CIRCA_PHV
    return MaturityBand.POST_PHV
