"""Spec 245 acceptance tests: `cplat roadmap`, the view (AC-245.3 to AC-245.6, the system's roadmap).

The repos are local git repos (support_245): a repo with releases (tags, a default branch ahead of the checked-out branch) and a gitops repo."""
import json

import pytest

from support_245 import (ROADMAP, Repo, forbid_gh, items, release_repo, roadmap_cli, roadmap_json, run_cli,
                         spec_states)


@pytest.fixture()
def shop(tmp_path):
    return release_repo(tmp_path)


def text_lines(capsys, repo):
    rc, out, err = roadmap_cli(capsys, repo)
    assert rc == 0, (out, err)
    return out.splitlines()


# ---------------- AC-245.3: the view ----------------

def test_the_sections_come_in_the_order_now_next_later_done_ac_245_3(shop, capsys):  # AC-245.3
    doc = roadmap_json(capsys, shop)
    assert [s["name"] for s in doc["sections"]] == ["Now", "Next", "Later", "Done"]
    lines = text_lines(capsys, shop)
    heads = [lines.index(h) for h in ("Now", "Next", "Later", "Done")]
    assert heads == sorted(heads)


def test_the_items_of_a_section_keep_file_order_ac_245_3(shop, capsys):  # AC-245.3
    doc = roadmap_json(capsys, shop)
    assert [i["id"] for i in doc["sections"][0]["items"]] == ["offline-mode", "a-second"]
    assert doc["sections"][0]["items"][0]["goal"] == "tasks can be edited without a connection"
    assert doc["sections"][0]["items"][0]["open"] == "sync on every edit or on reconnect"
    assert doc["sections"][0]["items"][1]["open"] is None


def test_every_spec_of_an_item_is_listed_by_number_with_one_state_ac_245_3(shop, capsys):  # AC-245.3
    item = items(roadmap_json(capsys, shop))["offline-mode"]
    assert [s["id"] for s in item["specs"]] == ["001-draft-one", "002-approved-one", "003-building-one", "004-merged-one",
                                                "007-not-merged"]          # 006 is superseded and left out
    assert spec_states(item) == {"001-draft-one": "draft", "002-approved-one": "approved", "003-building-one": "building",
                                 "004-merged-one": "merged", "007-not-merged": "done, not merged"}
    assert [s["title"] for s in item["specs"]][0] == "Draft one"


def test_a_released_spec_names_the_earliest_release_tag_that_holds_it_as_done_ac_245_3(shop, capsys):  # AC-245.3
    [spec] = items(roadmap_json(capsys, shop))["reminders"]["specs"]
    assert spec["state"] == "released in v1.1.0" and spec["version"] == "v1.1.0"   # not v1.0.0 (building), not v1.2.0 (later)
    merged = items(roadmap_json(capsys, shop))["offline-mode"]["specs"]
    assert all(s["version"] is None for s in merged)


def test_the_count_is_merged_of_total_or_no_specs_ac_245_3(shop, capsys):  # AC-245.3
    by_id = items(roadmap_json(capsys, shop))
    assert (by_id["offline-mode"]["merged"], by_id["offline-mode"]["total"]) == (1, 5)
    assert (by_id["reminders"]["merged"], by_id["reminders"]["total"]) == (1, 1)
    assert (by_id["shared-boards"]["merged"], by_id["shared-boards"]["total"]) == (0, 0)
    lines = text_lines(capsys, shop)
    assert "  offline-mode: tasks can be edited without a connection  1 of 5 merged" in lines
    assert "  shared-boards: several users work on one board  no specs" in lines


def test_the_text_view_shows_the_open_question_and_each_spec_line_ac_245_3(shop, capsys):  # AC-245.3
    lines = text_lines(capsys, shop)
    at = lines.index("  offline-mode: tasks can be edited without a connection  1 of 5 merged")
    assert lines[at + 1] == "    Open: sync on every edit or on reconnect"
    assert "    001-draft-one  draft  Draft one" in lines
    assert "    004-merged-one  merged  Merged one" in lines
    assert "    007-not-merged  done, not merged  Not merged" in lines
    assert "    005-reminder-schedule  released in v1.1.0  Reminder schedule" in lines
    assert not any("006-gone" in ln for ln in lines)


