"""Load, attendance and wellness KPIs: K-SRPE, K-WLOAD, K-ATT, K-WELL (FR-06, FR-07)."""
from __future__ import annotations

import math
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Iterable, Sequence

from .normalisation import mean, sample_sd

WELLNESS_ITEMS = ("sleep", "fatigue", "mood", "soreness")


def session_load(rpe: int, duration_min: int) -> float:
    """K-SRPE: session RPE (CR-10, 0..10) x duration in minutes, in AU."""
    if not 0 <= rpe <= 10:
        raise ValueError("RPE must be between 0 and 10")
    if duration_min <= 0:
        raise ValueError("duration must be positive")
    return float(rpe * duration_min)


def week_start(d: date) -> date:
    """Monday of the ISO week containing d."""
    return d - timedelta(days=d.weekday())


def weekly_loads(entries: Iterable[tuple[date, float]]) -> dict[date, float]:
    """Sum session loads per week (key = Monday of the week)."""
    totals: dict[date, float] = defaultdict(float)
    for d, load in entries:
        totals[week_start(d)] += load
    return dict(sorted(totals.items()))


def load_ratio(weekly: dict[date, float], week: date, previous_weeks: int = 4) -> float | None:
    """K-WLOAD ratio: load of `week` / mean load of the previous N weeks.

    Weeks without sessions count as 0. Returns None if the previous weeks
    have no load at all (ratio undefined).
    """
    start = week_start(week)
    current = weekly.get(start, 0.0)
    prev = [weekly.get(start - timedelta(weeks=i), 0.0) for i in range(1, previous_weeks + 1)]
    baseline = mean(prev)
    if baseline == 0:
        return None
    return current / baseline


def attendance_percent(records: Iterable[tuple[date, bool]], until: date, days: int = 28) -> float | None:
    """K-ATT: attended / planned sessions over the last `days` days, in %."""
    since = until - timedelta(days=days - 1)
    window = [attended for d, attended in records if since <= d <= until]
    if not window:
        return None
    return 100.0 * sum(window) / len(window)


def wellness_score(sleep: int, fatigue: int, mood: int, soreness: int) -> float:
    """K-WELL: mean of the four items on a 1-5 scale (5 = best)."""
    items = (sleep, fatigue, mood, soreness)
    if any(not 1 <= v <= 5 for v in items):
        raise ValueError("wellness items must be between 1 and 5")
    return sum(items) / 4.0


@dataclass(frozen=True)
class WellnessDrop:
    sd_below: float  # smallest drop (in SD) over the consecutive entries
    baseline_mean: float
    baseline_sd: float
    consecutive: int


def wellness_drop(
    entries: Sequence[tuple[date, float]],
    consecutive: int = 2,
    baseline_days: int = 28,
    min_baseline: int = 3,
) -> WellnessDrop | None:
    """How far the latest `consecutive` entries are below the player's own mean.

    Baseline = the player's entries in the `baseline_days` before the first of the
    latest entries. Used by rule R-06. Returns None when the baseline is too short
    or has no variation.
    """
    ordered = sorted(entries)
    if len(ordered) < consecutive + min_baseline:
        return None
    latest = ordered[-consecutive:]
    first_day = latest[0][0]
    baseline = [v for d, v in ordered[:-consecutive] if first_day - timedelta(days=baseline_days) <= d < first_day]
    if len(baseline) < max(min_baseline, 2):
        return None
    m, sd = mean(baseline), sample_sd(baseline)
    if sd == 0 or math.isnan(sd):
        return None
    drops = [(m - v) / sd for _, v in latest]
    return WellnessDrop(sd_below=min(drops), baseline_mean=m, baseline_sd=sd, consecutive=consecutive)
