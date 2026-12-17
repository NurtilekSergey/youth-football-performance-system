"""Unit tests for the pure KPI engine (NFR-07)."""
from datetime import date, timedelta

import pytest

from app.kpi import (
    MaturityBand,
    Norm,
    Observation,
    age_group,
    attendance_percent,
    chronological_age,
    cohort_norm,
    get_kpi,
    is_outlier,
    is_plausible,
    load_ratio,
    maturity_band,
    percentile,
    relative_age_quartile,
    select_norm,
    session_load,
    summarise_kpi,
    trend,
    weekly_loads,
    wellness_drop,
    wellness_score,
    z_score,
)
from app.kpi.normalisation import mean, sample_sd

NORM = Norm(mean=5.0, sd=0.2, n=20, cohort="U14", source="reference")


# --- catalogue -------------------------------------------------------------
def test_unknown_kpi_is_rejected():
    with pytest.raises(ValueError):
        get_kpi("K-NOPE")


@pytest.mark.parametrize(
    "kpi_id,value,ok",
    [("K-SPR30", 4.8, True), ("K-SPR30", 2.0, False), ("K-SPR30", 9.0, False), ("K-CMJ", 35, True), ("K-CMJ", 120, False)],
)
def test_plausible_ranges(kpi_id, value, ok):
    assert is_plausible(kpi_id, value) is ok


def test_kpi_without_range_is_always_plausible():
    assert is_plausible("K-WLOAD", 99.0)


# --- normalisation -----------------------------------------------------------
def test_mean_and_sd_basic():
    assert mean([1, 2, 3, 4]) == 2.5
    assert sample_sd([2, 4, 4, 4, 5, 5, 7, 9]) == pytest.approx(2.13809, abs=1e-5)
    with pytest.raises(ValueError):
        mean([])
    with pytest.raises(ValueError):
        sample_sd([1.0])


def test_z_sign_lower_is_better():
    # A slower sprint (higher time) is worse -> negative z.
    assert z_score("K-SPR30", 5.26, NORM) == pytest.approx(-1.3)
    assert z_score("K-SPR30", 4.80, NORM) == pytest.approx(1.0)


def test_z_sign_higher_is_better():
    norm = Norm(mean=30.0, sd=4.0, n=20, cohort="U14", source="reference")
    assert z_score("K-CMJ", 34.0, norm) == pytest.approx(1.0)


def test_z_score_rejects_zero_sd():
    with pytest.raises(ValueError):
        z_score("K-CMJ", 30.0, Norm(mean=30.0, sd=0.0, n=20, cohort="U14", source="cohort"))


def test_percentile_of_known_z():
    assert percentile(0) == pytest.approx(50.0)
    assert percentile(1) == pytest.approx(84.13, abs=0.01)
    assert percentile(-1.3) == pytest.approx(9.68, abs=0.01)


def test_cohort_norm_requires_minimum_size_and_variation():
    assert cohort_norm([5.0] * 14 + [5.1], cohort="U14", min_size=16) is None
    assert cohort_norm([5.0] * 20, cohort="U14") is None  # zero variation
    norm = cohort_norm([4.8, 5.0, 5.2] * 5, cohort="U14")
    assert norm is not None and norm.n == 15 and norm.source == "cohort"


def test_outlier_flag():
    assert is_outlier(3.2) and is_outlier(-3.5)
    assert not is_outlier(2.9)


def test_select_norm_order():
    ref_band = Norm(5.1, 0.2, 30, "U14/circa_phv", "reference")
    ref_age = Norm(5.0, 0.2, 30, "U14", "reference")
    refs = {("K-SPR30", "U14", "circa_phv"): ref_band, ("K-SPR30", "U14", None): ref_age}
    assert select_norm("K-SPR30", "U14", "circa_phv", refs) is ref_band
    assert select_norm("K-SPR30", "U14", "post_phv", refs) is ref_age
    assert select_norm("K-SPR30", "U14", None, refs) is ref_age
    cohort = select_norm("K-SPR30", "U15", None, refs, [4.8, 5.0, 5.2] * 5)
    assert cohort is not None and cohort.source == "cohort" and cohort.cohort == "U15"
    assert select_norm("K-SPR30", "U15", None, refs, [5.0, 5.1]) is None


# --- context -------------------------------------------------------------------
def test_age_group_and_age():
    assert age_group(date(2012, 6, 1), 2026) == "U14"
    with pytest.raises(ValueError):
        age_group(date(2027, 1, 1), 2026)
    assert chronological_age(date(2012, 1, 1), date(2026, 1, 1)) == pytest.approx(14.0, abs=0.01)
    with pytest.raises(ValueError):
        chronological_age(date(2012, 1, 1), date(2011, 1, 1))


@pytest.mark.parametrize("month,quartile", [(1, 1), (3, 1), (4, 2), (7, 3), (12, 4)])
def test_relative_age_quartile(month, quartile):
    assert relative_age_quartile(date(2012, month, 15)) == quartile


def test_relative_age_quartile_custom_cutoff():
    assert relative_age_quartile(date(2012, 9, 1), cutoff_month=9) == 1
    assert relative_age_quartile(date(2012, 8, 1), cutoff_month=9) == 4
    with pytest.raises(ValueError):
        relative_age_quartile(date(2012, 8, 1), cutoff_month=13)


