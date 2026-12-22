"""Rule set: parsing and strict validation of config/recommendation-rules.yaml.

A typo in a rule must stop the engine with a clear message, not silently
switch the rule off, so everything is checked when the file is loaded.
"""
from __future__ import annotations

import operator
import string
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from app.kpi import FIELD_TEST_KPIS, MaturityBand

ANY_KPI = "ANY"
MATURITY = "MATURITY"

Z_SCORE = "z_score_cohort"
LOAD_RATIO = "ratio_vs_prev_4_weeks"
WELLNESS_DROP = "below_own_mean_sd_consecutive"
ATTENDANCE = "percent_4_weeks"
MATURITY_BAND = "maturity_band"
OBSERVATIONS = "observations"

#: Which KPIs each metric can be computed for.
METRIC_KPIS: dict[str, tuple[str, ...]] = {
    Z_SCORE: FIELD_TEST_KPIS,
    LOAD_RATIO: ("K-WLOAD",),
    WELLNESS_DROP: ("K-WELL",),
    ATTENDANCE: ("K-ATT",),
    MATURITY_BAND: (MATURITY,),
    OBSERVATIONS: (ANY_KPI,),
}

OPERATORS: dict[str, Callable[[Any, Any], bool]] = {
    "<": operator.lt,
    "<=": operator.le,
    ">": operator.gt,
    ">=": operator.ge,
    "==": operator.eq,
}

RATIONALE_FIELDS = {"value", "threshold", "cohort"}
DEFAULT_CONSECUTIVE = 2


class RuleSetError(ValueError):
    """The rule file is missing, malformed or inconsistent."""


@dataclass(frozen=True)
class Rule:
    id: str
    name: str
    kpi: str
    metric: str
    operator: str
    threshold: float | str
    min_observations: int
    recommendation: str
    rationale: str
    threshold_status: str
    consecutive: int = DEFAULT_CONSECUTIVE

    def matches(self, value: float | str) -> bool:
        return OPERATORS[self.operator](value, self.threshold)


@dataclass(frozen=True)
class RuleSet:
    version: str
    status: str
    rules: tuple[Rule, ...]
    raw: dict  # the file content, stored with the version in the database

    @property
    def insufficient_data_rule(self) -> Rule | None:
        """The guard rule for KPIs with too few observations (R-09)."""
        return next((r for r in self.rules if r.metric == OBSERVATIONS), None)

    @property
    def kpi_rules(self) -> tuple[Rule, ...]:
        return tuple(r for r in self.rules if r.metric != OBSERVATIONS)


def _is_number(value: object) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and value == value


def _parse_rule(raw: object) -> Rule:
    if not isinstance(raw, dict):
        raise RuleSetError("each rule must be a mapping")
    rule_id = raw.get("id")
    if not isinstance(rule_id, str) or not rule_id:
        raise RuleSetError("a rule has no id")

    def fail(message: str) -> RuleSetError:
        return RuleSetError(f"{rule_id}: {message}")

    for key in ("name", "kpi", "recommendation", "rationale", "threshold_status"):
        if not isinstance(raw.get(key), str) or not raw[key].strip():
            raise fail(f"'{key}' must be a non-empty text")
    condition = raw.get("condition")
    if not isinstance(condition, dict) or not {"metric", "operator", "value"} <= condition.keys():
        raise fail("'condition' needs metric, operator and value")

    metric, op, threshold = condition["metric"], condition["operator"], condition["value"]
    if metric not in METRIC_KPIS:
        raise fail(f"unknown metric '{metric}'")
    if raw["kpi"] not in METRIC_KPIS[metric]:
        raise fail(f"metric '{metric}' cannot be used with KPI '{raw['kpi']}'")
    if op not in OPERATORS:
        raise fail(f"unknown operator '{op}'")
    if metric == MATURITY_BAND:
        if op != "==" or threshold not in {b.value for b in MaturityBand}:
            raise fail("a maturity rule needs operator '==' and a known maturity band")
    elif not _is_number(threshold):
        raise fail("the threshold must be a number")

    min_observations = raw.get("min_observations")
    if type(min_observations) is not int or min_observations < 0:
        raise fail("'min_observations' must be a whole number >= 0")
    consecutive = condition.get("consecutive", DEFAULT_CONSECUTIVE)
    if type(consecutive) is not int or consecutive < 1:
        raise fail("'consecutive' must be a whole number >= 1")

    try:
        fields = {name for _, name, _, _ in string.Formatter().parse(raw["rationale"]) if name is not None}
    except ValueError as exc:
        raise fail(f"bad rationale template: {exc}") from None
    if not fields <= RATIONALE_FIELDS:
        raise fail(f"unknown rationale fields: {', '.join(sorted(fields - RATIONALE_FIELDS))}")

    return Rule(
        id=rule_id,
        name=raw["name"],
        kpi=raw["kpi"],
        metric=metric,
        operator=op,
        threshold=threshold,
        min_observations=min_observations,
        recommendation=raw["recommendation"],
        rationale=raw["rationale"],
        threshold_status=raw["threshold_status"],
        consecutive=consecutive,
    )


def parse_rule_set(data: object) -> RuleSet:
    if not isinstance(data, dict) or not isinstance(data.get("rules"), list) or not data["rules"]:
        raise RuleSetError("the rule file needs a non-empty 'rules' list")
    version = str(data.get("version", "")).strip()
    if not version or len(version) > 16:
        raise RuleSetError("the rule file needs a 'version' of 1-16 characters")
    rules = tuple(_parse_rule(r) for r in data["rules"])
    ids = [r.id for r in rules]
    if len(ids) != len(set(ids)):
        raise RuleSetError("rule ids must be unique")
    if sum(r.metric == OBSERVATIONS for r in rules) > 1:
        raise RuleSetError("only one 'observations' rule is allowed")
    return RuleSet(version=version, status=str(data.get("status", "draft")), rules=rules, raw=data)


def load_rule_set(path: str | Path) -> RuleSet:
    try:
        data = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    except OSError as exc:
        raise RuleSetError(f"cannot read the rule file {path}: {exc.strerror}") from exc
    except yaml.YAMLError as exc:
        raise RuleSetError(f"the rule file {path} is not valid YAML: {exc}") from exc
    return parse_rule_set(data)
