"""API tests for recommendations (FR-13, NFR-06) and coach decisions (FR-14)."""
import uuid
from datetime import date, timedelta

import pytest
import yaml

from app.core.config import get_settings
from app.models import (
    Anthropometry, Decision, Player, Recommendation, RuleSet, SessionEntry, TestResult, TrainingSession, User, Wellness,
)
from app.services import recommendations as service

API = "/api/v1"
TODAY = date.today()


@pytest.fixture()
def squad(world, db_session):
    """16 players of team X with 3 sprint tests each; the last one is clearly the slowest."""
    players = []
    for i in range(16):
        p = Player(team=world["team_x"], pseudonym=f"P-{i:03d}", birth_date=date(2012, 3, 1), consent=True)
        for weeks in (14, 8, 2):
            p.test_results.append(
                TestResult(kpi_id="K-SPR30", value=5.6 if i == 15 else 4.6 + i * 0.04, tested_on=TODAY - timedelta(weeks=weeks))
            )
        players.append(p)
    db_session.add_all(players)
    db_session.commit()
    return players


def get(client, player, headers):
    resp = client.get(f"{API}/players/{player.id}/recommendations", headers=headers)
    assert resp.status_code == 200, resp.text
    return resp.json()


def by_rule(recs, rule_id):
    return next(r for r in recs if r["rule_id"] == rule_id)


def test_slow_player_gets_r01_and_untested_kpis_get_r09(client, world, squad):
    recs = get(client, squad[-1], world["coach_x"])
    assert [(r["rule_id"], r["inputs"]["kpi"]) for r in recs] == [
        ("R-01", "K-SPR30"), ("R-09", "K-AGI"), ("R-09", "K-CMJ"), ("R-09", "K-END"),
    ]
    r01 = recs[0]
    assert r01["rule_set_version"] == "0.1" and r01["decision"] is None
    assert r01["inputs"]["z_score_cohort"] < -1 and "vs cohort U14 (threshold -1)" in r01["rationale"]
    assert "R-01" not in [r["rule_id"] for r in get(client, squad[0], world["coach_x"])]


def test_all_data_sources_reach_the_rules(client, world, squad, db_session):
    p = squad[0]
    monday = TODAY - timedelta(days=TODAY.weekday())
    db_session.add(Anthropometry(player_id=p.id, measured_on=TODAY, height_cm=160, weight_kg=48, maturity_band="circa_phv"))
    # Weeks 5..2 ago: 400 AU each; last week: 900 AU. Extra missed sessions lower the attendance.
    for week, load in [(5, 400), (4, 400), (3, 400), (2, 400), (1, 900)]:
        for day, attended in ((0, True), (1, False)):
            s = TrainingSession(team_id=p.team_id, held_on=monday - timedelta(weeks=week) + timedelta(days=day), duration_min=60)
            s.entries.append(SessionEntry(player_id=p.id, attended=attended, load_au=load if attended else None))
            db_session.add(s)
    for days_ago, item in [(6, 4), (5, 5), (4, 4), (3, 5), (1, 2), (0, 2)]:
        db_session.add(Wellness(player_id=p.id, on_date=TODAY - timedelta(days=days_ago), sleep=item, fatigue=item, mood=item, soreness=item))
    db_session.commit()
    recs = get(client, p, world["coach_x"])
    assert [r["rule_id"] for r in recs if r["rule_id"] != "R-09"] == ["R-05", "R-06", "R-07", "R-08"]
    assert by_rule(recs, "R-05")["inputs"]["ratio_vs_prev_4_weeks"] == 2.25


def test_repeated_reads_do_not_create_copies(client, world, squad, db_session):
    first = get(client, squad[-1], world["coach_x"])
    assert [r["id"] for r in get(client, squad[-1], world["analyst"])] == [r["id"] for r in first]
    assert db_session.query(Recommendation).count() == len(first)
    assert db_session.query(RuleSet).count() == 1


