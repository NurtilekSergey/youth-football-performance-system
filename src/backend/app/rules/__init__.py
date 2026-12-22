"""Recommendation engine (pure domain logic, no web/database code). See ADR-0002 and docs/domain/kpi-catalogue.md."""
from .engine import GeneratedRecommendation, evaluate
from .facts import (
    Fact,
    LoadEntry,
    attendance_fact,
    field_test_fact,
    maturity_fact,
    weekly_load_fact,
    wellness_fact,
)
from .rule_set import Rule, RuleSet, RuleSetError, load_rule_set, parse_rule_set

__all__ = [
    "GeneratedRecommendation", "evaluate",
    "Fact", "LoadEntry", "attendance_fact", "field_test_fact", "maturity_fact", "weekly_load_fact", "wellness_fact",
    "Rule", "RuleSet", "RuleSetError", "load_rule_set", "parse_rule_set",
]
