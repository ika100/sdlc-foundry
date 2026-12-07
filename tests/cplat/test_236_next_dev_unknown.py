"""Spec 236 (#1263), AC-236.6 (and the `cplat next` part of AC-236.4): the Dev step of `cplat next` is never done, and no staging
promotion is offered, when its source cannot be read or its job is still running; an unreadable source shows
`unknown: <reason>` with `cplat next` as the re-check and is listed under `unavailable`.

Contract: design.md, "`cplat next` dev state (t6)". Fixtures: the #1236 journey of `test_next_dev_pin_1236`."""
import json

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
    doc = j.doc(capsys)
    deploy = doc["build"]["deploy"]
    assert deploy["step"] == "dev" and deploy["dev"]["state"] == "deploying" and _steps(doc)["Dev"] != "done"
    assert _steps(doc)["Staging"] == "todo"
    assert not any(i.startswith("promote:") for i in doc["waiting"]["items"])
    assert not any("--to staging" in s for q in doc["questions"] for o in q["options"] for s in o.get("steps") or [])
    assert any(c[:2] == ["run", "list"] and len(c[c.index("--commit") + 1]) == 40 for c in j.w.gh_calls)
    assert all(u["source"] != "dev" for u in doc["unavailable"])


def test_a_young_head_without_a_run_yet_is_deploying_not_done_ac_236_6(tmp_path, monkeypatch, capsys):  # AC-236.6
    """GitHub creates the run a moment after the push: a head younger than comprelease.NO_RUN_GRACE with no run is `deploying`."""
    j = Journey(tmp_path, monkeypatch, dev="old", ci=None)          # the head was committed a moment ago
    doc = j.doc(capsys)
    deploy = doc["build"]["deploy"]
    assert deploy["step"] == "dev" and deploy["dev"]["state"] == "deploying" and _steps(doc)["Dev"] != "done"
    assert not any(i.startswith("promote:") for i in doc["waiting"]["items"])


def test_an_old_head_without_a_run_is_a_docs_only_commit_and_keeps_staging_ac_236_6(tmp_path, monkeypatch, capsys):  # AC-236.6
    monkeypatch.setenv("GIT_COMMITTER_DATE", "2020-01-01T00:00:00")
    monkeypatch.setenv("GIT_AUTHOR_DATE", "2020-01-01T00:00:00")
    j = Journey(tmp_path, monkeypatch, dev="old", ci=None)
    doc = j.doc(capsys)
    assert doc["build"]["deploy"]["step"] == "staging"


def test_an_unreadable_dev_tag_makes_dev_unknown_not_done_ac_236_6(tmp_path, monkeypatch, capsys):  # AC-236.6
    """Dev's tag is a short sha, so resolving it asks GitHub; when that read fails the Dev step is unknown."""
    import staging
    from test_next_dev_pin_1236 import _Inst
    j = Journey(tmp_path, monkeypatch, dev="old", ci="success", ci_minutes_ago=30)
    short = j.old[:7]

    class Model:
        def staging_promotion(self, component):
            return "manual"

        def instance(self, name, env):
            return _Inst(f"sha-{short}") if env == "dev" else None

    class Comp:
        name = "taskboard36-api"
    monkeypatch.setattr(staging, "_find", lambda repo, apps, svc: ("o/gitops", "applications/tb", Comp(), Model(), "o/n"))

    def failing(args, *a, **k):
        if args[0] == "api" and "/commits/" in args[1]:
            ship.GH_ERRORS["api"] = "HTTP 502: Bad Gateway"
            raise core.PlatformError("HTTP 502: Bad Gateway")
        return real_staging_gh(args, *a, **k)
    real_staging_gh = staging.gh
    monkeypatch.setattr(staging, "gh", failing, raising=False)
    real_ship = ship.gh

    def ship_gh(args, *, cwd=None, check=True):
        if args[0] == "api" and "/commits/" in args[1]:
            ship.GH_ERRORS["api"] = "HTTP 502: Bad Gateway"
            return ""
        return real_ship(args, cwd=cwd, check=check)
    monkeypatch.setattr(ship, "gh", ship_gh)
    doc = j.doc(capsys)
    deploy = doc["build"]["deploy"]
    assert deploy["step"] == "dev" and deploy["dev"]["state"] == "unknown" and "502" in deploy["dev"]["reason"]
    assert _steps(doc)["Dev"] == "here"
    assert not any(i.startswith("promote:") for i in doc["waiting"]["items"])
    assert [u["source"] for u in doc["unavailable"] if u["source"] == "dev"] == ["dev"]


def test_the_dev_state_reads_the_captured_run_and_pin_lists_ac_236_7(tmp_path, monkeypatch, capsys):  # AC-236.7, AC-236.6
    import gate_samples
    import nextbuild
    runs = gate_samples.load_json("main-run-list.json")
    prs = gate_samples.load_json("pin-pr-list.json")
    j = Journey(tmp_path, monkeypatch, dev="old", ci="success", ci_minutes_ago=30)
    inner = needs.gh

    def gh(args):
        a = list(args)
        if a[:2] == ["run", "list"]:
            return json.dumps(runs)
        if a[:2] == ["pr", "list"] and "--head" in a and a[a.index("--head") + 1].startswith("pin/dev-"):
            return json.dumps(prs)
        return inner(args)
    monkeypatch.setattr(needs, "gh", gh)
    doc = j.doc(capsys)
    deploy = doc["build"]["deploy"]
    assert all(u["source"] != "dev" for u in doc["unavailable"]), "both captured lists were read"
    pr_state = str((prs[0] if prs else {}).get("state") or "").upper()
    if any(r.get("conclusion") in nextbuild.FAILED for r in runs):
        want = "stopped"
    elif any(r.get("status") != "completed" for r in runs):
        want = "deploying"
    else:
        want = {"MERGED": None, "OPEN": "deploying", "CLOSED": "stopped"}.get(pr_state, "either")
    if want is None:
        assert deploy["step"] == "staging" and deploy["dev"] is None
    else:
        assert deploy["step"] == "dev" and (deploy["dev"]["state"] in {"deploying", "stopped"} if want == "either"
                                            else deploy["dev"]["state"] == want)
