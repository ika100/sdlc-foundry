"""#1751: a changed path in the checkout is one auto-filed issue, not one per test that ran at the time; `gh` in a test keeps its
state in a temporary folder."""
import os

import citests
import flakyissue

GUARD = ("#1395: {test} (or a test running at the same time on another xdist worker) changed the checkout the suite runs from"
         " (/w/sdlc-foundry): `git status --porcelain` differs from before the test ({changes}). Tests write and run git in a"
         " temporary directory, never in the checkout.")


def failure(test, changes="new: ?? .local/state/gh/device-id"):
    return GUARD.format(test=test, changes=changes)


def test_the_guard_names_the_changed_paths():
    assert citests.checkout_paths(failure("a.py::t", "new: ?? b/x; gone: M a/y")) == ["a/y", "b/x"]
    assert citests.checkout_paths("AssertionError: 1 != 2") == []


def test_two_tests_blamed_for_one_path_share_one_signature_and_title():
    a, b = failure("test_a.py::one"), failure("test_b.py::two")
    assert citests.signature("test_a.py::one", a) == citests.signature("test_b.py::two", b)
    assert citests.title("test_a.py::one", a) == citests.title("test_b.py::two", b)
    assert ".local/state/gh/device-id" in citests.title("test_a.py::one", a)


def test_another_path_or_an_ordinary_failure_keeps_its_own_signature():
    a = failure("t::one")
    assert citests.signature("t::one", a) != citests.signature("t::one", failure("t::one", "new: ?? other"))
    assert citests.signature("t::one", "boom") == citests.signature("t::one") != citests.signature("t::one", a)


def test_the_draft_carries_the_path_signature():
    d = flakyissue.draft("t::one", 1, "abc", "url", "7", failure("t::one"))
    assert d.signature == citests.signature("t::one", failure("t::one"))


def test_gh_state_of_a_test_is_in_temporary_folders(tmp_path):
    for name in ("GH_CONFIG_DIR", "XDG_STATE_HOME", "XDG_CONFIG_HOME", "XDG_CACHE_HOME", "HOME"):
        assert os.path.isabs(os.environ[name]), name
