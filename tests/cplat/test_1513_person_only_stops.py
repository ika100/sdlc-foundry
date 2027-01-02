"""#1513: the system ship never answers a stop that needs the person's own word, never answers the same stop twice, and a repo
never lands a branch that takes the last test from a criterion of a built spec.

Journey 50: the driver answered `cplat spec test-diff --approve ...?: yes` ten times in 17 minutes; every repo session refused
it; the repo then landed with spec 001's tests retagged to spec 002 and spec 001 untraced on main.
"""
import pytest

import appship_sched
import land_trace
import ship
import testdiff_defer
from test_186_system_ship import api_and_worker, next_json, spawned, w  # noqa: F401  (fixtures)
from test_ship import git, repo  # noqa: F401  (repo is a fixture)
from test_ship_checks import gh  # noqa: F401  (fixture)

# the j50 stops, as the repo sessions wrote them
J50_RETAG = ("tests/test_tasks.py: frozen acceptance test change refused (criterion ids changed: AC-001.4, AC-001.6); spec 001 trace "
             "is broken (AC-001.4 and AC-001.6 have no test) after three tests were retagged to AC-002.7")
J50_AGAIN = ("tests/test_tasks.py: --defer refused again (criterion ids changed: AC-001.4, AC-001.6) even with the system ship answer "
             "applied; spec 001 trace stays broken, so the person must approve the retag with --approve or amend spec 001/002")
APPROVE_Q = {"text": "Approve the tag-only retag of tests/test_tasks.py with cplat spec test-diff --approve tests/test_tasks.py?",
             "suggested": "yes"}


# ---------------- a stop only the person settles is never resumed ----------------

@pytest.mark.parametrize("reason, question", [
    ("the retag is refused: --approve needs the user", "Approve the retag via cplat spec test-diff --approve tests/x.py?"),
    (J50_RETAG, "Apply the proposed change to tests/test_tasks.py?"),
    ("AC-002.7 is missing from the approved spec", "Amend spec 002 via /component:spec --amend 002 with a guard criterion?"),
    ("the spec changed", "Approve spec 003 with cplat spec approve 003?"),
], ids=["test-diff-approve", "refused-ids", "spec-amend", "spec-approve"])
@pytest.mark.parametrize("env, expected", [({}, "ask"), ({"CPLAT_HEADLESS": "1"}, "hold")])
def test_a_suggested_answer_to_a_stop_only_the_person_settles_is_never_taken(monkeypatch, reason, question, env, expected):
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    qs = [{"text": question, "suggested": "yes"}]
    assert appship_sched.person_only(reason, qs)
    assert appship_sched.settle("decision", qs, reason, []) == expected


def test_a_refusal_an_answer_can_settle_is_still_resumed():
    reason = "tests/test_alert.py: frozen acceptance test change refused (assertion lines changed (no answer names this file))"
    qs = [{"text": "Apply the proposed change to tests/test_alert.py: the value cannot be produced?",
           "suggested": "yes, apply it as a deferred approval"}]
    assert appship_sched.person_only(reason, qs) is None
    assert appship_sched.settle("decision", qs, reason, []) == "resume"


def test_the_next_action_says_the_stop_is_the_persons_and_does_not_resume(w):
    api_and_worker(w, escalated=J50_RETAG, questions=[APPROVE_Q])
    ans = next_json(w)["answer"]
    assert ans["do"] == "ask"
    assert "only the person settles this" in ans["person"]


# ---------------- the same stop is answered once ----------------

def test_a_stop_that_comes_back_after_an_answer_is_not_answered_again(monkeypatch):
    qs = [{"text": "Re-add the AC-001.x tags to the three tests?", "suggested": "yes"}]
    first = [{"reason": J50_RETAG, "text": "yes"}]
    assert appship_sched.repeated(J50_AGAIN, first)                  # reworded, same file
    assert appship_sched.settle("decision", qs, "spec 001 trace broken after the retag", []) == "resume"
    assert appship_sched.settle("decision", qs, J50_RETAG + " (again)", first) == "ask"
    monkeypatch.setenv("CPLAT_HEADLESS", "1")
    assert appship_sched.settle("decision", qs, J50_RETAG + " (again)", first) == "hold"


def test_a_different_stop_after_an_answer_is_still_resumed():
    qs = [{"text": "Which store holds the alerts?", "suggested": "redis"}]
    first = [{"reason": "tests/test_tasks.py: the red check stays non-zero", "text": "keep them green"}]
    assert not appship_sched.repeated("which cache backs the sessions: redis or memcached?", first)
    assert appship_sched.settle("decision", qs, "which cache backs the sessions: redis or memcached?", first) == "resume"


def test_the_driver_resumes_a_repeated_stop_once_then_asks(w, spawned):
    qs = [{"text": "Re-add the AC-001.x tags to the three tests?", "suggested": "yes"}]
    api_and_worker(w, escalated=J50_RETAG.replace("frozen acceptance test change refused", "retag needed"), questions=qs)
    nxt = next_json(w)
    assert nxt["answer"]["do"] == "resume"
    assert w.app("repo", "resume", "shop-api", "--answer", "yes").rc == 0
    from test_155_repo_sessions import running
    running(w, "shop-api", "build", escalated="tests/test_tasks.py: the retag is still not accepted", cause="decision",
            questions=qs)
    assert w.app("repo", "result", "shop-api").rc == 1
    ans = next_json(w)["answer"]
    assert ans["do"] == "ask" and "same stop came back" in ans["person"]


