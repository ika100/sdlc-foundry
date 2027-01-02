"""Spec 291 (AC-291.3): spec refs and ships come from a prompt's first line only."""
import budget


def test_a_multi_line_prompt_reads_only_its_first_line():
    prompt = "/component:plan 3\n\nThe 422 response must not appear before 2027-02-29."
    assert budget.spec_refs(prompt) == ["3"]
    assert budget.ships_in(prompt) == 1


def test_a_one_line_prompt_is_unchanged():
    assert budget.spec_refs("/component:ship 102 103") == ["102", "103"]
    assert budget.ships_in("/component:ship 102 103") == 2
    assert budget.ships_in("/component:ship") == 1
