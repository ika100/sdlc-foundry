"""Spec 279, t1: unit tests of scripts/cplat/gitops_cover.py (PR facts, covers check, record, checkout root)."""
import hashlib
import json
from pathlib import Path

import pytest

import core
import gitops_cover as gc
import ship
from core import PlatformError

URL = "https://github.com/acme/shop-gitops/pull/12"
TASK = {"id": "g1", "repo": "acme/shop-gitops", "order": "before-merge", "files": ["applications/shop/services.yaml"]}


def pr(files=("applications/shop/services.yaml",), *, slug="acme/shop-gitops", base="main", default="main", state="OPEN"):
    return gc.PrFacts(url=f"https://github.com/{slug}/pull/1", host="github.com", slug=slug, number=1, state=state,
                      is_draft=False, base=base, default_branch=default, files=tuple(files))


def test_parse_splits_a_pr_url_and_refuses_anything_else():
    assert gc.parse(URL + "/") == ("github.com", "acme/shop-gitops", 12)
    with pytest.raises(PlatformError, match="is not a pull request URL"):
        gc.parse("https://github.com/acme/shop-gitops/issues/12")


def test_covers_when_the_file_is_changed():
    assert gc.reasons(TASK, pr()) == []


def test_other_repo_gives_only_that_reason_case_insensitive():
    assert gc.reasons(TASK, pr(slug="acme/other")) == ["it is in acme/other, not in the task's repo acme/shop-gitops"]
    assert gc.reasons(TASK, pr(slug="ACME/Shop-GitOps")) == []


def test_base_closed_and_missing_file_are_listed_in_order():
    got = gc.reasons(TASK, pr(files=["x"], base="dev", state="CLOSED"))
    assert got == ["it targets dev, not main", "it was closed without merging",
                   "it does not change applications/shop/services.yaml"]


def test_folder_entries_and_dot_slash_match_by_prefix():
    task = {**TASK, "files": ["./applications/shop/"]}
    assert gc.reasons(task, pr(files=["applications/shop/services.yaml"])) == []
    assert gc.reasons(task, pr(files=["applications/shopping/a.yaml"])) == ["it does not change applications/shop"]


def test_a_renamed_or_removed_file_counts_through_its_previous_name(monkeypatch):
    calls = []

    def fake(args, *, cwd, check=True):
        calls.append(args)
        if args[:2] == ["pr", "view"]:
            return json.dumps({"state": "OPEN", "isDraft": True, "baseRefName": "main"})
        if args[0] == "api":
            return "new/name.yaml\napplications/shop/services.yaml\n"
        return "main\n"
    monkeypatch.setattr(ship, "gh", fake)
    f = gc.facts(URL, Path("."))
    assert f.is_draft and f.default_branch == "main" and gc.reasons(TASK, f) == []
    api = next(c for c in calls if c[0] == "api")
    assert "--paginate" in api and "--hostname" not in api


def test_a_ghe_host_is_passed_to_the_files_call(monkeypatch):
    calls = []
    monkeypatch.setattr(ship, "gh", lambda args, *, cwd, check=True: calls.append(args) or (
        json.dumps({"state": "OPEN", "isDraft": False, "baseRefName": "main"}) if args[:2] == ["pr", "view"] else ""))
    gc.facts("https://ghe.example.com/acme/shop-gitops/pull/3", Path("."))
    api = next(c for c in calls if c[0] == "api")
    assert api[1:3] == ["--hostname", "ghe.example.com"]


def test_system_prs_lists_joint_then_system_repos_without_duplicates():
    pst = {"joint_pr": "J", "repos": {"a": {"shape": "system", "pr": "J"}, "b": {"shape": "system", "pr": "B"},
                                      "c": {"shape": "service-python", "pr": "C"}}}
    assert gc.system_prs(pst) == ["J", "B"]


def _linked(monkeypatch, pst, *, joint=False):
    monkeypatch.setattr("appship_state.load_state", lambda d: pst)
    return {"product": {"dir": "/sys", **({"joint": True} if joint else {})}}


def test_passed_on_order_duplicates_and_without_link(monkeypatch):
    monkeypatch.setattr(ship, "service_name", lambda repo: "svc")
    pst = {"joint_pr": "J", "repos": {"svc": {"gitops_prs": ["P", "J", "P"]}}}
    st = _linked(monkeypatch, pst)
    assert gc.passed_on(Path("."), st) == [("J", "system-ship"), ("P", "person")]
    assert gc.passed_on(Path("."), {}) == []
    assert gc.opened_by(st, "J") == "system-ship" and gc.opened_by(st, "P") == "person"


def test_record_sets_with_system_only_for_a_joint_run_and_marks_merged(monkeypatch):
    st = _linked(monkeypatch, {"joint_pr": URL}, joint=True)
    e = gc.record(st, TASK, pr(state="MERGED"), "system-ship")
    assert e["with_system"] is False or e["pr"] != URL    # the facts' own url differs from URL
    assert e["merged"] is True and e["recorded"] is True and "branch" not in e
    facts = gc.PrFacts(**{**pr().__dict__, "url": URL})
    e = gc.record(st, TASK, facts, "system-ship")
    assert e["with_system"] is True and "merged" not in e and st["gitops"]["g1"] is e
    st2 = _linked(monkeypatch, {"joint_pr": URL}, joint=False)
    assert gc.record(st2, TASK, facts, "person")["with_system"] is False


def test_gitops_root_is_below_the_state_home_and_per_git_dir(tmp_path, monkeypatch):
    import subprocess
    subprocess.run(["git", "init", "-q", str(tmp_path / "clone")], check=True)
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "xdg"))
    key = hashlib.sha1(str(core.git_dir(tmp_path / "clone")).encode()).hexdigest()[:10]
    root = gc.gitops_root(tmp_path / "clone")
    assert root == tmp_path / "xdg" / "sdlc-foundry" / "gitops" / f"clone-{key}" and not root.exists()
