"""Spec 269, task t1: the corrections ledger, `--follows` validation, the recorded-criteria view, the sync from committed
Changelog lines, the run-record items and the follow-up line (AC-269.3, AC-269.6). The world is the one of support_269.py."""
import hashlib
import json
import subprocess
from pathlib import Path

import pytest

import core
import corrections
import runs
import spec
from support_269 import (CORRECTED, CRITERION_NEW, CRITERION_OLD, FILE, FINDING, OTHER_SPEC, REASON, SLUG, SPEC, add_main_specs,  # noqa: F401
                         edit_spec, git, ledger, world)


def record(world, text=CORRECTED, kind="design", task="t2", follows=None):
    world.write(text)
    old = git(world.root, "show", f"{world.red}:{FILE}") + "\n"
    return corrections.record_test(world.root, world.red, FILE, old, text.encode(), kind, REASON, follows, FINDING, task)


# ---------------- ids and upsert ----------------

def test_ids_count_the_entries_of_the_spec(world):
    first = record(world)
    assert first["id"] == "C1"
    other = record(world, text=CORRECTED + "\n# more\n")           # same file, pending: updated in place
    assert other["id"] == "C1" and len(ledger()) == 1
    corrections.update(SLUG, SPEC, "C1", status="approved")
    third = record(world, text=CORRECTED + "\n# again\n")          # a new entry: ids are never reused
    assert third["id"] == "C2" and [e["id"] for e in ledger()] == ["C1", "C2"]


def test_upsert_keeps_the_id_and_the_first_replaced_record(world):
    world.write(CORRECTED)
    first = record(world)
    again = record(world, text=CORRECTED + "\n# x\n")
    assert again["id"] == first["id"] and again["previous_approval"] == first["previous_approval"]
    assert again["sha256"] == hashlib.sha256((CORRECTED + "\n# x\n").encode()).hexdigest()


def test_the_entry_has_the_contract_fields(world):
    e = record(world, follows="#12")
    for key in ("id", "repo", "spec", "target", "target_spec", "file", "kind", "old", "new", "old_lines", "reason", "follows",
                "finding", "task", "red", "sha256", "before_blob", "previous_approval", "run_id", "branch", "worktree", "status",
                "at", "settled_at", "settle_reason"):
        assert key in e, key
    assert (e["repo"], e["spec"], e["target"], e["status"], e["file"]) == (SLUG, SPEC, "test", "pending", FILE)
    assert e["old"] == ['assert send(client, rule, price=200.01) == {"sent": 1}']
    assert e["new"] == ['assert send(client, rule, price=200.01) == {"sent": 2}']
    assert corrections.entry(SLUG, SPEC, "C1")["file"] == FILE and corrections.entry(SLUG, SPEC, "C9") is None


def test_the_approvals_record_is_a_corrected_one(world):
    e = record(world, kind="existing")
    rec = spec._approvals(world.root, world.red)[FILE]
    assert rec["kind"] == "corrected" and rec["correction_kind"] == "existing" and rec["correction"] == "C1"
    assert rec["sha256"] == e["sha256"] and rec["blob"]


def test_pending_lists_only_pending_entries(world):
    record(world)
    assert [e["id"] for e in corrections.pending(world.root, SPEC)] == ["C1"]
    corrections.update(SLUG, SPEC, "C1", status="rejected")
    assert corrections.pending(world.root, SPEC) == []


def test_update_of_an_unknown_entry_is_refused(world):
    with pytest.raises(core.PlatformError, match="C7"):
        corrections.update(SLUG, SPEC, "C7", status="approved")


# ---------------- the run record (AC-269.6) ----------------

def test_the_run_record_gets_one_item_per_correction_ac_269_6(world):
    world.with_run()
    record(world)
    record(world, text=CORRECTED + "\n# x\n")                    # upsert by id
    (item,) = world.run_items("spec_corrections")
    assert item["id"] == "C1" and item["file"] == FILE and item["kind"] == "design" and item["status"] == "pending"
    assert item["reason"] == REASON and item["task"] == "t2" and item["finding"] == FINDING and item["at"]
    assert set(item) == {"id", "file", "kind", "old", "new", "reason", "follows", "finding", "task", "status", "at"}


