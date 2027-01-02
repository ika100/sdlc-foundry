"""Spec 291 t1: exact price lookup for a model ID."""
from __future__ import annotations

import usage_cost

ENTRY = {"input": 5.0, "output": 25.0, "cache_read": 0.5, "cache_write": 6.25}


def _prices() -> usage_cost.Prices:
    return usage_cost.Prices(taken="2026-12-30", models={"claude-opus-5": ENTRY})


def test_a_longer_id_does_not_fall_back_to_a_prefix_entry():
    assert usage_cost.exact(_prices(), "claude-opus-5-6") is None


def test_an_exact_key_gives_its_entry():
    assert usage_cost.exact(_prices(), "claude-opus-5") == ENTRY


def test_the_prefix_lookup_of_other_callers_stays():
    assert usage_cost.model_cost(_prices(), "claude-opus-5-6", 1_000_000, 0, 0, 0) == 5.0