def test_a_spec_done_on_the_default_branch_only_is_merged_not_released_without_a_tag_ac_245_3(shop, capsys):  # AC-245.3
    # 004 is done on main but only after the last release tag; the tags `v1.3.0-rc1` and `nightly` are no release tags
    spec = [s for s in items(roadmap_json(capsys, shop))["offline-mode"]["specs"] if s["id"] == "004-merged-one"][0]
    assert spec["state"] == "merged" and spec["version"] is None


# ---------------- AC-245.4: done items, wrong entries ----------------

def test_an_item_whose_specs_are_all_released_is_done_and_says_to_move_it_ac_245_4(shop, capsys):  # AC-245.4
    item = items(roadmap_json(capsys, shop))["reminders"]
    assert item["state"] == "done" and item["hint"] == "all specs released: move the line to ## Done"
    lines = text_lines(capsys, shop)
    at = lines.index("  reminders: an e-mail the morning a task is due  done, 1 of 1 merged")
    assert lines[at + 1] == "    all specs released: move the line to ## Done"


def test_an_item_with_unreleased_specs_is_open_and_one_without_specs_is_not_done_ac_245_4(shop, capsys):  # AC-245.4
    by_id = items(roadmap_json(capsys, shop))
    assert by_id["offline-mode"]["state"] == "open" and by_id["offline-mode"]["hint"] is None
    assert by_id["shared-boards"]["state"] == "open"


def test_an_item_under_done_with_an_unreleased_spec_is_not_done_ac_245_4(shop, capsys):  # AC-245.4
    item = items(roadmap_json(capsys, shop))["postgres-storage"]
    assert item["state"] == "not done" and item["hint"] is None
    assert "  postgres-storage: tasks survive restarts  not done: 008-pg-index; 1 of 1 merged" in text_lines(capsys, shop)


def test_a_done_item_already_under_done_gets_no_move_hint_ac_245_4(tmp_path, capsys):  # AC-245.4
    r = Repo(tmp_path / "r")
    r.write("docs/roadmap.md", "## Done\n\n- **old-goal**: shipped\n")
    r.spec("001-shipped", "Shipped", "building", "old-goal")
    r.commit("c")
    r.tag("v1.0.0")
    r.set_status("001-shipped", "done")
    r.commit("done")
    r.tag("v1.1.0")
    item = items(roadmap_json(capsys, r))["old-goal"]
    assert item["state"] == "done" and item["hint"] is None
    assert not any("move the line" in ln for ln in text_lines(capsys, r))


def test_a_spec_naming_no_item_is_listed_at_the_end_with_its_value_ac_245_4(shop, capsys):  # AC-245.4
    doc = roadmap_json(capsys, shop)
    [u] = doc["unknown"]
    assert u["id"] == "009-dark-mode" and u["roadmap"] == "theming" and u["state"] == "draft" and u["title"] == "Dark mode"
    lines = text_lines(capsys, shop)
    at = lines.index("Specs with an unknown item")
    assert lines[at + 1] == "  009-dark-mode  roadmap: theming  draft  Dark mode"
    assert at > lines.index("Done")


def test_the_cases_leave_the_exit_code_0_ac_245_4(shop, capsys):  # AC-245.4
    assert roadmap_cli(capsys, shop)[0] == 0 and roadmap_cli(capsys, shop, "--json")[0] == 0


