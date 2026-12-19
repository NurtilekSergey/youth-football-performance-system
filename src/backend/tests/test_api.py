"""API tests: authentication, role-based access (FR-01, NFR-02) and data entry (FR-03, FR-05, FR-06, FR-10)."""
from datetime import date, timedelta

import pytest

from app.models import Player, TestResult

API = "/api/v1"


def player_body(team_id, pseudonym="P-001", **extra):
    body = {"pseudonym": pseudonym, "birth_date": "2012-05-10", "position": "MF", "team_id": str(team_id), "consent": True}
    body.update(extra)
    return body


# --- system and auth ---------------------------------------------------------
def test_health(client):
    assert client.get("/health").json() == {"status": "ok"}


def test_login_wrong_password_and_unknown_user(client, world):
    assert client.post(f"{API}/auth/login", json={"email": "admin@example.com", "password": "nope"}).status_code == 401
    assert client.post(f"{API}/auth/login", json={"email": "ghost@example.com", "password": "x"}).status_code == 401


def test_me_and_password_is_hashed(client, world, db_session):
    me = client.get(f"{API}/auth/me", headers=world["coach_x"]).json()
    assert me["role"] == "coach"
    from app.models import User

    user = db_session.query(User).filter_by(email="coach.x@example.com").one()
    assert user.password_hash != "password123" and user.password_hash.startswith("$2")


@pytest.mark.parametrize("token", [None, "Bearer garbage"])
def test_protected_endpoint_needs_valid_token(client, world, token):
    headers = {"Authorization": token} if token else {}
    assert client.get(f"{API}/teams", headers=headers).status_code == 401


def test_admin_creates_users_others_cannot(client, world):
    body = {"email": "new.coach@example.com", "password": "password123", "role": "coach"}
    assert client.post(f"{API}/users", json=body, headers=world["coach_x"]).status_code == 403
    assert client.post(f"{API}/users", json=body, headers=world["admin"]).status_code == 201
    assert client.post(f"{API}/users", json=body, headers=world["admin"]).status_code == 409
    assert client.post(f"{API}/auth/login", json={"email": body["email"], "password": "password123"}).status_code == 200


# --- RBAC ---------------------------------------------------------------------
def test_coach_sees_only_own_teams(client, world):
    names = [t["name"] for t in client.get(f"{API}/teams", headers=world["coach_x"]).json()]
    assert names == ["Team X"]
    all_names = [t["name"] for t in client.get(f"{API}/teams", headers=world["analyst"]).json()]
    assert all_names == ["Team X", "Team Y"]


def test_coach_of_team_x_cannot_read_team_y(client, world):
    """FR-01 acceptance criterion: coach of team X requesting team Y data -> 403."""
    team_y = world["team_y"].id
    assert client.get(f"{API}/teams/{team_y}/players", headers=world["coach_x"]).status_code == 403
    assert client.get(f"{API}/teams/{team_y}/players", headers=world["coach_y"]).status_code == 200


def test_only_admin_creates_teams(client, world, db_session):
    from app.models import User

    coach_id = str(db_session.query(User).filter_by(email="coach.x@example.com").one().id)
    body = {"name": "Team Z", "age_group": "U15", "season": "2026", "coach_ids": [coach_id]}
    assert client.post(f"{API}/teams", json=body, headers=world["coach_x"]).status_code == 403
    assert client.post(f"{API}/teams", json=body, headers=world["analyst"]).status_code == 403
    assert client.post(f"{API}/teams", json=body, headers=world["admin"]).status_code == 201
    bad = dict(body, coach_ids=[str(world["team_x"].id)])
    assert client.post(f"{API}/teams", json=bad, headers=world["admin"]).status_code == 422


def test_coach_cannot_write_to_other_team_and_analyst_is_read_only(client, world):
    team_y = world["team_y"].id
    assert client.post(f"{API}/players", json=player_body(team_y), headers=world["coach_x"]).status_code == 403
    assert client.post(f"{API}/players", json=player_body(team_y), headers=world["analyst"]).status_code == 403
    assert client.post(f"{API}/players", json=player_body(team_y), headers=world["coach_y"]).status_code == 201


def test_unknown_ids_return_404(client, world):
    missing = "00000000-0000-0000-0000-000000000000"
    assert client.get(f"{API}/teams/{missing}/players", headers=world["admin"]).status_code == 404
    assert client.get(f"{API}/players/{missing}/kpis", headers=world["admin"]).status_code == 404


# --- players and tests -----------------------------------------------------------
def test_create_player_validation(client, world):
    team_x = world["team_x"].id
    h = world["coach_x"]
    assert client.post(f"{API}/players", json=player_body(team_x, birth_date="1990-01-01"), headers=h).status_code == 422
    assert client.post(f"{API}/players", json=player_body(team_x, consent=False), headers=h).status_code == 422
    assert client.post(f"{API}/players", json=player_body(team_x, position="XX"), headers=h).status_code == 422
    created = client.post(f"{API}/players", json=player_body(team_x), headers=h)
    assert created.status_code == 201
    pid = created.json()["id"]
    assert client.get(f"{API}/players/{pid}", headers=h).json()["pseudonym"] == "P-001"
    assert client.get(f"{API}/players/{pid}", headers=world["coach_y"]).status_code == 403


