"""Generates, stores and re-reads recommendations (FR-13): glue between the database and app.rules."""
from datetime import date, timedelta
from functools import lru_cache
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.kpi import MaturityBand, wellness_score
from app.models import Anthropometry, Player, Recommendation, SessionEntry, TrainingSession, Wellness
from app.models import RuleSet as StoredRuleSet
from app.rules import (
    Fact,
    GeneratedRecommendation,
    LoadEntry,
    Rule,
    RuleSet,
    RuleSetError,
    attendance_fact,
    evaluate,
    field_test_fact,
    load_rule_set,
    maturity_fact,
    weekly_load_fact,
    wellness_fact,
)
from app.rules.rule_set import ATTENDANCE, LOAD_RATIO, MATURITY_BAND, OBSERVATIONS, WELLNESS_DROP, Z_SCORE
from app.services.kpis import field_test_results

#: Inputs that identify the player's own data behind a recommendation. While they stay the
#: same, a decision the coach already made remains valid, even if the cohort norm moved a little.
EVIDENCE = {
    Z_SCORE: ("latest", "latest_date", "n_observations"),
    LOAD_RATIO: ("week_start",),
    ATTENDANCE: ("last_session",),
    WELLNESS_DROP: ("latest_date",),
    MATURITY_BAND: ("maturity_band", "latest_date"),
    OBSERVATIONS: ("n_observations",),
}

#: Current week + the 5 weeks before it: enough for the ratio of the last full week.
HISTORY_DAYS = 7 * 6


@lru_cache
def get_rule_set(path: Path) -> RuleSet:
    """The active rule set; restart the API after editing the file."""
    return load_rule_set(path)


def store_rule_set(db: Session, rule_set: RuleSet) -> StoredRuleSet:
    """Database copy of this rules version, so that old recommendations stay traceable (FR-15)."""
    stmt = select(StoredRuleSet).where(StoredRuleSet.version == rule_set.version)
    stored = db.scalar(stmt)
    if stored is None:
        try:
            with db.begin_nested():
                stored = StoredRuleSet(version=rule_set.version, status=rule_set.status, rules=rule_set.raw)
                db.add(stored)
        except IntegrityError:  # another request stored it at the same moment
            stored = db.scalars(stmt).one()
    if stored.rules != rule_set.raw:
        raise RuleSetError(f"rules changed but the version is still {rule_set.version}: increase 'version'")
    return stored


def _facts(db: Session, player: Player, as_of: date):
    """Load the player's records once and return the fact each rule asks for."""
    measurement = db.execute(
        select(Anthropometry.maturity_band, Anthropometry.measured_on)
        .where(Anthropometry.player_id == player.id, Anthropometry.measured_on <= as_of)
        .order_by(Anthropometry.measured_on.desc())
        .limit(1)
    ).first()
    band, measured_on = measurement or (None, None)
    tests = {r.kpi_id: r for r in field_test_results(db, player, band or MaturityBand.NOT_ESTIMABLE.value)}
    since = as_of - timedelta(days=HISTORY_DAYS)
    sessions = [
        LoadEntry(*row)
        for row in db.execute(
            select(TrainingSession.held_on, SessionEntry.attended, SessionEntry.load_au)
            .join(TrainingSession, TrainingSession.id == SessionEntry.session_id)
            .where(SessionEntry.player_id == player.id, TrainingSession.held_on >= since)
        )
    ]
    wellness = [
        (w.on_date, wellness_score(w.sleep, w.fatigue, w.mood, w.soreness))
        for w in db.scalars(select(Wellness).where(Wellness.player_id == player.id, Wellness.on_date >= since))
    ]

    def fact_for(rule: Rule) -> Fact:
        if rule.metric == Z_SCORE:
            return field_test_fact(tests[rule.kpi], player.team.age_group)
        if rule.metric == LOAD_RATIO:
            return weekly_load_fact(sessions, as_of)
        if rule.metric == ATTENDANCE:
            return attendance_fact(sessions, as_of)
        if rule.metric == WELLNESS_DROP:
            return wellness_fact(wellness, as_of, rule.consecutive, rule.min_observations)
        return maturity_fact(band, measured_on)

    return fact_for


def _find_stored(stored: list[Recommendation], new: GeneratedRecommendation) -> Recommendation | None:
    """The stored recommendation that already covers `new`, if any (`stored` is newest first)."""
    keys = ("kpi", *EVIDENCE[new.inputs["metric"]])
    same_evidence = [
        r for r in stored if r.rule_id == new.rule_id and all(r.inputs.get(k) == new.inputs[k] for k in keys)
    ]
    decided = next((r for r in same_evidence if r.decision is not None), None)
    return decided or next((r for r in same_evidence if r.inputs == new.inputs), None)


def player_recommendations(db: Session, player: Player, as_of: date | None = None) -> list[Recommendation]:
    """Current recommendations of a player.

    Rows are never changed after they are stored, so a decision always refers to exactly
    what the coach saw. Repeated reads return the same rows instead of adding copies.
    """
    rule_set = get_rule_set(get_settings().rules_file)
    # Serialise parallel reads for one player (PostgreSQL), otherwise both would insert.
    db.execute(select(Player.id).where(Player.id == player.id).with_for_update())
    stored_rules = store_rule_set(db, rule_set)
    generated = evaluate(rule_set, _facts(db, player, as_of or date.today()))
    stored = list(
        db.scalars(
            select(Recommendation)
            .where(Recommendation.player_id == player.id, Recommendation.rule_set_id == stored_rules.id)
            .order_by(Recommendation.created_at.desc())
        )
    )
    current = []
    for new in generated:
        row = _find_stored(stored, new)
        if row is None:
            row = Recommendation(
                player_id=player.id,
                rule_set=stored_rules,
                rule_id=new.rule_id,
                text=new.text,
                rationale=new.rationale,
                inputs=new.inputs,
                decision=None,
            )
            db.add(row)
        current.append(row)
    db.commit()
    return current