def test_in_a_gitops_repo_a_merged_spec_counts_as_released_ac_245_4(tmp_path, capsys):  # AC-245.4
    r = Repo(tmp_path / "sys", gitops=True)
    r.write("docs/roadmap.md", "## Next\n\n- **storage**: tasks survive\n\n## Done\n\n- **early**: done early\n")
    r.spec("001-storage", "Storage", "approved", "storage")
    r.spec("002-early", "Early", "approved", "early")
    r.commit("specs")
    r.set_status("001-storage", "done")
    r.set_status("002-early", "done")
    r.commit("system ship landed")
    doc = roadmap_json(capsys, r)
    by_id = items(doc)
    assert by_id["storage"]["state"] == "done" and by_id["storage"]["hint"] == "all specs released: move the line to ## Done"
    assert by_id["storage"]["specs"][0]["state"] == "merged"       # no tags in a gitops repo
    assert by_id["early"]["state"] == "done"


# ---------------- AC-245.5: read-only, no network, no file ----------------

def test_the_view_changes_no_file_no_ref_and_calls_no_github_ac_245_5(shop, capsys, tmp_path, monkeypatch):  # AC-245.5
    marker = forbid_gh(tmp_path, monkeypatch)
    before = shop.fingerprint()
    assert roadmap_cli(capsys, shop)[0] == 0 and roadmap_cli(capsys, shop, "--json")[0] == 0
    assert shop.fingerprint() == before
    assert not marker.exists()


def test_without_a_file_it_prints_how_to_start_and_names_the_guide_ac_245_5(tmp_path, capsys):  # AC-245.5
    r = Repo(tmp_path / "bare")
    rc, out, err = roadmap_cli(capsys, r)
    assert rc == 0, err
    lines = out.splitlines()
    assert "no docs/roadmap.md in this repo" in lines
    for want in ("## Now", "- **<item-id>**: <goal>", "## Next", "## Later", "## Done"):
        assert want in lines
    assert "docs/planning-with-a-roadmap.md" in out


def test_without_a_file_the_json_has_file_null_and_no_sections_ac_245_5(tmp_path, capsys):  # AC-245.5
    doc = roadmap_json(capsys, Repo(tmp_path / "bare"))
    assert doc["file"] is None and doc["sections"] == [] and doc["unknown"] == [] and doc["next"] is None


def test_without_a_file_a_spec_with_the_field_is_listed_as_unknown_ac_245_5(tmp_path, capsys):  # AC-245.5
    r = Repo(tmp_path / "bare")
    r.spec("001-lost", "Lost", "draft", "somewhere")
    r.commit("spec")
    doc = roadmap_json(capsys, r)
    assert [(u["id"], u["roadmap"]) for u in doc["unknown"]] == [("001-lost", "somewhere")]
    assert "no docs/roadmap.md in this repo" in roadmap_cli(capsys, r)[1]


def test_the_json_document_has_the_documented_keys_ac_245_5(shop, capsys):  # AC-245.5
    doc = roadmap_json(capsys, shop)
    assert set(doc) == {"file", "sections", "unknown", "next"} and doc["file"] == "docs/roadmap.md"
    assert all(set(s) >= {"name", "items"} for s in doc["sections"])
    item = items(doc)["offline-mode"]
    assert set(item) >= {"id", "goal", "open", "state", "merged", "total", "specs"}
    assert set(item["specs"][0]) >= {"id", "title", "state", "version", "repos"}
    assert doc["next"] is None            # not a gitops repo (A12)


def test_the_view_reads_the_local_default_branch_when_the_checkout_is_another_ac_245_5(shop, capsys):  # AC-245.5
    # on feature/x spec 007 is done, on main it is approved: the view must not call it merged
    spec = [s for s in items(roadmap_json(capsys, shop))["offline-mode"]["specs"] if s["id"] == "007-not-merged"][0]
    assert spec["state"] == "done, not merged"


# ---------------- AC-245.6: the system's roadmap ----------------

@pytest.fixture()
def system(tmp_path):
    r = Repo(tmp_path / "sys", gitops=True)
    r.write("docs/roadmap.md", "## Now\n\n- **offline-mode**: edit offline\n\n## Next\n\n- **reminders**: e-mails\n\n## Later\n\n- **boards**: shared\n")
    return r


