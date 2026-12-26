"""Unit tests for the `ship_slots` policy key (spec 270, t1)."""
from pathlib import Path

import pytest

import dispatch_policy
from core import PlatformError

REPO = Path(__file__).resolve().parents[2]


def _load(tmp_path, text):
    (tmp_path / ".platform").mkdir()
    (tmp_path / ".platform" / "dispatch.yml").write_text(text)
    return dispatch_policy.load(tmp_path)


def test_ship_slots_defaults_to_one_and_is_listed_as_defaulted(tmp_path):
    pol = _load(tmp_path, "slots: 3\n")
    assert pol.values["ship_slots"] == 1
    assert "ship_slots" in pol.defaulted


def test_a_valid_ship_slots_is_kept(tmp_path):
    pol = _load(tmp_path, "slots: 4\nship_slots: 3\n")
    assert pol.values["ship_slots"] == 3
    assert "ship_slots" not in pol.defaulted


@pytest.mark.parametrize("value", ["0", "5", "true", "1.5", "two"])
def test_an_invalid_ship_slots_fails(tmp_path, value):
    with pytest.raises(PlatformError) as e:
        _load(tmp_path, f"slots: 4\nship_slots: {value}\n")
    assert f"ship_slots: {value}" in str(e.value) or "ship_slots" in str(e.value)
    assert "an integer 1..4" in str(e.value)


def test_the_repos_own_file_loads_with_two_ship_slots():
    assert dispatch_policy.load(REPO).values["ship_slots"] == 2