def test_decision_is_stored_once_with_user_and_time(client, world, squad, db_session):
    rec = by_rule(get(client, squad[-1], world["coach_x"]), "R-01")
    url = f"{API}/recommendations/{rec['id']}/decision"
    resp = client.post(url, json={"outcome": "modified", "comment": "Twice a week"}, headers=world["coach_x"])
    assert resp.status_code == 201, resp.text
    stored = db_session.query(Decision).one()
    coach = db_session.query(User).filter_by(email="coach.x@example.com").one()
    assert stored.user_id == coach.id and stored.decided_at is not None and stored.comment == "Twice a week"
    assert client.post(url, json={"outcome": "rejected"}, headers=world["coach_x"]).status_code == 409
    assert by_rule(get(client, squad[-1], world["coach_x"]), "R-01")["decision"]["outcome"] == "modified"


def test_decision_survives_cohort_change_but_not_a_new_test(client, world, squad, db_session):
    slow = squad[-1]
    rec = by_rule(get(client, slow, world["coach_x"]), "R-01")
    client.post(f"{API}/recommendations/{rec['id']}/decision", json={"outcome": "accepted"}, headers=world["coach_x"])
    # A team-mate is tested: the norm moves, the player's own data do not.
    db_session.add(TestResult(player=squad[0], kpi_id="K-SPR30", value=4.5, tested_on=TODAY))
    db_session.commit()
    assert by_rule(get(client, slow, world["coach_x"]), "R-01")["id"] == rec["id"]
    db_session.add(TestResult(player=slow, kpi_id="K-SPR30", value=5.5, tested_on=TODAY))
    db_session.commit()
    db_session.expire_all()
    renewed = by_rule(get(client, slow, world["coach_x"]), "R-01")
    assert renewed["id"] != rec["id"] and renewed["decision"] is None


def test_undecided_recommendation_is_refreshed_when_the_norm_moves(client, world, squad, db_session):
    old = by_rule(get(client, squad[-1], world["coach_x"]), "R-01")
    db_session.add(TestResult(player=squad[0], kpi_id="K-SPR30", value=4.0, tested_on=TODAY))
    db_session.commit()
    new = by_rule(get(client, squad[-1], world["coach_x"]), "R-01")
    assert new["id"] != old["id"] and new["inputs"]["z_score_cohort"] != old["inputs"]["z_score_cohort"]


def test_access_rules(client, world, squad):
    url = f"{API}/players/{squad[-1].id}/recommendations"
    assert client.get(url).status_code == 401
    assert client.get(url, headers=world["coach_y"]).status_code == 403
    rec = client.get(url, headers=world["coach_x"]).json()[0]
    decision = f"{API}/recommendations/{rec['id']}/decision"
    ok = {"outcome": "accepted"}
    assert client.post(decision, json=ok).status_code == 401
    assert client.post(decision, json=ok, headers=world["coach_y"]).status_code == 403
    assert client.post(decision, json=ok, headers=world["analyst"]).status_code == 403
    assert client.post(decision, json={"outcome": "maybe"}, headers=world["coach_x"]).status_code == 422
    missing = f"{API}/recommendations/{uuid.uuid4()}/decision"
    assert client.post(missing, json=ok, headers=world["coach_x"]).status_code == 404


def test_new_rules_version_keeps_old_recommendations(client, world, squad, db_session, tmp_path, monkeypatch):
    old = by_rule(get(client, squad[-1], world["coach_x"]), "R-01")
    rules = yaml.safe_load(get_settings().rules_file.read_text(encoding="utf-8"))
    rules["rules"][0]["condition"]["value"] = -1.2
    changed = tmp_path / "rules.yaml"
    monkeypatch.setattr(get_settings(), "rules_file", changed)

    # Same version number with other thresholds: refused instead of mixing two rule sets.
    changed.write_text(yaml.safe_dump(rules), encoding="utf-8")
    url = f"{API}/players/{squad[-1].id}/recommendations"
    assert client.get(url, headers=world["coach_x"]).status_code == 503

    rules["version"] = 0.2
    changed.write_text(yaml.safe_dump(rules), encoding="utf-8")
    service.get_rule_set.cache_clear()
    new = by_rule(get(client, squad[-1], world["coach_x"]), "R-01")
    assert new["rule_set_version"] == "0.2" and new["inputs"]["threshold"] == -1.2
    assert db_session.get(Recommendation, uuid.UUID(old["id"])).rule_set_version == "0.1"
