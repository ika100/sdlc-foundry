"""#1311: a fix task for a reopened issue carries the comments since the last close; a changelog-only fix PR is not landed."""
import json

import dispatch_units as du
from support_176 import load

NOTE = "Triage: flaky\n\nClass: bug, priority P1.\nExpected result: stable"


def c(login, body, at):
    return {"author": {"login": login}, "body": body, "createdAt": at}


ISSUE = {"number": 7, "title": "flaky", "body": "b", "comments": [
    c("maint", NOTE, "2026-12-01T00:00:00Z"),
    c("maint", "still fails: 388 s", "2026-12-07T00:00:00Z"),
    c("maint", "before the close", "2026-12-02T00:00:00Z")]}


def test_a_reopened_issue_task_has_the_comments_since_the_close():
    task = load("triage_task").task_for(ISSUE, lambda login: True, {"closed_at": "2026-12-05T00:00:00Z", "fix": "commit abc"})
    assert "REOPENED" in task and "commit abc" in task and "still fails: 388 s" in task and "before the close" not in task


def test_an_issue_never_closed_has_no_reopen_part():
    assert "REOPENED" not in load("triage_task").task_for(ISSUE, lambda login: True, None)


def test_reopened_reads_the_last_close_event(monkeypatch):
    events = [{"event": "closed", "created_at": "2026-12-03T00:00:00Z"}, {"event": "reopened", "created_at": "2026-12-04T00:00:00Z"},
              {"event": "closed", "created_at": "2026-12-05T00:00:00Z", "commit_id": "0123456789abcdef"}]
    monkeypatch.setattr(du, "gh", lambda args, *, cwd: json.dumps(events))
    assert du._reopened(".", "a/b", 7) == {"closed_at": "2026-12-05T00:00:00Z", "fix": "commit 0123456789"}
    monkeypatch.setattr(du, "gh", lambda args, *, cwd: "[]")
    assert du._reopened(".", "a/b", 7) is None


def test_changelog_only_pr_is_detected(monkeypatch):
    def files(*paths):
        monkeypatch.setattr(du, "gh", lambda args, *, cwd: json.dumps({"files": [{"path": p} for p in paths]}))
        return du._changelog_only(".", "u")
    assert files("docs/changelog.d/1-x.fixed.md") is True
    assert files("docs/changelog.d/1-x.fixed.md", "scripts/cplat/x.py") is False
    assert files() is False
