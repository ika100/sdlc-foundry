"""#1236: `cplat next` in a component repo after journey 36's ship of spec 001.

1. Main's CI failed in pin-dev (HTTP 401) right after the merge, so dev still ran the old image: `cplat next` must not mark Dev
   done and offer the staging promotion; it shows a stop at Dev with the job's error. Staging is offered once dev runs the build.
2. The ship run escalated, was resumed with `cplat component ship deploy` and finished: the run is no longer listed as stopped
   (its headless session record, spec null, is not a stop of its own), no retry runs `/component:ship` without a spec id, and
   the staging promotion of a main build is not counted as a "release to promote".

The fixtures are the journey's state: the gitops model of the linked app (dev pinned to the previous build), the `gh run list`
/ `gh run view` answers of main's CI run and the run store rows of the ship run and its headless session."""
import datetime

import pytest

from support_192 import NOW
from support_193 import BuildWorld, by_label, labels

LOG_401 = ("pin-dev\tDispatch pin-dev to the system repo\t2026-12-05T12:13:33.1Z gh: Bad credentials (HTTP 401)\n"
           "pin-dev\tDispatch pin-dev to the system repo\t2026-12-05T12:13:33.2Z ##[error]Process completed with exit code 1.\n")


class _Inst:
    def __init__(self, tag):
        self.tag = tag


def _iso(minutes_ago):
    return (NOW - datetime.timedelta(minutes=minutes_ago)).strftime("%Y-%m-%dT%H:%M:%SZ")


class Journey:
    """taskboard36-api: the merge of PR #4 is main's head; dev pins `dev` (old or head), staging has no instance yet."""

    def __init__(self, tmp_path, monkeypatch, *, dev="old", ci="failure", pin_pr=None, ci_minutes_ago=1.0):
        import staging as staging_mod
        self.w = w = BuildWorld(tmp_path, monkeypatch, shape="service-python")
        w.queue()
        w.commit("a.txt", "a", "feat: health (#2)")
        self.old = w.read_head()
        w.commit("b.txt", "b", "feat: create and list tasks (#4)")
        self.head = w.read_head()
        runs_dev = {"old": self.old, "head": self.head}[dev]
        self.ci, self.pin_pr, self.ci_minutes_ago = ci, pin_pr, ci_minutes_ago

        class Model:
            def staging_promotion(self, component):
                return "manual"

            def instance(self, name, env):
                return _Inst(f"sha-{runs_dev}") if env == "dev" else None

        class Comp:
            name = "taskboard36-api"

        monkeypatch.setattr(staging_mod, "_find", lambda repo, apps, svc: ("o/gitops", "applications/tb", Comp(), Model(), "o/n"))
        real = w._gh

        def gh(args):
            a = list(args)
            if a[:2] == ["run", "list"]:
                w.gh_calls.append(a)
                assert a[a.index("--commit") + 1] == self.head
                if self.ci is None:
                    return "[]"
                done = self.ci != "in_progress"
                return ('[{"databaseId": 47518361252, "status": "%s", "conclusion": %s, "updatedAt": "%s", '
                        '"url": "https://github.com/o/n/actions/runs/47518361252", "workflowName": "ci"}]'
                        % ("completed" if done else "in_progress", f'"{self.ci}"' if done else "null", _iso(self.ci_minutes_ago)))
            if a[:2] == ["run", "view"] and "--json" in a:
                w.gh_calls.append(a)
                return ('{"jobs": [{"name": "test", "conclusion": "success", "databaseId": 1}, '
                        '{"name": "pin-dev", "conclusion": "failure", "databaseId": 2}]}')
            if a[:2] == ["run", "view"] and "--log-failed" in a:
                w.gh_calls.append(a)
                return LOG_401
            if a[:2] == ["pr", "list"] and "--head" in a and a[a.index("--head") + 1].startswith("pin/dev-"):
                w.gh_calls.append(a)
                return "[]" if self.pin_pr is None else f'[{{"number": 4, "state": "{self.pin_pr}", "url": "https://github.com/o/gitops/pull/4"}}]'
            return real(args)
        import needs
        monkeypatch.setattr(needs, "gh", gh)
        import ship as ship_mod
        real_ship = ship_mod.gh

        def ship_gh(args, *, cwd=None, check=True):
            """Spec 236: the Dev reads go through verdict.gh_json (ship.gh); the run and pin lists answer from the same fake."""
            a = list(args)
            if a[:2] == ["run", "list"] or (a[:2] == ["pr", "list"] and "--head" in a and a[a.index("--head") + 1].startswith("pin/dev-")):
                return gh(args)
            return real_ship(args, cwd=cwd, check=check)
        monkeypatch.setattr(ship_mod, "gh", ship_gh)

    def doc(self, capsys):
        return self.w.doc(capsys)


