"""KPI engine (pure domain logic, no web/database code). See docs/domain/kpi-catalogue.md."""
from .catalogue import FIELD_TEST_KPIS, KPIS, Direction, KpiDefinition, get_kpi, is_plausible
from .context import MaturityBand, age_group, chronological_age, maturity_band, relative_age_quartile
from .engine import KpiResult, Observation, Trend, select_norm, summarise_kpi, trend
from .load import attendance_percent, load_ratio, session_load, weekly_loads, wellness_drop, wellness_score
from .normalisation import MIN_COHORT_SIZE, Norm, cohort_norm, is_outlier, percentile, z_score

__all__ = [
    "FIELD_TEST_KPIS", "KPIS", "Direction", "KpiDefinition", "get_kpi", "is_plausible",
    "MaturityBand", "age_group", "chronological_age", "maturity_band", "relative_age_quartile",
    "KpiResult", "Observation", "Trend", "select_norm", "summarise_kpi", "trend",
    "attendance_percent", "load_ratio", "session_load", "weekly_loads", "wellness_drop", "wellness_score",
    "MIN_COHORT_SIZE", "Norm", "cohort_norm", "is_outlier", "percentile", "z_score",
]