def test_record_test_result_and_plausible_range(client, world):
    h = world["coach_x"]
    pid = client.post(f"{API}/players", json=player_body(world["team_x"].id), headers=h).json()["id"]
    url = f"{API}/players/{pid}/tests"
    ok = {"kpi_id": "K-SPR30", "value": 4.85, "tested_on": "2026-11-01", "method": "timing_gates"}
    assert client.post(url, json=ok, headers=h).status_code == 201
    assert client.post(url, json=dict(ok, value=12.0), headers=h).status_code == 422  # implausible
    assert client.post(url, json=dict(ok, kpi_id="K-SRPE"), headers=h).status_code == 422  # not a field test
    future = (date.today() + timedelta(days=3)).isoformat()
    assert client.post(url, json=dict(ok, tested_on=future), headers=h).status_code == 422
    assert client.post(url, json=ok, headers=world["coach_y"]).status_code == 403
    history = client.get(url, headers=h).json()
    assert [r["value"] for r in history] == [4.85]


def test_session_load_is_computed(client, world):
    h = world["coach_x"]
    p1 = client.post(f"{API}/players", json=player_body(world["team_x"].id, "P-001"), headers=h).json()["id"]
    p2 = client.post(f"{API}/players", json=player_body(world["team_x"].id, "P-002"), headers=h).json()["id"]
    body = {
        "team_id": str(world["team_x"].id),
        "held_on": "2026-11-10",
        "duration_min": 75,
        "entries": [{"player_id": p1, "attended": True, "rpe": 6}, {"player_id": p2, "attended": False}],
    }
    resp = client.post(f"{API}/sessions", json=body, headers=h)
    assert resp.status_code == 201, resp.text
    loads = {e["player_id"]: e["load_au"] for e in resp.json()["entries"]}
    assert loads == {p1: 450.0, p2: None}
    assert client.post(f"{API}/sessions", json=body, headers=world["coach_y"]).status_code == 403
    dup = dict(body, entries=[body["entries"][0], body["entries"][0]])
    assert client.post(f"{API}/sessions", json=dup, headers=h).status_code == 422


def test_session_rejects_players_of_other_team(client, world):
    py = client.post(f"{API}/players", json=player_body(world["team_y"].id), headers=world["coach_y"]).json()["id"]
    body = {"team_id": str(world["team_x"].id), "held_on": "2026-11-10", "duration_min": 60,
            "entries": [{"player_id": py, "attended": True, "rpe": 5}]}
    assert client.post(f"{API}/sessions", json=body, headers=world["coach_x"]).status_code == 422


# --- KPI endpoint -----------------------------------------------------------------
def test_player_kpis_against_cohort(client, world, db_session):
    """16 U14 players with K-SPR30 results: cohort z-scores are computed and signed (positive = better)."""
    team = world["team_x"]
    values = [4.6, 4.7, 4.8, 4.8, 4.9, 4.9, 4.9, 5.0, 5.0, 5.0, 5.1, 5.1, 5.2, 5.2, 5.3, 5.4]
    players = []
    for i, v in enumerate(values):
        p = Player(team=team, pseudonym=f"P-{i:03d}", birth_date=date(2012, 3, 1), consent=True)
        db_session.add(p)
        players.append(p)
        db_session.add(TestResult(player=p, kpi_id="K-SPR30", value=v + 0.2, tested_on=date(2026, 9, 1)))
        db_session.add(TestResult(player=p, kpi_id="K-SPR30", value=v, tested_on=date(2026, 10, 15)))
    db_session.commit()
    slowest = players[-1]
    data = client.get(f"{API}/players/{slowest.id}/kpis", headers=world["coach_x"]).json()
    assert data["age_group"] == "U14" and data["maturity_band"] == "not_estimable"
    spr30 = next(k for k in data["kpis"] if k["kpi_id"] == "K-SPR30")
    assert spr30["latest"] == 5.4 and spr30["n_observations"] == 2
    assert spr30["insufficient_data"] is True  # only 2 observations (R-09)
    assert spr30["norm_source"] == "cohort" and spr30["cohort"] == "U14"
    assert spr30["z_score_cohort"] == pytest.approx(-1.868, abs=0.01)  # statistics.stdev reference
    assert spr30["trend"]["improved"] is True
    cmj = next(k for k in data["kpis"] if k["kpi_id"] == "K-CMJ")
    assert cmj["latest"] is None and cmj["z_score_cohort"] is None
    assert client.get(f"{API}/players/{slowest.id}/kpis", headers=world["coach_y"]).status_code == 403


# --- contract (NFR-08) --------------------------------------------------------------
def test_every_implemented_endpoint_is_in_openapi_contract():
    import pathlib

    import yaml

    from app.main import API_PREFIX, create_app

    spec_file = pathlib.Path(__file__).resolve().parents[3] / "api" / "openapi.yaml"
    spec = yaml.safe_load(spec_file.read_text(encoding="utf-8"))["paths"]
    for route in create_app().routes:
        path = getattr(route, "path", "")
        if not path.startswith(API_PREFIX):
            continue
        contract_path = path[len(API_PREFIX):].replace("{player_id}", "{playerId}").replace("{team_id}", "{teamId}")
        assert contract_path in spec, f"{path} missing from api/openapi.yaml"
        for method in route.methods - {"HEAD", "OPTIONS"}:
            assert method.lower() in spec[contract_path], f"{method} {path} missing from api/openapi.yaml"
