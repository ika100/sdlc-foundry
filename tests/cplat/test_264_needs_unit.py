"""Unit tests: `cplat needs` lists caller holds as `hold` items in repo and system scope (spec 264, task t6)."""
from pathlib import Path

import pytest

import dispatch_hold
import dispatch_state as ds
import needs
import runlist
from core import PlatformError

SLUG = "o/n"


@pytest.fixture()
def world(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    monkeypatch.setattr(ds, "slug_of", lambda r: SLUG)
    monkeypatch.setattr(needs, "_drafts", lambda slug: [])
    monkeypatch.setattr(needs, "_triage", lambda slug, all_triage=False: [])
    monkeypatch.setattr(runlist, "collect", lambda *a, **k: {"runs": []})
    return tmp_path


def _hold(key="issue-42", reason="worker lost twice", spec=None):
    ds.set_caller_hold(SLUG, key, reason, spec)


def _no_system(monkeypatch):
    def refuse(repo_dir, system):
        raise PlatformError(f"no applications/<system>/system.yaml in {repo_dir}")
    monkeypatch.setattr(needs, "find_system", refuse)


def test_repo_scope_lists_one_hold_item_per_caller_hold(world):
    _hold()
    _hold("spec-042", "wait for the API", "042-some-slug")
    doc = needs.collect_repo(world)
    holds = [i for i in doc["items"] if i["kind"] == "hold"]
    assert sorted(i["reason"] for i in holds) == ["wait for the API", "worker lost twice"]
    assert {i["command"] for i in holds} == {"cplat dispatch hold issue-42 --clear", "cplat dispatch hold spec-042 --clear"}
    assert doc["unavailable"] == []


def test_a_cleared_hold_is_no_item(world):
    _hold()
    ds.clear_caller_hold(SLUG, "issue-42")
    assert needs.collect_repo(world)["items"] == []


def test_a_repo_with_a_hold_and_no_policy_file_gets_the_repo_document(world, monkeypatch):
    _no_system(monkeypatch)
    _hold()
    doc = needs._collect(world, None, 90)
    assert [i["kind"] for i in doc["items"]] == ["hold"]


def test_a_repo_without_policy_file_or_hold_still_refuses(world, monkeypatch):
    _no_system(monkeypatch)
    with pytest.raises(PlatformError):
        needs._collect(world, None, 90)


def test_a_repo_with_a_policy_file_is_unchanged(world, monkeypatch):
    _no_system(monkeypatch)
    (world / ".platform").mkdir()
    (world / ".platform" / "dispatch.yml").write_text("{}\n")
    assert needs._collect(world, None, 90)["items"] == []


def test_system_scope_lists_the_hold_of_a_component_repo(world):
    _hold()
    src = needs._Sources()
    assert [i["kind"] for i in needs._hold_items([SLUG, "o/other"], src)] == ["hold"]
    assert src.listing() == []


def test_the_text_line_shows_the_item_and_the_reason(world):
    _hold()
    _hold("spec-042", "wait for the API", "042-some-slug")
    text = needs.render(needs.collect_repo(world))
    assert "#42: worker lost twice" in text
    assert "042-some-slug: wait for the API" in text
    assert text.endswith("2 items need you")


def test_other_kinds_keep_their_text_line():
    item = {"kind": "stuck", "stage": "Build", "reason": "unit stopped", "command": "cplat dispatch resume #1"}
    assert needs.render({"items": [item], "unavailable": []}).splitlines()[0] == \
        f"{'stuck':<10} {'Build':<8} unit stopped  [cplat dispatch resume #1]"


def test_a_hold_item_has_the_fields_of_every_need_item(world):
    _hold()
    item = needs._hold_items([SLUG], needs._Sources())[0]
    for field in ("id", "kind", "stage", "object", "since", "reason", "command", "cwd_repo", "consequence", "way_back"):
        assert field in item
    assert Path(world).exists() and item["object"]["issue"] == 42
