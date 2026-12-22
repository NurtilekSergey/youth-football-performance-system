"""Glue between the database and the pure KPI engine (app.kpi)."""
from collections import defaultdict

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.kpi import FIELD_TEST_KPIS, KpiResult, MaturityBand, Norm, Observation, select_norm, summarise_kpi
from app.models import Anthropometry, Player, Team, TestResult

#: Published reference norms keyed by (kpi_id, age_group, maturity_band or None).
#: Empty until the norm tables are agreed (DIP-23); until then the academy's own cohort is used.
REFERENCE_NORMS: dict[tuple[str, str, str | None], Norm] = {}


def latest_maturity_band(db: Session, player: Player) -> str:
    stmt = (
        select(Anthropometry.maturity_band)
        .where(Anthropometry.player_id == player.id)
        .order_by(Anthropometry.measured_on.desc())
        .limit(1)
    )
    return db.scalar(stmt) or MaturityBand.NOT_ESTIMABLE.value


def cohort_latest_values(db: Session, age_group: str) -> dict[str, list[float]]:
    """Latest value of every player of the age group, per KPI (one value per player)."""
    stmt = (
        select(TestResult.player_id, TestResult.kpi_id, TestResult.value, TestResult.tested_on)
        .join(Player, Player.id == TestResult.player_id)
        .join(Team, Team.id == Player.team_id)
        .where(Team.age_group == age_group)
        .order_by(TestResult.tested_on)
    )
    latest: dict[tuple, float] = {}
    for player_id, kpi_id, value, _ in db.execute(stmt):
        latest[(player_id, kpi_id)] = value  # later dates overwrite earlier ones
    by_kpi: dict[str, list[float]] = defaultdict(list)
    for (_, kpi_id), value in latest.items():
        by_kpi[kpi_id].append(value)
    return by_kpi


def _rounded(data: dict, digits: int = 3) -> dict:
    """Round floats for display; the engine itself keeps full precision."""
    out = {}
    for key, value in data.items():
        if isinstance(value, dict):
            out[key] = _rounded(value, digits)
        elif isinstance(value, float):
            out[key] = round(value, 1 if key == "percentile" else digits)
        else:
            out[key] = value
    return out


def field_test_results(db: Session, player: Player, maturity: str) -> list[KpiResult]:
    """Full-precision results of the test battery (also the input of rules R-01..R-04)."""
    age_group = player.team.age_group
    cohort = cohort_latest_values(db, age_group)
    obs: dict[str, list[Observation]] = defaultdict(list)
    for r in player.test_results:
        obs[r.kpi_id].append(Observation(r.tested_on, r.value))
    results = []
    for kpi_id in FIELD_TEST_KPIS:
        norm = select_norm(kpi_id, age_group, maturity, REFERENCE_NORMS, cohort.get(kpi_id, []))
        results.append(summarise_kpi(kpi_id, obs.get(kpi_id, []), norm))
    return results


def player_kpi_summary(db: Session, player: Player) -> dict:
    maturity = latest_maturity_band(db, player)
    items = [_rounded(r.to_dict()) for r in field_test_results(db, player, maturity)]
    return {"player_id": player.id, "age_group": player.team.age_group, "maturity_band": maturity, "kpis": items}
