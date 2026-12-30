"""Unit tests of `onesession`: the brief, status and the stop of `end` (spec 292, t6)."""
import json

import cplat
import onesession
import spec
from support_292 import SID, World, build_commit, git, make_repo, mark


def run(capsys, *argv):
    capsys.readouterr()
    rc = cplat.main(["component", "build", "one-session", *argv])
    cap = capsys.readouterr()
    return rc, cap.out, cap.err


def test_the_brief_for_a_build_names_pr_open_and_ends_with_next(tmp_path, monkeypatch):
    repo = make_repo(tmp_path, monkeypatch, n=2)
    text = onesession.brief(spec.find(repo, SID), ship=False)
    assert "cplat pr open --spec 007-price-alerts" in text and "cplat component ship pr" not in text  # interface: the command line the brief names
    assert text.splitlines()[-1].startswith("next: ") and "one-session submit 007" in text.splitlines()[-1]


def test_the_brief_for_a_ship_names_the_ship_pr_command(tmp_path, monkeypatch):
    repo = make_repo(tmp_path, monkeypatch)
    text = onesession.brief(spec.find(repo, SID), ship=True)
    assert "cplat component ship pr" in text and "cplat pr open" not in text  # interface: the command line the brief names


def test_the_brief_holds_a_design_contract_when_there_is_one(tmp_path, monkeypatch):
    repo = make_repo(tmp_path, monkeypatch)
    (repo / "docs" / "specs" / SID / "design.md").write_text("# Design\n\n## Contract\n\ndef alert(rule): ...\n\n## Other\n\nno\n")
    text = onesession.brief(spec.find(repo, SID), ship=False)
    assert "def alert(rule)" in text and "no\n" not in text


def test_status_json_of_a_fresh_build(tmp_path, monkeypatch, capsys):
    repo = make_repo(tmp_path, monkeypatch)
    World(tmp_path, monkeypatch, repo)
    mark(repo)
    rc, out, err = run(capsys, "status", SID, "--json")
    data = json.loads(out)
    assert rc == 0 and data["path"] == "one-session" and data["rounds"] == 0 and data["cap"] == 3
    assert data["outcome"] is None and data["review_current"] is False and data["stop"] is None
    assert data["head"] == git(repo, "rev-parse", "HEAD")


def test_status_text_names_the_rounds(tmp_path, monkeypatch, capsys):
    repo = make_repo(tmp_path, monkeypatch)
    World(tmp_path, monkeypatch, repo)
    mark(repo, rounds=2)
    rc, out, err = run(capsys, "status", SID)
    assert rc == 0 and "rounds 2 of 3" in out


def test_end_records_the_stop_once_and_stays_silent_afterwards(tmp_path, monkeypatch, capsys):
    repo = make_repo(tmp_path, monkeypatch)
    World(tmp_path, monkeypatch, repo)
    mark(repo)
    build_commit(repo, tests_for=[1])
    rc, out, _ = run(capsys, "end", SID, "--reason", "budget")
    assert rc == 4 and "missing: AC-007.2" in out
    rc, out, _ = run(capsys, "end", SID, "--reason", "budget")
    assert rc == 0 and out == ""
    data = json.loads(run(capsys, "status", SID, "--json")[1])
    assert data["outcome"] == "stopped" and "AC-007.2" in data["stop"]["reason"]


def test_a_bad_budget_option_is_refused_before_anything_changes(tmp_path, monkeypatch, capsys):
    repo = make_repo(tmp_path, monkeypatch)
    World(tmp_path, monkeypatch, repo)
    head = git(repo, "rev-parse", "HEAD")
    try:
        run(capsys, "start", SID, "--budget", "nope=1")
    except Exception as e:  # noqa: BLE001
        assert "--budget" in str(e)
    assert git(repo, "rev-parse", "HEAD") == head and git(repo, "rev-parse", "--abbrev-ref", "HEAD") == "main"
