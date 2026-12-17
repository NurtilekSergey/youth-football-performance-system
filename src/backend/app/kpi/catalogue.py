"""KPI catalogue in code form (docs/domain/kpi-catalogue.md, section 2).

Plausible ranges are placeholders agreed for data entry validation (FR-05, NFR-04);
they will be calibrated together with the norm tables (DIP-23).
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


class Direction(str, Enum):
    HIGHER = "higher"  # bigger value = better (e.g. jump height)
    LOWER = "lower"  # smaller value = better (e.g. sprint time)
    MONITOR = "monitor"  # no "better" direction (e.g. load)


@dataclass(frozen=True)
class KpiDefinition:
    id: str
    name: str
    unit: str
    direction: Direction
    plausible_min: float | None = None
    plausible_max: float | None = None
    is_field_test: bool = False


KPIS: dict[str, KpiDefinition] = {
    k.id: k
    for k in [
        KpiDefinition("K-SPR10", "10 m sprint", "s", Direction.LOWER, 1.4, 3.5, True),
        KpiDefinition("K-SPR30", "30 m sprint", "s", Direction.LOWER, 3.5, 7.5, True),
        KpiDefinition("K-AGI", "Agility", "s", Direction.LOWER, 7.0, 25.0, True),
        KpiDefinition("K-CMJ", "Jump height (CMJ)", "cm", Direction.HIGHER, 5.0, 80.0, True),
        KpiDefinition("K-END", "Endurance", "m", Direction.HIGHER, 0.0, 5000.0, True),
        KpiDefinition("K-SRPE", "Session load (sRPE)", "AU", Direction.MONITOR, 0.0, 3000.0),
        KpiDefinition("K-WLOAD", "Weekly load ratio", "ratio", Direction.MONITOR),
        KpiDefinition("K-ATT", "Attendance (4 weeks)", "%", Direction.HIGHER, 0.0, 100.0),
        KpiDefinition("K-WELL", "Wellness", "1-5", Direction.HIGHER, 1.0, 5.0),
        KpiDefinition("K-MIN", "Match minutes", "min", Direction.MONITOR, 0.0, 130.0),
        KpiDefinition("K-TECH", "Technical-tactical rating", "1-5", Direction.HIGHER, 1.0, 5.0),
    ]
}

FIELD_TEST_KPIS: tuple[str, ...] = tuple(k for k, d in KPIS.items() if d.is_field_test)


def get_kpi(kpi_id: str) -> KpiDefinition:
    try:
        return KPIS[kpi_id]
    except KeyError:
        raise ValueError(f"Unknown KPI id: {kpi_id}") from None


def is_plausible(kpi_id: str, value: float) -> bool:
    """True if the value lies inside the KPI's plausible range (FR-05)."""
    kpi = get_kpi(kpi_id)
    if kpi.plausible_min is not None and value < kpi.plausible_min:
        return False
    if kpi.plausible_max is not None and value > kpi.plausible_max:
        return False
    return True
