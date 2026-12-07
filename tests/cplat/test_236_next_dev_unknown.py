"""Spec 236 (#1263), AC-236.6 (and the `cplat next` part of AC-236.4): the Dev step of `cplat next` is never done, and no staging
promotion is offered, when its source cannot be read or its job is still running; an unreadable source shows
`unknown: <reason>` with `cplat next` as the re-check and is listed under `unavailable`.

Contract: design.md, "`cplat next` dev state (t6)". Fixtures: the #1236 journey of `test_next_dev_pin_1236`."""
import pytest

import core
import needs
import ship
from test_next_dev_pin_1236 import Journey, _steps  # noqa: F401  (helpers)


def broken(monkeypatch, journey, *, only):
    """Make the gh reads whose argument start is `only` ("run list" or "pr list") fail with HTTP 502, through both gh seams."""
    inner = needs.gh

    def failing(args, *a, **k):
        if " ".join(args[:2]) == only:
            ship.GH_ERRORS[only] = "HTTP 502: Bad Gateway"
            raise core.PlatformError("HTTP 502: Bad Gateway")
        return inner(args)
    monkeypatch.setattr(needs, "gh", failing)
    real_ship = ship.gh

    def ship_gh(args, *, cwd=None, check=True):
        if " ".join(args[:2]) == only:
            ship.GH_ERRORS[only] = "HTTP 502: Bad Gateway"
            return ""
        return real_ship(args, cwd=cwd, check=check)
    monkeypatch.setattr(ship, "gh", ship_gh)


@pytest.mark.parametrize("only, ci, pin_pr", [("run list", "success", None), ("pr list", "success", None)])
def test_an_unreadable_dev_source_shows_dev_unknown_and_offers_no_staging_ac_236_6(  # AC-236.6, AC-236.7
        tmp_path, monkeypatch, capsys, only, ci, pin_pr):
    j = Journey(tmp_path, monkeypatch, dev="old", ci=ci, pin_pr=pin_pr, ci_minutes_ago=30)
    broken(monkeypatch, j, only=only)
    doc = j.doc(capsys)
    deploy = (doc.get("build") or {}).get("deploy")
    assert deploy is not None, "build.deploy is missing for an unreadable dev source"
    dev = deploy.get("dev")
    assert dev is not None, "deploy.dev is missing for an unreadable dev source"
    assert deploy["step"] == "dev"
    assert dev["state"] == "unknown" and "502" in dev["reason"] and dev["command"] == "cplat next" and dev["url"] is None
    assert _steps(doc)["Dev"] == "here" and _steps(doc)["Staging"] == "todo"
    assert not any(i.startswith("promote:") for i in doc["waiting"]["items"])
    assert not any("--to staging" in s for q in doc["questions"] for o in q["options"] for s in o.get("steps") or [])
    screen = " ".join(doc["screen"].split())
    assert "can go to staging" not in screen and "unknown: " in screen


def test_an_unreadable_source_is_listed_under_unavailable_ac_236_6(tmp_path, monkeypatch, capsys):  # AC-236.6
    j = Journey(tmp_path, monkeypatch, dev="old", ci="success", ci_minutes_ago=30)
    broken(monkeypatch, j, only="run list")
    doc = j.doc(capsys)
    named = [u for u in doc["unavailable"] if u["source"] == "dev"]
    assert len(named) == 1 and named[0]["kinds"] == ["promote"] and "502" in named[0]["error"]


def test_the_dev_item_still_shows_with_the_unknown_reason_and_recheck_ac_236_6(tmp_path, monkeypatch, capsys):  # AC-236.6
    j = Journey(tmp_path, monkeypatch, dev="old", ci="success", ci_minutes_ago=30)
    broken(monkeypatch, j, only="run list")
    doc = j.doc(capsys)
    q = doc["questions"][0]
    assert q["header"] == "Dev" and "unknown: " in q["question"]
    steps = [s for o in q["options"] for s in o.get("steps") or []]
    assert "cplat next" in steps


def test_a_readable_source_is_not_listed_as_unavailable_ac_236_6(tmp_path, monkeypatch, capsys):  # AC-236.6
    j = Journey(tmp_path, monkeypatch, dev="old", ci="failure")
    doc = j.doc(capsys)
    assert all(u["source"] != "dev" for u in doc["unavailable"])
    assert doc["build"]["deploy"]["dev"]["state"] != "unknown"


def test_a_running_dev_job_is_read_by_the_full_sha_and_is_not_done_ac_236_4(tmp_path, monkeypatch, capsys):  # AC-236.4, AC-236.6
    j = Journey(tmp_path, monkeypatch, dev="old", ci="in_progress")
    broken(monkeypatch, j, only="pr list")
    doc = j.doc(capsys)
    assert doc["build"]["deploy"]["step"] == "dev" and _steps(doc)["Dev"] != "done"
    assert not any(i.startswith("promote:") for i in doc["waiting"]["items"])
    assert doc["build"]["deploy"]["dev"]["state"] in {"deploying", "unknown"}
    assert any(c[:2] == ["run", "list"] and len(c[c.index("--commit") + 1]) == 40 for c in j.w.gh_calls)
    assert [u["error"] for u in doc["unavailable"] if u["source"] == "dev"] == [] or doc["build"]["deploy"]["dev"]["state"] == "unknown"
