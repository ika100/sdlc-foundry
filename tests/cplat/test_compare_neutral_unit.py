"""Unit tests for compare_neutral (spec 291, AC-291.13)."""
import pytest

import compare_neutral as n


@pytest.mark.parametrize("text", ["bench-todo-api", "run_full2", "Trials", "EVAL"])
def test_refused_words_are_hits(text):
    assert n.hits("folder path", text, "t")


@pytest.mark.parametrize("text", ["explain", "fulltext", "plainly"])
def test_words_inside_longer_words_are_not_hits(text):
    assert n.hits("folder path", text, "t") == []


def test_a_statement_may_say_full_but_not_benchmarks():
    assert n.hits("statement", "the full list", "t", statement=True) == []
    assert n.hits("statement", "two benchmarks", "t", statement=True)


def test_line_format():
    assert n.hits("branch name", "light", "due-dates") == ['not neutral: branch name "light" of due-dates contains "light"']


def test_env_hits_check_values_and_foreign_names_only():
    env = {"CPLAT_RUN_PARENT": "abc", "CPLAT_BENCHMARK": "1", "OTHER": "full"}
    lines = n.env_hits(env, "t")
    assert any(l.startswith('not neutral: variable name "CPLAT_BENCHMARK"') for l in lines)
    assert any(l.startswith('not neutral: variable value "full"') for l in lines)
    assert not any("CPLAT_RUN_PARENT" in l for l in lines)
