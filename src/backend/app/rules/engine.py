"""Evaluates a rule set on a player's facts (FR-13). Every result explains itself (NFR-06)."""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from .facts import Fact
from .rule_set import Rule, RuleSet


@dataclass(frozen=True)
class GeneratedRecommendation:
    rule_id: str
    text: str
    rationale: str
    inputs: dict


def _display(value: float | str) -> str:
    """Number for the rationale: at most 2 decimals, no trailing zeros."""
    if isinstance(value, str):
        return value
    text = f"{value:.2f}".rstrip("0").rstrip(".")
    return "0" if text == "-0" else text


def _rounded(value: object) -> object:
    if isinstance(value, float):
        return round(value, 3)
    if isinstance(value, dict):
        return {k: _rounded(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_rounded(v) for v in value]
    return value


def _build(rule: Rule, kpi: str, value: float | str, fact: Fact) -> GeneratedRecommendation:
    inputs = {
        "kpi": kpi,
        **fact.inputs,
        "cohort": fact.cohort,
        "n_observations": fact.n_observations,
        "metric": rule.metric,
        "operator": rule.operator,
        "threshold": rule.threshold,
        "threshold_status": rule.threshold_status,
    }
    return GeneratedRecommendation(
        rule_id=rule.id,
        text=rule.recommendation,
        rationale=rule.rationale.format(
            value=_display(value), threshold=_display(rule.threshold), cohort=fact.cohort
        ),
        inputs=_rounded(inputs),
    )


def evaluate(rule_set: RuleSet, fact_for: Callable[[Rule], Fact]) -> list[GeneratedRecommendation]:
    """Recommendations for one player; `fact_for` returns the data a rule is checked on.

    A KPI with too few observations gets the "insufficient data" rule (R-09) instead of
    advice. Comparisons use full precision; only the output is rounded.
    """
    guard = rule_set.insufficient_data_rule
    advice: list[GeneratedRecommendation] = []
    insufficient: dict[str, GeneratedRecommendation] = {}
    for rule in rule_set.kpi_rules:
        fact = fact_for(rule)
        n = fact.n_observations
        if n < rule.min_observations:
            if guard is not None and guard.matches(n) and (n > 0 or fact.expected):
                insufficient.setdefault(rule.kpi, _build(guard, rule.kpi, n, fact))
            continue
        if fact.value is not None and rule.matches(fact.value):
            advice.append(_build(rule, rule.kpi, fact.value, fact))
    return advice + list(insufficient.values())
