"""Facts: what the rules are evaluated on, computed from a player's records by the KPI engine.

Every fact carries the inputs shown to the coach (values, dates, cohort), so a
recommendation can always be traced back to the data behind it (NFR-06).
"""
from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from datetime import date, timedelta

from app.kpi import KpiResult, MaturityBand, attendance_percent, load_ratio, weekly_loads, wellness_drop
from app.kpi.load import week_start

#: Cohort label of rules that compare the player with their own history.
OWN_HISTORY = "own history"
WINDOW_DAYS = 28
PREVIOUS_WEEKS = 4


@dataclass(frozen=True)
class Fact:
    value: float | str | None  # None = cannot be computed
    n_observations: int
    cohort: str
    inputs: dict = field(default_factory=dict)
    #: Report "insufficient data" even when nothing was recorded at all. True for the
    #: test battery; optional monitoring data stay silent until someone records them.
    expected: bool = False


@dataclass(frozen=True)
class LoadEntry:
    """One player's line in a training session."""

    on_date: date
    attended: bool
    load_au: float | None  # None when absent or when the RPE was not recorded


def field_test_fact(result: KpiResult, age_group: str) -> Fact:
    """z-score of the latest test result against the cohort norm (R-01..R-04)."""
    return Fact(
        value=result.z_score_cohort,
        n_observations=result.n_observations,
        cohort=result.cohort or age_group,
        inputs={
            "latest": result.latest,
            "latest_date": result.latest_date.isoformat() if result.latest_date else None,
            "z_score_cohort": result.z_score_cohort,
            "norm_source": result.norm_source,
            "outlier": result.outlier,
        },
        expected=True,
    )


def weekly_load_fact(entries: Iterable[LoadEntry], as_of: date) -> Fact:
    """Weekly load against the mean of the previous 4 weeks (R-05).

    Looks at the current week and the last full week and reports the higher ratio:
    the current week is usually incomplete, and last week's spike still matters when
    the coming week is planned. An observation is a previous week with session records
    in which no attended session lacks an RPE; a gap in the records would otherwise
    lower the baseline and look like a spike.
    """
    past = [e for e in entries if e.on_date <= as_of]
    weekly = weekly_loads((e.on_date, e.load_au or 0.0) for e in past)
    incomplete = {week_start(e.on_date) for e in past if e.attended and e.load_au is None}
    this_week = week_start(as_of)

    best: Fact | None = None
    for week in (this_week, this_week - timedelta(weeks=1)):
        previous = [week - timedelta(weeks=i) for i in range(1, PREVIOUS_WEEKS + 1)]
        observed = [w for w in previous if w in weekly and w not in incomplete]
        ratio = load_ratio(weekly, week, PREVIOUS_WEEKS) if len(observed) == PREVIOUS_WEEKS else None
        fact = Fact(
            value=ratio,
            n_observations=len(observed),
            cohort=OWN_HISTORY,
            inputs={
                "week_start": week.isoformat(),
                "week_load_au": weekly.get(week, 0.0),
                "previous_weeks_load_au": {w.isoformat(): weekly.get(w) for w in reversed(previous)},
                "ratio_vs_prev_4_weeks": ratio,
            },
        )
        if best is None or _rank(fact) > _rank(best):
            best = fact
    assert best is not None
    return best


def _rank(fact: Fact) -> tuple[float, int]:
    return (-1.0 if fact.value is None else float(fact.value), fact.n_observations)


def attendance_fact(entries: Iterable[LoadEntry], as_of: date) -> Fact:
    """Attended / planned sessions over the last 4 weeks (R-07)."""
    since = as_of - timedelta(days=WINDOW_DAYS - 1)
    window = sorted((e for e in entries if since <= e.on_date <= as_of), key=lambda e: e.on_date)
    percent = attendance_percent(((e.on_date, e.attended) for e in window), as_of, WINDOW_DAYS)
    return Fact(
        value=percent,
        n_observations=len(window),
        cohort=OWN_HISTORY,
        inputs={
            "first_session": window[0].on_date.isoformat() if window else None,
            "last_session": window[-1].on_date.isoformat() if window else None,
            "attended": sum(e.attended for e in window),
            "planned": len(window),
            "attendance_percent": percent,
        },
    )


def wellness_fact(
    entries: Sequence[tuple[date, float]], as_of: date, consecutive: int, min_observations: int
) -> Fact:
    """How far the latest entries are below the player's own 4-week mean, in SD (R-06)."""
    since = as_of - timedelta(days=WINDOW_DAYS - 1)
    window = sorted(e for e in entries if since <= e[0] <= as_of)
    # At least two baseline entries are needed for a standard deviation.
    drop = wellness_drop(window, consecutive, WINDOW_DAYS, max(2, min_observations - consecutive))
    return Fact(
        value=drop.sd_below if drop else None,
        n_observations=len(window),
        cohort=OWN_HISTORY,
        inputs={
            "latest_date": window[-1][0].isoformat() if window else None,
            "latest_scores": [{"date": d.isoformat(), "score": s} for d, s in window[-consecutive:]],
            "own_mean": drop.baseline_mean if drop else None,
            "own_sd": drop.baseline_sd if drop else None,
            "sd_below_own_mean": drop.sd_below if drop else None,
        },
    )


def maturity_fact(band: str | None, measured_on: date | None) -> Fact:
    """Latest maturity band (R-08); "not estimable" counts as no observation."""
    known = band is not None and band != MaturityBand.NOT_ESTIMABLE.value
    return Fact(
        value=band if known else None,
        n_observations=int(known),
        cohort=OWN_HISTORY,
        inputs={"maturity_band": band, "latest_date": measured_on.isoformat() if measured_on else None},
    )