def _steps(doc):
    return {s["name"]: s["state"] for s in doc["bar"]["steps"]}


# ---------------- 1. Dev is done only when dev runs the build ----------------

def test_a_failed_pin_dev_stops_at_dev_with_the_jobs_error_and_offers_no_staging(tmp_path, monkeypatch, capsys):
    j = Journey(tmp_path, monkeypatch, dev="old", ci="failure")
    doc = j.doc(capsys)
    assert doc["build"]["deploy"]["step"] == "dev"
    assert _steps(doc)["Dev"] == "here" and _steps(doc)["Staging"] == "todo"
    assert not any(i.startswith("promote:") for i in doc["waiting"]["items"])
    assert not any("--to staging" in s for q in doc["questions"] for o in q["options"] for s in o.get("steps") or [])
    q = doc["questions"][0]
    assert q["header"] == "Dev"
    assert "pin-dev" in q["question"] and "Bad credentials (HTTP 401)" in q["question"]
    assert by_label(q, "Try again")["steps"] == ["gh run rerun 47518361252 --failed -R o/n"]
    screen = " ".join(doc["screen"].split())
    assert "can go to staging" not in screen and "Bad credentials (HTTP 401)" in screen


def test_staging_is_offered_once_dev_runs_the_build(tmp_path, monkeypatch, capsys):
    j = Journey(tmp_path, monkeypatch, dev="head", ci="success")
    doc = j.doc(capsys)
    assert doc["build"]["deploy"]["step"] == "staging"
    q = doc["questions"][0]
    assert q["header"] == "Staging" and labels(q)[0] == "Promote to Staging"


def test_while_mains_ci_runs_neither_staging_nor_a_stop_is_offered(tmp_path, monkeypatch, capsys):
    j = Journey(tmp_path, monkeypatch, dev="old", ci="in_progress")
    doc = j.doc(capsys)
    assert doc["build"]["deploy"]["step"] == "dev" and doc["build"]["deploy"]["dev"]["state"] == "deploying"
    assert not any(i.startswith(("promote:", "deploy:")) for i in doc["waiting"]["items"])


@pytest.mark.parametrize("pin_pr, minutes, stopped", [("OPEN", 30, False), (None, 1, False), (None, 30, True), ("CLOSED", 1, True)])
def test_a_green_ci_without_a_merged_pin_pr(tmp_path, monkeypatch, capsys, pin_pr, minutes, stopped):
    """GITOPS_TOKEN unset makes pin-dev a green no-op: no pin pull request comes; an open one still merges itself."""
    j = Journey(tmp_path, monkeypatch, dev="old", ci="success", pin_pr=pin_pr, ci_minutes_ago=minutes)
    doc = j.doc(capsys)
    assert doc["build"]["deploy"]["step"] == "dev"
    assert any(i.startswith("deploy:") for i in doc["waiting"]["items"]) is stopped
    assert not any(i.startswith("promote:") for i in doc["waiting"]["items"])


def test_a_merged_pin_pr_counts_as_dev_running_the_build(tmp_path, monkeypatch, capsys):
    j = Journey(tmp_path, monkeypatch, dev="old", ci="success", pin_pr="MERGED")
    assert j.doc(capsys)["build"]["deploy"]["step"] == "staging"


def test_a_head_without_a_main_ci_run_keeps_the_staging_offer(tmp_path, monkeypatch, capsys):
    """A docs-only head starts no main CI (paths-ignore): nothing tells that dev lags, so the step stays as it was. (A head
    younger than comprelease.NO_RUN_GRACE may only wait for its run: spec 236, so this head is an old one.)"""
    monkeypatch.setenv("GIT_COMMITTER_DATE", "2020-01-01T00:00:00")
    monkeypatch.setenv("GIT_AUTHOR_DATE", "2020-01-01T00:00:00")
    j = Journey(tmp_path, monkeypatch, dev="old", ci=None)
    assert j.doc(capsys)["build"]["deploy"]["step"] == "staging"


# ---------------- 2. a finished run is no stop; a retry carries its spec id ----------------

SPEC = "001-create-and-list-in-memory-tasks"