def test_a_system_spec_line_shows_the_repos_of_its_plan_ac_245_6(system, capsys):  # AC-245.6
    system.spec("001-sync", "Sync", "building", "offline-mode")
    system.plan("001-sync", [("api", "done"), ("web", "building")])
    system.commit("c")
    [spec] = items(roadmap_json(capsys, system))["offline-mode"]["specs"]
    assert spec["repos"] == [{"repo": "api", "status": "done"}, {"repo": "web", "status": "building"}]
    assert "    001-sync  building  Sync  repos: api done, web building" in text_lines(capsys, system)


def test_the_view_ends_with_the_first_approved_now_spec_and_its_command_ac_245_6(system, capsys):  # AC-245.6
    system.spec("001-sync", "Sync", "approved", "offline-mode")
    system.commit("c")
    rc, out, err = roadmap_cli(capsys, system)
    assert rc == 0, err
    assert out.splitlines()[-1] == "next: 001-sync (offline-mode): /system:plan 1"
    doc = roadmap_json(capsys, system)
    assert {k: doc["next"][k] for k in ("spec", "item", "command")} == {"spec": "001-sync", "item": "offline-mode", "command": "/system:plan 1"}


def test_a_planned_spec_gets_system_ship_ac_245_6(system, capsys):  # AC-245.6
    system.spec("001-sync", "Sync", "approved", "offline-mode")
    system.plan("001-sync", [("api", "todo")])
    system.commit("c")
    assert text_lines(capsys, system)[-1] == "next: 001-sync (offline-mode): /system:ship 1"


def test_next_picks_by_priority_then_number_and_only_from_now_ac_245_6(system, capsys):  # AC-245.6
    system.spec("001-low", "Low", "approved", "offline-mode", priority="P1")
    system.spec("002-urgent", "Urgent", "approved", "offline-mode", priority="P0")
    system.spec("003-same", "Same", "approved", "offline-mode", priority="P0")
    system.spec("004-later", "Later", "approved", "reminders", priority="P0")
    system.commit("c")
    assert text_lines(capsys, system)[-1] == "next: 002-urgent (offline-mode): /system:plan 2"
    system.set_status("001-low", "draft")
    system.set_status("002-urgent", "draft")
    system.set_status("003-same", "draft")
    system.commit("only next")
    assert not any(ln.startswith("next:") for ln in text_lines(capsys, system))   # 004 names a Next item
    assert roadmap_json(capsys, system)["next"] is None


def test_a_spec_that_a_system_ship_runs_is_not_named_next_ac_245_6(system, capsys):  # AC-245.6
    import appship_state
    system.spec("001-sync", "Sync", "approved", "offline-mode")
    system.plan("001-sync", [("api", "building")])
    system.commit("c")
    assert text_lines(capsys, system)[-1] == "next: 001-sync (offline-mode): /system:ship 1"      # without a run it is next
    appship_state.state_path(system.path).write_text(json.dumps({"spec": "001-sync", "phase": "repos", "escalated": None, "repos": {}}))
    assert not any(ln.startswith("next:") for ln in text_lines(capsys, system))


def test_a_component_repo_view_names_no_next_ac_245_6(tmp_path, capsys):  # AC-245.6
    r = Repo(tmp_path / "lib")
    r.write("docs/roadmap.md", ROADMAP)
    r.spec("001-x", "X", "approved", "offline-mode")
    r.commit("c")
    assert not any(ln.startswith("next:") for ln in text_lines(capsys, r))


def test_the_command_is_registered_and_runs_from_cplat_ac_245_6(shop, capsys):  # AC-245.6
    rc, out, err = run_cli(capsys, "roadmap", "--repo-dir", str(shop.path))
    assert rc == 0 and out.splitlines()[0] == "Now", (out, err)
