"""#1922: a stopped spec of the dispatch -> headless -> ship chain is one item; an answered or replaced fix attempt is none."""
import json

import dispatch_state
import needs
import runs
from test_needs_dispatch_scope import SLUG, doc_of, kind, repo, unit_run  # noqa: F401  (repo is a fixture)


def chain(spec, reason="tests keep failing"):
    """The three real records of a dispatcher unit that ran a ship in a headless session."""
    d = runs.start("dispatch", repo=SLUG, spec=spec)
    h = runs.start("headless", repo=SLUG, parent=d)
    s = runs.start("ship", repo=SLUG, spec=spec, parent=h)
    runs.phase(s, "build")
    runs.finish(s, "escalated", escalation={"reason": reason, "cause": "code"})
    runs.finish(h, "escalated", escalation={"reason": reason, "cause": "code", "run": s})
    runs.finish(d, "escalated", escalation={"reason": reason, "cause": "code", "run": s})
    return s


def test_a_stopped_spec_of_the_chain_is_listed_once(repo, capsys):
    d, _ = repo
    a, b = chain("278-x"), chain("282-y")
    items = kind(doc_of(d, capsys), "escalation")
    assert sorted(i["object"]["run_id"] for i in items) == sorted([a, b])
    assert {i["object"]["spec"] for i in items} == {"278-x", "282-y"}


def test_a_skipped_spec_of_the_chain_is_not_listed(repo, capsys):
    d, _ = repo
    chain("278-x")
    dispatch_state.skip(SLUG, "spec-278", "decided: later")
    assert kind(doc_of(d, capsys), "escalation") == []


def test_a_fix_attempt_answered_is_not_listed(repo, capsys, monkeypatch):
    d, fake = repo
    unit_run(7)
    unit_run(8)

    def gh(args):
        if args[:2] == ["issue", "view"]:      # 7 lost `needs-decision` through `cplat dispatch answer`, 8 still has it
            return json.dumps({"state": "OPEN", "labels": [] if args[2] == "7" else [{"name": "needs-decision"}]})
        return fake(args)

    monkeypatch.setattr(needs, "gh", gh)
    assert [e["object"]["issue"] for e in kind(doc_of(d, capsys), "escalation")] == [8]


def test_a_fix_attempt_replaced_by_a_newer_one_is_not_listed(repo, capsys):
    d, _ = repo
    old = runs.start("dispatch", repo=SLUG, run_id="20200101T000000Z-aaaaaaaa", started_at="2020-01-01T00:00:00Z")   # ids sort by start
    runs.finish(old, "escalated", escalation={"reason": "tests keep failing", "cause": "code"},
                fields={"issue": {"repo": SLUG, "number": 7, "url": f"https://github.com/{SLUG}/issues/7"}})
    newest = unit_run(7)
    assert [e["object"]["run_id"] for e in kind(doc_of(d, capsys), "escalation")] == [newest]
