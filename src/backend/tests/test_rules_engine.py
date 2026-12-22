"""Recommendation engine tests: rule file validation, facts, boundaries and explanations (FR-13, NFR-06, NFR-07)."""
import copy
from datetime import date, timedelta
from pathlib import Path

import pytest
import yaml

from app.kpi import Norm, Observation, summarise_kpi
from app.rules import (
    Fact,
    LoadEntry,
    RuleSetError,
    attendance_fact,
    evaluate,
    field_test_fact,
    load_rule_set,
    maturity_fact,
    parse_rule_set,
    weekly_load_fact,
    wellness_fact,
)

RULES_FILE = Path(__file__).resolve().parents[3] / "config" / "recommendation-rules.yaml"
RAW = yaml.safe_load(RULES_FILE.read_text(encoding="utf-8"))
RULES = load_rule_set(RULES_FILE)
MONDAY = date(2026, 11, 30)
EMPTY = Fact(value=None, n_observations=0, cohort="own history")


def run(**facts):
    """Evaluate the project rules; keyword K_SPR30 stands for KPI K-SPR30, other KPIs have no data."""
    by_kpi = {k.replace("_", "-"): f for k, f in facts.items()}
    return evaluate(RULES, lambda rule: by_kpi.get(rule.kpi, EMPTY))


def sprint_fact(z, n=4):
    norm = Norm(mean=4.8, sd=0.25, n=20, cohort="U14", source="cohort")
    obs = [Observation(date(2026, 9, 1) + timedelta(weeks=6 * i), 4.8 - z * 0.25) for i in range(n)]
    return field_test_fact(summarise_kpi("K-SPR30", obs, norm), "U14")


def week_of(monday, load, attended=True):
    return LoadEntry(monday + timedelta(days=1), attended, load)


# --- FR-13 acceptance criterion -------------------------------------------------
def test_speed_gap_produces_r01_with_rationale():
    [rec] = run(K_SPR30=sprint_fact(-1.3))
    assert rec.rule_id == "R-01"
    assert rec.rationale == "30 m sprint z-score -1.3 vs cohort U14 (threshold -1)."
    assert rec.inputs["kpi"] == "K-SPR30" and rec.inputs["z_score_cohort"] == -1.3
    assert rec.inputs["latest"] == 5.125 and rec.inputs["latest_date"] == "2027-01-05"
    assert rec.inputs["n_observations"] == 4 and rec.inputs["threshold"] == -1


def test_too_few_observations_produce_r09_instead():
    [rec] = run(K_SPR30=sprint_fact(-1.3, n=2))
    assert rec.rule_id == "R-09" and rec.inputs["kpi"] == "K-SPR30"
    assert rec.rationale == "Only 2 observations available; at least 3 are required."


def test_untested_kpi_is_reported_but_unused_monitoring_is_silent():
    untested = field_test_fact(summarise_kpi("K-AGI", [], None), "U14")
    assert [(r.rule_id, r.inputs["kpi"]) for r in run(K_AGI=untested)] == [("R-09", "K-AGI")]
    assert run() == []


def test_no_norm_gives_no_advice():
    obs = [Observation(date(2026, 9, d), 5.4) for d in (1, 2, 3)]
    assert run(K_SPR30=field_test_fact(summarise_kpi("K-SPR30", obs, None), "U14")) == []


@pytest.mark.parametrize(
    "kpi, value, expected",
    [
        ("K_SPR30", -1.0, ["R-01"]), ("K_SPR30", -0.9996, []),  # compared before rounding
        ("K_AGI", -1.0, ["R-02"]), ("K_CMJ", -1.0, ["R-03"]), ("K_END", -1.0, ["R-04"]),
        ("K_WLOAD", 1.5, []), ("K_WLOAD", 1.51, ["R-05"]),
        ("K_WELL", 1.0, []), ("K_WELL", 1.01, ["R-06"]),
        ("K_ATT", 70.0, []), ("K_ATT", 69.9, ["R-07"]),
        ("MATURITY", "circa_phv", ["R-08"]), ("MATURITY", "post_phv", []),
    ],
)
def test_threshold_boundaries(kpi, value, expected):
    assert [r.rule_id for r in run(**{kpi: Fact(value, 4, "U14")})] == expected


def test_every_recommendation_is_fully_explained():
    """NFR-06 / metric M7: rule id, inputs, threshold, cohort and rationale are always present."""
    firing = {"K_SPR30": -2.0, "K_AGI": -2.0, "K_CMJ": -2.0, "K_WLOAD": 2.0, "K_WELL": 2.0, "K_ATT": 10.0,
              "MATURITY": "circa_phv"}
    facts = {k: Fact(v, 5, "U14", {"latest_date": "2026-11-01"}) for k, v in firing.items()}
    recs = run(**facts, K_END=Fact(-2.0, 1, "U14"))
    assert [r.rule_id for r in recs] == ["R-01", "R-02", "R-03", "R-05", "R-06", "R-07", "R-08", "R-09"]
    for r in recs:
        assert r.text and r.rationale and "{" not in r.rationale
        assert {"kpi", "cohort", "threshold", "operator", "threshold_status", "n_observations"} <= r.inputs.keys()
        assert r.inputs["cohort"] and r.inputs["threshold"] is not None