def test_no_run_is_no_error_ac_269_6(world):
    assert record(world)["run_id"] is None


# ---------------- the built spec and the person ----------------

def test_the_built_spec_is_the_one_building_spec(world):
    assert corrections.built_spec(world.root).id == SPEC


def test_no_building_spec_is_an_error(world):
    p = world.root / "docs" / "specs" / SPEC / "spec.md"
    p.write_text(p.read_text().replace("status: building", "status: approved"))
    with pytest.raises(core.PlatformError, match="no single spec is being built here"):
        corrections.built_spec(world.root)


def test_the_ship_states_spec_wins(world):
    (world.root / ".git" / "cplat-ship.json").write_text(json.dumps({"spec": SPEC, "phase": "land"}))
    assert corrections.built_spec(world.root).id == SPEC


def test_person_present(world, monkeypatch):
    world.attended()
    monkeypatch.delenv("CPLAT_SYSTEM_DIR", raising=False)
    assert corrections.person_present()
    monkeypatch.setenv("CPLAT_SYSTEM_DIR", "/x")
    assert not corrections.person_present()
    monkeypatch.delenv("CPLAT_SYSTEM_DIR")
    world.unattended()
    assert not corrections.person_present()


# ---------------- follows validation (AC-269.3) ----------------

def stub_gh(monkeypatch, state):
    real = core.run

    def run(cmd, *a, **k):
        if cmd[:3] == ["gh", "pr", "view"]:
            return subprocess.CompletedProcess(cmd, 0 if state else 1, json.dumps({"state": state}) if state else "", "")
        return real(cmd, *a, **k)
    monkeypatch.setattr(core, "run", run)


def test_an_approved_spec_on_main_is_valid_ac_269_3(world):
    add_main_specs(world, 8)
    assert corrections.validate_follows(world.root, OTHER_SPEC) is None
    assert corrections.validate_follows(world.root, "008") is None


def test_a_building_spec_on_main_is_valid(world):
    assert corrections.validate_follows(world.root, SPEC) is None


def test_a_draft_spec_is_not_approved_ac_269_3(world):
    from support_269 import main_moves, other_spec_text
    main_moves(world, {f"docs/specs/{OTHER_SPEC}/spec.md": other_spec_text(8, status="draft")}, "docs: a draft")
    assert corrections.validate_follows(world.root, OTHER_SPEC) == f"{OTHER_SPEC}: not an approved spec on main"


def test_an_unknown_spec_is_not_approved(world):
    assert corrections.validate_follows(world.root, "999-nothing") == "999-nothing: not an approved spec on main"


def test_a_merged_pull_request_is_valid_ac_269_3(world, monkeypatch):
    stub_gh(monkeypatch, "MERGED")
    assert corrections.validate_follows(world.root, "#12") is None
    assert corrections.validate_follows(world.root, f"https://github.com/{SLUG}/pull/12") is None


def test_an_open_pull_request_is_not_merged_ac_269_3(world, monkeypatch):
    stub_gh(monkeypatch, "OPEN")
    assert corrections.validate_follows(world.root, "#12") == "#12: pull request is not merged"


def test_a_pull_request_gh_cannot_find_is_not_merged(world, monkeypatch):
    stub_gh(monkeypatch, None)
    assert corrections.validate_follows(world.root, "#12") == "#12: pull request is not merged"


# ---------------- criterion items, recorded_criteria ----------------

def criterion_world(world):
    add_main_specs(world, 8)
    edit_spec(world, OTHER_SPEC, CRITERION_OLD, CRITERION_NEW)
    built = corrections.built_spec(world.root)
    other = next(s for s in spec.all_specs(world.root) if s.id == OTHER_SPEC)
    return built, other