def _rows(slug):
    """The run store rows of journey 36: the escalated ship run (its PR merged later) and its headless session, spec null."""
    base = {"level": "component", "repo": slug, "children": [], "stopped_in": "deploy", "stage": "Dev", "stopped": True,
            "active": False, "failure": None, "budget": None, "activity": None}
    ship = {**base, "run_id": "20261205T120340Z-a46f4819", "kind": "ship", "spec": SPEC, "parent": None, "phase": "escalated",
            "started_at": "2026-12-05T12:03:39Z", "ended_at": "2026-12-05T12:14:02Z", "outcome": "escalated",
            "escalation": {"reason": "pin-dev got HTTP 401", "cause": "environment"}, "pr": {"number": 4, "url": "u"}}
    headless = {**base, "run_id": "20261205T120342Z-503a32e2", "kind": "headless", "spec": None, "parent": ship["run_id"],
                "phase": "escalated", "started_at": "2026-12-05T12:03:42Z", "ended_at": "2026-12-05T12:14:21Z",
                "outcome": "escalated", "escalation": None, "pr": None}
    return ship, headless


def test_the_headless_session_of_a_finished_ship_run_is_no_stop():
    import needs
    ship, headless = _rows("o/n")
    resumed = {**ship, "run_id": "20261205T143800Z-0000beef", "phase": "done", "outcome": "done", "escalation": None,
               "started_at": "2026-12-05T14:38:00Z", "ended_at": "2026-12-05T14:45:00Z"}
    assert needs._escalations([ship, headless, resumed], {}) == []
    # the parent run's own record is out of the listed window: the headless record is still no stop of its own
    assert needs._escalations([headless], {}) == []


def test_a_ship_run_without_a_spec_id_offers_no_bare_retry(tmp_path, monkeypatch, capsys):
    import needs
    ship, _ = _rows("o/n")
    orphan = {**ship, "spec": None, "pr": None}
    (item,) = needs._escalations([orphan], {})
    assert item["command"] is None
    w = BuildWorld(tmp_path, monkeypatch, shape="service-python")
    w.run_rows.append(orphan)
    doc = w.doc(capsys)
    q = next(q for q in doc["questions"] if q["id"] == item["id"])
    assert "Try again" not in labels(q)
    assert not any(s.startswith("/component:ship") for o in q["options"] for s in o.get("steps") or [])


def test_a_ship_retry_carries_the_spec_number(monkeypatch):
    import needs
    ship, _ = _rows("o/n")
    monkeypatch.setattr(needs, "_finished", lambda *a, **k: False)
    (item,) = needs._escalations([ship], {})
    assert item["command"] == "/component:ship 001"


def test_a_staging_promotion_beside_a_stop_is_no_release_to_promote(tmp_path, monkeypatch, capsys):
    j = Journey(tmp_path, monkeypatch, dev="head", ci="success")
    ship, _ = _rows(j.w.slug)
    j.w.run_rows.append({**ship, "spec": None, "pr": None})
    doc = j.doc(capsys)
    assert doc["waiting"]["group"] == "stopped" and doc["waiting"]["also"] == {"promote": 1}
    screen = " ".join(doc["screen"].split())
    assert "release to promote" not in screen and "1 build to promote to staging" in screen


# ---------------- 2. `cplat component ship deploy` on an escalated run resumes it ----------------

from test_autoissue import clk, tr, ai  # noqa: E402,F401  (fixtures)
from test_runs import clock as run_clock, mem, store, stored  # noqa: E402,F401  (fixtures)
from test_ship_checks import gh  # noqa: E402,F401  (fixture)
from test_smoke_091_run import FakeDevbox  # noqa: E402
from test_smoke_091_ship import PASS_ALL, World as ShipWorld, repo  # noqa: E402,F401  (fixtures)


@pytest.fixture()
def ship_world(repo, gh, store, tr, tmp_path, monkeypatch):  # noqa: F811
    return ShipWorld(repo, gh, store, tr, FakeDevbox(tmp_path, monkeypatch), monkeypatch)


def test_deploy_after_an_escalation_finishes_the_run_as_done(ship_world, capsys):
    import ship
    ship_world.install()
    st = ship.escalate(ship_world.repo, "pin-dev got HTTP 401 Bad credentials; rerun the failed job, then cplat component ship deploy",
                       "environment")
    escalated = st["run_id"]
    assert stored(ship_world.store)[-1]["outcome"] == "escalated"
    ship_world.fake.script([PASS_ALL])
    assert ship_world.deploy() == 0
    st = ship.load_state(ship_world.repo)
    assert st["phase"] == "done" and not st.get("escalated")
    last = stored(ship_world.store)[-1]
    assert last["outcome"] == "done" and last["resumes"] == escalated and last["run_id"] != escalated
    assert "ESCALATED" not in ship.describe(st, ship_world.repo)