# --- load, attendance, wellness, maturity ------------------------------------------
def test_load_spike_of_last_full_week_is_still_visible_on_monday():
    entries = [week_of(MONDAY - timedelta(weeks=i), 1000.0) for i in range(2, 6)]
    entries.append(week_of(MONDAY - timedelta(weeks=1), 1800.0))
    fact = weekly_load_fact(entries, as_of=MONDAY)
    assert fact.value == pytest.approx(1.8) and fact.n_observations == 4
    assert fact.inputs["week_start"] == "2026-11-23"
    [rec] = run(K_WLOAD=fact)
    assert rec.rationale == "Weekly load is 1.8 x the mean of the previous 4 weeks (threshold 1.5)."


def test_current_week_is_used_once_it_is_higher_and_future_is_ignored():
    entries = [week_of(MONDAY - timedelta(weeks=i), 1000.0) for i in range(1, 6)]
    entries += [LoadEntry(MONDAY, True, 1600.0), LoadEntry(MONDAY + timedelta(days=5), True, 9000.0)]
    fact = weekly_load_fact(entries, as_of=MONDAY + timedelta(days=2))
    assert fact.inputs["week_start"] == "2026-11-30" and fact.value == pytest.approx(1.6)


@pytest.mark.parametrize("gap", [None, LoadEntry(MONDAY - timedelta(weeks=2), True, None)])
def test_gaps_in_load_records_do_not_look_like_a_spike(gap):
    """A week without records, or with a missing RPE, is not an observation."""
    entries = [week_of(MONDAY - timedelta(weeks=i), 1000.0) for i in (3, 4, 5)]
    entries.append(week_of(MONDAY - timedelta(weeks=1), 1800.0))
    entries += [gap] if gap else []
    fact = weekly_load_fact(entries, as_of=MONDAY)
    assert fact.value is None and run(K_WLOAD=fact) == []


def test_missed_week_counts_as_zero_load():
    entries = [week_of(MONDAY - timedelta(weeks=i), 1000.0) for i in (3, 4, 5)]
    entries += [week_of(MONDAY - timedelta(weeks=2), None, attended=False), week_of(MONDAY - timedelta(weeks=1), 1500.0)]
    assert weekly_load_fact(entries, as_of=MONDAY).value == pytest.approx(2.0)


def test_attendance_uses_last_28_days():
    days = [(0, True), (7, False), (14, True), (27, False), (28, False)]
    fact = attendance_fact([LoadEntry(MONDAY - timedelta(days=d), a, None) for d, a in days], MONDAY)
    assert fact.value == 50.0 and fact.n_observations == 4
    assert [r.rationale for r in run(K_ATT=fact)] == ["Attendance 50% over 4 weeks (threshold 70%)."]
    assert attendance_fact([], MONDAY).value is None


def test_wellness_drop_on_two_entries():
    scores = [4.0, 4.25, 3.75, 4.0, 3.0, 2.75]
    entries = [(MONDAY - timedelta(days=5 - i), s) for i, s in enumerate(scores)]
    fact = wellness_fact(entries, MONDAY, consecutive=2, min_observations=4)
    [rec] = run(K_WELL=fact)
    assert rec.rule_id == "R-06" and rec.inputs["own_mean"] == 4.0
    assert [s["score"] for s in rec.inputs["latest_scores"]] == [3.0, 2.75]
    recovered = entries[:-1] + [(MONDAY, 4.0)]
    assert run(K_WELL=wellness_fact(recovered, MONDAY, 2, 4)) == []
    # Old entries do not trigger the rule months later.
    assert wellness_fact(entries, MONDAY + timedelta(days=60), 2, 4).n_observations == 0


def test_maturity_not_estimable_is_no_observation():
    assert maturity_fact("circa_phv", MONDAY).n_observations == 1
    assert maturity_fact("not_estimable", MONDAY).n_observations == 0
    assert maturity_fact(None, None).value is None


# --- rule file validation -------------------------------------------------------------
def broken(rule=0, **changes):
    data = copy.deepcopy(RAW)
    target = data["rules"][rule]
    for key, value in changes.items():
        (target["condition"] if key in ("metric", "operator", "value", "consecutive") else target)[key] = value
    return data


@pytest.mark.parametrize(
    "data, message",
    [
        (None, "rules"), ({"rules": []}, "rules"), ({"version": 1, "rules": ["x"]}, "mapping"),
        ({"version": 1, "rules": [{}]}, "no id"), (dict(RAW, version=""), "version"),
        (broken(metric="zscore"), "unknown metric"), (broken(operator="=<"), "unknown operator"),
        (broken(kpi="K-WELL"), "cannot be used"), (broken(value="low"), "number"),
        (broken(value=float("nan")), "number"), (broken(rule=7, value="phv"), "maturity"),
        (broken(min_observations=-1), "min_observations"), (broken(min_observations="3"), "min_observations"),
        (broken(rule=5, consecutive=0), "consecutive"), (broken(rationale="{valeu}"), "valeu"),
        (broken(rationale="{value"), "template"), (broken(recommendation=" "), "recommendation"),
        (broken(condition={"metric": "z_score_cohort"}), "condition"),
        (broken(rule=1, id="R-01"), "unique"), (dict(RAW, rules=RAW["rules"] + [dict(RAW["rules"][-1], id="R-10")]), "only one"),
    ],
)
def test_broken_rule_files_are_rejected(data, message):
    with pytest.raises(RuleSetError, match=message):
        parse_rule_set(data)


def test_unreadable_files(tmp_path):
    with pytest.raises(RuleSetError, match="cannot read"):
        load_rule_set(tmp_path / "missing.yaml")
    bad = tmp_path / "bad.yaml"
    bad.write_text("rules: [", encoding="utf-8")
    with pytest.raises(RuleSetError, match="not valid YAML"):
        load_rule_set(bad)