def test_a_criterion_item_records_old_and_new_text_ac_269_3(world):
    built, other = criterion_world(world)
    e = corrections.record_criterion(world.root, built, other, "#12", "follows the merged change", "t3")
    assert (e["id"], e["target"], e["target_spec"], e["kind"], e["follows"]) == ("C1", "criterion", OTHER_SPEC, "follows", "#12")
    assert e["file"] == f"docs/specs/{OTHER_SPEC}/spec.md" and e["task"] == "t3" and e["status"] == "pending"
    assert "email" in e["old"]["AC-008.1"] and "SMS" in e["new"]["AC-008.1"]
    assert e["old_lines"]["AC-008.1"] == CRITERION_OLD


def test_an_unchanged_spec_cannot_be_recorded(world):
    add_main_specs(world, 8)
    built = corrections.built_spec(world.root)
    other = next(s for s in spec.all_specs(world.root) if s.id == OTHER_SPEC)
    with pytest.raises(core.PlatformError, match="did not change on this branch"):
        corrections.record_criterion(world.root, built, other, "#12", "x", None)


def test_recorded_criteria_shows_pending_and_approved_only_ac_269_3(world):
    built, other = criterion_world(world)
    corrections.record_criterion(world.root, built, other, "#12", "r", "t3")
    seen = corrections.recorded_criteria(world.root)
    assert list(seen) == [OTHER_SPEC] and "SMS" in seen[OTHER_SPEC]["AC-008.1"]
    corrections.update(SLUG, SPEC, "C1", status="approved")
    assert OTHER_SPEC in corrections.recorded_criteria(world.root)
    corrections.update(SLUG, SPEC, "C1", status="rejected")
    assert corrections.recorded_criteria(world.root) == {}


def test_recorded_criteria_ignores_test_items(world):
    record(world)
    assert corrections.recorded_criteria(world.root) == {}


# ---------------- sync ----------------

def commit_changelog(world, *lines):
    p = world.root / "docs" / "specs" / SPEC / "spec.md"
    p.write_text(p.read_text().rstrip("\n") + "\n" + "\n".join(lines) + "\n")
    git(world.root, "add", "-A")
    git(world.root, "commit", "-qm", "docs(spec): settle")


def test_sync_marks_entries_from_committed_lines(world):
    record(world)
    record(world, text=CORRECTED + "\n# other\n")                # same file: still C1
    other = "tests/test_hooks.py"
    corrections._upsert({"repo": SLUG, "spec": SPEC, "target": "test", "file": other, "status": "pending"})
    corrections._upsert({"repo": SLUG, "spec": SPEC, "target": "test", "file": "tests/c.py", "status": "pending"})
    commit_changelog(world, "- 2026-12-23 correction C1 approved by the user: tests/test_alerts.py (sha256 " + "a" * 64 + ")",
                     "- 2026-12-23 correction C2 rejected by the user: the old value was right")
    marked = corrections.sync(world.root, SPEC)
    assert {e["id"] for e in marked} == {"C1", "C2"}
    states = {e["id"]: e for e in ledger()}
    assert states["C1"]["status"] == "approved" and states["C2"]["status"] == "rejected"
    assert states["C2"]["settle_reason"] == "the old value was right" and states["C2"]["settled_at"]
    assert states["C3"]["status"] == "pending"


def test_sync_ignores_uncommitted_lines(world):
    record(world)
    p = world.root / "docs" / "specs" / SPEC / "spec.md"
    p.write_text(p.read_text().rstrip("\n") + "\n- 2026-12-23 correction C1 approved by the user: x\n")
    assert corrections.sync(world.root, SPEC) == []
    assert ledger()[0]["status"] == "pending"


# ---------------- the follow-up line ----------------

def test_the_followup_line_is_buffered_with_the_contract_fields(monkeypatch):
    seen = []
    monkeypatch.setattr(runs, "_buffer_followups", lambda items: seen.extend(items))
    runs.correction_followup("r1", "C2", "approved", "fine")
    (line,) = seen
    assert line["followup"] == "spec-correction" and line["signature"] == "correction:C2" and line["run_id"] == "r1"
    assert (line["id"], line["status"], line["reason"]) == ("C2", "approved", "fine") and line["at"]


def test_a_followup_without_a_run_writes_nothing(monkeypatch):
    monkeypatch.setattr(runs, "_buffer_followups", lambda items: pytest.fail("written"))
    assert runs.correction_followup(None, "C1", "approved", "") is None