# ---------------- the refused --defer suggests an answer only when one can help ----------------

def test_a_refusal_no_answer_can_settle_suggests_nothing_and_names_the_persons_approval():
    sha = "ab" * 32
    line = testdiff_defer.escalate_hint("tests/test_tasks.py", "criterion ids changed: ['AC-001.4']", "the retag", "+3/-3 lines",
                                        sha, "12-14")
    assert ("--question 'Approve this change of tests/test_tasks.py, lines 12-14 (criterion ids changed: [’AC-001.4’]; "
            "the retag; +3/-3 lines; sha256 " + sha[:12] + ")? (suggested: approve)'") in line
    assert appship_sched.person_only(line, [])     # the coordinator never takes the question's suggestion


def test_the_refusal_an_answer_settles_keeps_its_suggestion():
    line = testdiff_defer.escalate_hint("tests/t.py", "assertion lines changed (no answer names this file)", "why", "+1/-1 lines")
    assert line.endswith("(suggested: yes, apply it as a deferred approval)'")


# ---------------- land never merges a branch that untraces a built spec ----------------

def built_spec(repo, test_text):
    """Spec 001 done, its tests on origin/main; returns the test file."""
    src = repo / "docs" / "specs" / "007-price-alerts" / "spec.md"
    d = repo / "docs" / "specs" / "001-old-alerts"
    d.mkdir(parents=True)
    (d / "spec.md").write_text(src.read_text().replace("007", "001").replace("price-alerts", "old-alerts")
                               .replace("status: approved", "status: done"))
    t = repo / "tests" / "test_old.py"     # the spec's shape is service-python: tests/**/*.py
    t.parent.mkdir(exist_ok=True)
    t.write_text(test_text)
    git(repo, "add", "-A")
    git(repo, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "spec 001 built")
    git(repo, "update-ref", "refs/remotes/origin/main", "HEAD")
    return t


BOTH = "def test_a():  # AC-001.1\n    pass\n\n\ndef test_b():  # AC-001.2\n    pass\n"


def test_lost_names_the_criteria_a_branch_untraces(repo):
    t = built_spec(repo, BOTH)
    assert land_trace.lost(repo) == []
    t.write_text(BOTH.replace("AC-001.2", "AC-007.2"))
    assert land_trace.lost(repo) == ["001-old-alerts: AC-001.2"]


# ---------------- #1843: only the branch's own loss counts, not what main gained since the branch point ----------------

def _commit(repo, msg):
    git(repo, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qam", msg)


def test_a_test_main_gained_after_the_branch_point_is_not_lost(repo):
    built_spec(repo, "def test_a():\n    pass\n")                       # spec 001: no test names its ids at the branch point
    git(repo, "checkout", "-qb", "feature/x")
    git(repo, "checkout", "-q", "-")
    (repo / "tests" / "test_sample.py").write_text("IDS = ['AC-001.1', 'AC-001.2']\n")   # main gains a test naming them
    git(repo, "add", "-A")
    _commit(repo, "main gains a sample")
    git(repo, "update-ref", "refs/remotes/origin/main", "HEAD")
    git(repo, "checkout", "-q", "feature/x")
    assert land_trace.lost(repo) == []


def test_a_retag_is_still_lost_when_main_has_moved(repo):
    t = built_spec(repo, BOTH)
    git(repo, "checkout", "-qb", "feature/x")
    t.write_text(BOTH.replace("AC-001.2", "AC-007.2"))
    _commit(repo, "retag")
    git(repo, "checkout", "-q", "-")
    (repo / "tests" / "test_other.py").write_text("def test_o():\n    pass\n")
    git(repo, "add", "-A")
    _commit(repo, "main moves")
    git(repo, "update-ref", "refs/remotes/origin/main", "HEAD")
    git(repo, "checkout", "-q", "feature/x")
    assert land_trace.lost(repo) == ["001-old-alerts: AC-001.2"]


def test_a_criterion_untraced_on_main_already_is_not_the_branchs(repo):
    t = built_spec(repo, BOTH.replace("  # AC-001.2", ""))
    assert land_trace.lost(repo) == []
    t.write_text(t.read_text() + "\n")
    assert land_trace.lost(repo) == []


def test_land_does_not_merge_and_escalates_when_a_built_spec_loses_its_last_test(repo, gh):
    t = built_spec(repo, BOTH)
    ship.start(repo, "7", True)
    git(repo, "checkout", "-qb", "feature/007-price-alerts")
    t.write_text(BOTH.replace("AC-001.2", "AC-007.2"))   # a session of spec 007 retags a test of the built spec 001
    git(repo, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qam", "retag")
    body = repo / ".git" / "PR_BODY.md"
    body.write_text("## Summary\n")
    ship.open_pr(repo, "feat(alerts): price alerts", body)
    ok, lines = ship.land(repo, timeout=3600, interval=20)
    assert not ok and gh.merges == []
    assert lines[0].startswith("NOT MERGED: ") and "001-old-alerts: AC-001.2" in lines[0]
    st = ship.load_state(repo)
    assert st["cause"] == "decision" and "001-old-alerts: AC-001.2" in st["escalated"]
    assert [q["suggested"] for q in st["questions"]] == [None]
    assert appship_sched.person_only(st["escalated"], st["questions"])
