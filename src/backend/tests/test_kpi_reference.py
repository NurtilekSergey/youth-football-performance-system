"""FR-10 / metric M8: z-scores equal a hand-calculated reference dataset within 0.01.

tests/data/kpi_reference.csv is synthetic. Its expected mean, SD, z and percentile were
computed independently with Python's `statistics` module (statistics.stdev, NormalDist).
"""
import csv
import pathlib
from collections import defaultdict

import pytest

from app.kpi import cohort_norm, percentile, z_score

ROWS = list(csv.DictReader(open(pathlib.Path(__file__).parent / "data" / "kpi_reference.csv", encoding="utf-8")))
BY_KPI = defaultdict(list)
for row in ROWS:
    BY_KPI[row["kpi_id"]].append(row)

TOLERANCE = 0.01


@pytest.mark.parametrize("kpi_id", sorted(BY_KPI))
def test_cohort_norm_matches_reference(kpi_id):
    rows = BY_KPI[kpi_id]
    norm = cohort_norm([float(r["value"]) for r in rows], cohort="U14")
    assert norm is not None
    assert norm.mean == pytest.approx(float(rows[0]["expected_mean"]), abs=TOLERANCE)
    assert norm.sd == pytest.approx(float(rows[0]["expected_sd"]), abs=TOLERANCE)


@pytest.mark.parametrize("row", ROWS, ids=lambda r: f"{r['kpi_id']}-{r['player']}")
def test_z_score_and_percentile_match_reference(row):
    values = [float(r["value"]) for r in BY_KPI[row["kpi_id"]]]
    norm = cohort_norm(values, cohort="U14")
    z = z_score(row["kpi_id"], float(row["value"]), norm)
    assert abs(z - float(row["expected_z"])) <= TOLERANCE
    assert abs(percentile(z) - float(row["expected_percentile"])) <= 0.1