@pytest.mark.parametrize(
    "pah,band",
    [(None, MaturityBand.NOT_ESTIMABLE), (120, MaturityBand.NOT_ESTIMABLE), (85, MaturityBand.PRE_PHV),
     (88, MaturityBand.CIRCA_PHV), (94.9, MaturityBand.CIRCA_PHV), (95, MaturityBand.POST_PHV)],
)
def test_maturity_band(pah, band):
    assert maturity_band(pah) is band


# --- load, attendance, wellness ------------------------------------------------
def test_session_load():
    assert session_load(6, 75) == 450.0
    for rpe, dur in ((11, 60), (-1, 60), (5, 0)):
        with pytest.raises(ValueError):
            session_load(rpe, dur)


def test_weekly_loads_and_ratio():
    monday = date(2026, 11, 2)
    entries = []
    for week, load in enumerate([400, 400, 400, 400, 1000]):
        entries.append((monday + timedelta(weeks=week), load / 2))
        entries.append((monday + timedelta(weeks=week, days=2), load / 2))
    weekly = weekly_loads(entries)
    assert list(weekly.values()) == [400, 400, 400, 400, 1000]
    assert load_ratio(weekly, monday + timedelta(weeks=4, days=3)) == pytest.approx(2.5)


def test_load_ratio_missing_weeks_count_as_zero_and_empty_baseline():
    monday = date(2026, 11, 2)
    weekly = {monday: 800.0, monday + timedelta(weeks=4): 400.0}
    assert load_ratio(weekly, monday + timedelta(weeks=4)) == pytest.approx(2.0)
    assert load_ratio({monday: 500.0}, monday) is None


def test_attendance_percent():
    until = date(2026, 11, 30)
    records = [(until - timedelta(days=i * 3), i % 4 != 0) for i in range(12)]  # 3 missed of 10 in window
    assert attendance_percent(records, until) == pytest.approx(70.0)
    assert attendance_percent([], until) is None


def test_wellness_score():
    assert wellness_score(4, 3, 5, 4) == 4.0
    with pytest.raises(ValueError):
        wellness_score(0, 3, 5, 4)


def test_wellness_drop_detects_two_low_entries():
    start = date(2026, 11, 1)
    baseline = [4.0, 4.5, 4.0, 3.5, 4.0, 4.5, 4.0, 3.5]
    entries = [(start + timedelta(days=2 * i), v) for i, v in enumerate(baseline)]
    entries += [(start + timedelta(days=17), 2.5), (start + timedelta(days=18), 2.75)]
    drop = wellness_drop(entries)
    assert drop is not None
    m, sd = mean(baseline), sample_sd(baseline)
    assert drop.sd_below == pytest.approx((m - 2.75) / sd)
    assert drop.sd_below > 1


def test_wellness_drop_needs_baseline_and_variation():
    d = date(2026, 11, 1)
    assert wellness_drop([(d, 4.0), (d + timedelta(days=1), 3.0)]) is None
    flat = [(d + timedelta(days=i), 4.0) for i in range(5)] + [(d + timedelta(days=6), 2.0), (d + timedelta(days=7), 2.0)]
    assert wellness_drop(flat) is None
    old = [(d + timedelta(days=i), v) for i, v in enumerate([4.0, 3.0, 5.0])]
    late = [(d + timedelta(days=60), 2.0), (d + timedelta(days=61), 2.0)]
    assert wellness_drop(old + late) is None  # baseline older than 28 days


# --- engine ----------------------------------------------------------------
def _obs(*values):
    start = date(2026, 9, 1)
    return [Observation(start + timedelta(weeks=6 * i), v) for i, v in enumerate(values)]


def test_summarise_kpi_with_norm_and_trend():
    result = summarise_kpi("K-SPR30", _obs(5.10, 5.30, 5.26), NORM)
    assert result.latest == 5.26
    assert result.n_observations == 3
    assert result.z_score_cohort == pytest.approx(-1.3)
    assert result.percentile == pytest.approx(9.68, abs=0.01)
    assert result.cohort == "U14" and result.norm_source == "reference"
    assert not result.insufficient_data and not result.outlier
    assert result.trend.change_from_first == pytest.approx(0.16)
    assert result.trend.improved is True  # 5.30 -> 5.26 s is faster
    data = result.to_dict()
    assert data["latest_date"] == "2026-11-24"


def test_summarise_kpi_insufficient_data_and_no_norm():
    result = summarise_kpi("K-CMJ", _obs(30.0, 28.0), None)
    assert result.insufficient_data  # rule R-09: fewer than 3 observations
    assert result.z_score_cohort is None and result.percentile is None
    assert result.trend.improved is False


def test_summarise_kpi_empty_and_outlier():
    empty = summarise_kpi("K-CMJ", [], NORM)
    assert empty.latest is None and empty.trend is None and empty.to_dict()["latest_date"] is None
    outlier = summarise_kpi("K-SPR30", _obs(5.0, 5.0, 5.8), NORM)
    assert outlier.outlier


def test_trend_order_and_monitor_direction():
    shuffled = list(reversed(_obs(30.0, 32.0, 35.0)))
    t = trend("K-CMJ", shuffled)
    assert t.first == 30.0 and t.previous == 32.0 and t.improved is True
    assert trend("K-SRPE", _obs(300.0, 400.0)).improved is None
    assert trend("K-CMJ", _obs(30.0, 30.0)).improved is None
    assert trend("K-CMJ", _obs(30.0)).previous is None
