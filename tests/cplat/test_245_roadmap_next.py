"""Spec 245 acceptance tests: `cplat next` in a system's repo names the roadmap item (AC-245.6) and is unchanged without a roadmap
(AC-245.9, `spec check`, `spec index`, `cplat next`). The world is the one of #921 (support_193)."""
import json
import re

import pytest

import spec
from support_192 import spec_text
from support_193 import BuildWorld

SHAPE = "gitops-app"
SYSTEM_ROADMAP = "## Now\n\n- **offline-mode**: edit offline\n\n## Later\n\n- **boards**: shared\n"


@pytest.fixture
def world(tmp_path, monkeypatch):
    w = BuildWorld(tmp_path, monkeypatch, shape=SHAPE)
    w.queue()
    return w


def mentions(text):
    """Roadmap text in an output: a `roadmap:` tag, a `"roadmap"` key or the word (a test's temp path may hold `_roadmap_`)."""
    return re.search(r"\broadmap\b", text.replace("_roadmap_", "_"))


def approved(world, sid, title, roadmap=None):
    text = spec_text(sid, title).replace("shape: platform", f"shape: {SHAPE}")
    text = text.replace("status: draft", "status: approved" + (f"\nroadmap: {roadmap}" if roadmap else ""))
    world.commit(f"docs/specs/{sid}/spec.md", text, f"docs(spec): {sid}")
    world.read_head()


def ship_items(world):
    import nextstate
    return [i for i in nextstate.collect(world.repo)["items"] if i["kind"] == "ship"]


# ---------------- AC-245.6: cplat next ----------------

def test_the_ship_item_of_a_now_spec_names_the_item_ac_245_6(world):  # AC-245.6
    world.commit("docs/roadmap.md", SYSTEM_ROADMAP, "docs: roadmap")
    approved(world, "001-plain", "Plain feature")
    approved(world, "002-offline", "Offline feature", "offline-mode")
    by_cmd = {i["command"]: i for i in ship_items(world)}
    assert by_cmd["/system:plan 2"].get("roadmap") == "offline-mode, now"
    assert "roadmap" not in by_cmd["/system:plan 1"]


def test_the_tagged_item_comes_first_in_its_group_ac_245_6(world):  # AC-245.6
    import nextstate
    world.commit("docs/roadmap.md", SYSTEM_ROADMAP, "docs: roadmap")
    approved(world, "001-plain", "Plain feature")
    approved(world, "002-offline", "Offline feature", "offline-mode")
    group, shown, _also, _later = nextstate.groups(nextstate.collect(world.repo))
    assert group == "ship" and shown[0]["command"] == "/system:plan 2"


def test_a_spec_of_a_later_item_gets_no_tag_ac_245_6(world):  # AC-245.6
    world.commit("docs/roadmap.md", SYSTEM_ROADMAP, "docs: roadmap")
    approved(world, "001-boards", "Boards feature", "boards")
    approved(world, "002-offline", "Offline feature", "offline-mode")
    by_cmd = {i["command"]: i for i in ship_items(world)}
    assert "roadmap" not in by_cmd["/system:plan 1"]
    assert by_cmd["/system:plan 2"].get("roadmap") == "offline-mode, now"


def test_the_screen_line_ends_with_the_roadmap_tag_ac_245_6(world, capsys):  # AC-245.6
    world.commit("docs/roadmap.md", SYSTEM_ROADMAP, "docs: roadmap")
    approved(world, "002-offline", "Offline feature", "offline-mode")
    text = world.screen(capsys)
    assert [ln for ln in text.splitlines() if "(roadmap: offline-mode, now)" in ln], text


def test_the_json_waiting_names_the_item_by_ship_item_id_ac_245_6(world, capsys):  # AC-245.6
    world.commit("docs/roadmap.md", SYSTEM_ROADMAP, "docs: roadmap")
    approved(world, "002-offline", "Offline feature", "offline-mode")
    [item] = ship_items(world)
    doc = world.doc(capsys)
    assert doc["waiting"].get("roadmap") == {item["id"]: "offline-mode, now"}


def test_next_and_the_view_name_the_same_spec_and_command_ac_245_6(world, capsys):  # AC-245.6
    import roadmap
    world.commit("docs/roadmap.md", SYSTEM_ROADMAP, "docs: roadmap")
    approved(world, "002-offline", "Offline feature", "offline-mode")
    [item] = ship_items(world)
    pick = roadmap.view(world.repo)["next"]
    assert pick["command"] == item["command"] == "/system:plan 2" and pick["spec"] == "002-offline"


# ---------------- AC-245.9 (guard): no roadmap, no change ----------------

def test_next_without_a_roadmap_names_no_roadmap_ac_245_9(world, capsys):  # AC-245.9
    approved(world, "001-plain", "Plain feature")
    approved(world, "002-other", "Other feature")
    items = ship_items(world)
    assert [i["command"] for i in items] == ["/system:plan 1", "/system:plan 2"] and all("roadmap" not in i for i in items)
    doc = world.doc(capsys)
    assert not mentions(json.dumps(doc))
    assert not mentions(world.screen(capsys))


def test_next_orders_its_group_oldest_first_without_a_roadmap_ac_245_9(world):  # AC-245.9
    import nextstate
    approved(world, "001-plain", "Plain feature")
    approved(world, "002-other", "Other feature")
    _group, shown, _also, _later = nextstate.groups(nextstate.collect(world.repo))
    assert [i["command"] for i in shown] == ["/system:plan 1", "/system:plan 2"]


def _plain_repo(tmp_path, monkeypatch):
    import support_183
    r = support_183.world(tmp_path, main_specs=("175-base", "176-next"))
    support_183.fake_gh(tmp_path, monkeypatch, prs={})
    monkeypatch.setattr(spec, "repo_shape", lambda root: None)
    return r


def test_spec_check_and_index_without_a_roadmap_say_nothing_about_one_ac_245_9(tmp_path, monkeypatch, capsys):  # AC-245.9
    r = _plain_repo(tmp_path, monkeypatch)
    capsys.readouterr()
    assert spec.main(["--repo", str(r), "check"]) == 0
    out = capsys.readouterr().out
    assert out.strip().splitlines()[-1] == "OK: 2 spec(s) valid" and "roadmap" not in out.lower()
    assert spec.main(["--repo", str(r), "index"]) == 0
    assert capsys.readouterr().out.strip() == "docs/backlog.md"
    assert "roadmap" not in (r / "docs" / "backlog.md").read_text().lower()
    assert not (r / "docs" / "roadmap.md").exists()
