"""Spec 250 acceptance tests: `system wait` ends READY after a backup PR for the addon apps (AC-250.2) and names the seconds each app
took until it was healthy on a `TIMES:` line and in the run record (AC-250.5).

Contract: docs/specs/250-prod-resources-exist-before-their-users/design.md "Contract" (`cplat system wait` output, "Run record").
The seams are those of the spec 143 tests (test_143_envwait): a local bare origin, a scripted Argo CD, the clock of `waits`
(each poll sleeps the interval, 10 s)."""
import pytest

import runs
import test_143_envwait as t143
import waits
from test_143_envwait import app, block, w  # noqa: F401  (w is a fixture)
from test_runs import clock, mem, store, stored  # noqa: F401  (fixtures)

OLD_IMAGE = "ghcr.io/acme/todo-api:sha-" + "9" * 40


def times(out, verdict) -> str:
    """The line after the verdict line."""
    res = block(out, verdict)
    assert len(res) >= 2, res
    return res[1]


# ---------------- AC-250.2: the wait after the backup PR waits for the addon apps ----------------

@pytest.fixture()
def wb(tmp_path, monkeypatch, capsys):
    """The 143 world whose staging has a backed-up database and its bucket but no component."""
    text = t143.SYSTEM_YAML.replace("  postgres: {type: database}\n",
                                    "  postgres: {type: database, instances: {staging: {backup: {to: backups}}}}\n  backups: {type: bucket}\n")
    assert "backups" in text
    monkeypatch.setattr(t143, "SYSTEM_YAML", text)
    return t143.World(tmp_path, monkeypatch, capsys)


def test_the_wait_after_the_backup_pr_waits_for_the_addon_apps_ac_250_2(wb):  # AC-250.2
    wb.argo.polls = [{"addon-postgres-staging": app(wb.head), "addon-backups-staging": app(wb.head)}]
    rc, out, _, _ = wb.wait("--env", "staging", "--refresh")
    assert rc == 0
    ready = block(out, "READY:")[0]
    assert ready.startswith("READY: 2 app(s) in staging"), ready
    assert any(ln.startswith("addon-postgres-staging:") for ln in out) and any(ln.startswith("addon-backups-staging:") for ln in out)


def test_the_wait_after_the_backup_pr_is_not_ready_while_an_addon_is_missing_ac_250_2(wb):  # AC-250.2
    wb.argo.polls = [{"addon-postgres-staging": app(wb.head)}]
    rc, out, _, _ = wb.wait("--env", "staging", "--timeout", "30")
    assert rc == 2
    assert any("addon-backups-staging" in ln and "missing" in ln for ln in block(out, "TIMEOUT:"))


# ---------------- AC-250.5: the TIMES line ----------------

def test_ready_at_the_first_poll_names_every_app_with_0s_ac_250_5(w):  # AC-250.5
    w.argo.polls = [w.ready()]
    rc, out, _, _ = w.wait("--env", "dev")
    assert rc == 0
    assert times(out, "READY:") == "TIMES: addon-postgres-dev 0s, todo-api-dev 0s"


def test_the_seconds_run_from_the_start_of_the_wait_to_the_poll_that_turned_the_app_healthy_ac_250_5(w):  # AC-250.5
    w.argo.polls = [{"todo-api-dev": app(w.old, images=[OLD_IMAGE]), "addon-postgres-dev": app(w.head)}, w.ready()]
    rc, out, _, _ = w.wait("--env", "dev", "--timeout", "300")
    assert rc == 0 and w.t["slept"] == 10
    assert times(out, "READY:") == "TIMES: addon-postgres-dev 0s, todo-api-dev 10s"


def test_an_app_that_left_healthy_counts_from_its_last_turn_ac_250_5(w):  # AC-250.5
    flap = {"todo-api-dev": app(w.head, health="Progressing", images=[w.image]), "addon-postgres-dev": app(w.head)}
    w.argo.polls = [{"todo-api-dev": app(w.head, images=[w.image])}, flap, w.ready()]       # api: healthy, progressing, healthy
    rc, out, _, _ = w.wait("--env", "dev", "--timeout", "300")
    assert rc == 0 and w.t["slept"] == 20
    assert times(out, "READY:") == "TIMES: addon-postgres-dev 10s, todo-api-dev 20s"


def test_the_apps_are_ordered_by_seconds_then_name_ac_250_5(w):  # AC-250.5
    w.argo.polls = [{"todo-api-dev": app(w.head, images=[w.image])}, w.ready()]
    rc, out, _, _ = w.wait("--env", "dev", "--timeout", "300")
    assert rc == 0
    assert times(out, "READY:") == "TIMES: todo-api-dev 0s, addon-postgres-dev 10s"


def test_a_timeout_names_the_apps_that_were_not_healthy_and_keeps_the_hint_last_ac_250_5(w):  # AC-250.5
    w.argo.polls = [{"todo-api-dev": app(w.old, images=[OLD_IMAGE]), "addon-postgres-dev": app(w.head)}]
    rc, out, _, argv = w.wait("--env", "dev", "--timeout", "30")
    assert rc == 2
    assert block(out, "TIMEOUT:")[0].startswith("TIMEOUT:")
    assert times(out, "TIMEOUT:") == "TIMES: addon-postgres-dev 0s, todo-api-dev not healthy"
    assert block(out, "TIMEOUT:")[-1] == "cplat " + " ".join(argv) + " --refresh"


def test_a_red_app_ends_with_times_too_ac_250_5(w):  # AC-250.5
    w.argo.polls = [{"todo-api-dev": app(w.head, health="Degraded"), "addon-postgres-dev": app(w.head)}]
    rc, out, _, _ = w.wait("--env", "dev")
    assert rc == 1
    assert times(out, "RED:") == "TIMES: addon-postgres-dev 0s, todo-api-dev not healthy"


# ---------------- AC-250.5: the run record ----------------

def test_inside_a_run_the_wait_entry_keeps_the_seconds_ac_250_5(w, monkeypatch, store):  # AC-250.5
    rid = runs.start("product-ship", repo="acme/shop-gitops", spec="012-shop")
    monkeypatch.setenv("CPLAT_RUN_PARENT", rid)
    w.argo.polls = [{"todo-api-dev": app(w.old, images=[OLD_IMAGE]), "addon-postgres-dev": app(w.head)}, w.ready()]
    rc, _, _, _ = w.wait("--env", "dev", "--timeout", "300")
    assert rc == 0
    entry = runs.active(rid)["waits"][-1]
    assert entry["wait"] == "system wait" and entry.get("apps") == {"addon-postgres-dev": 0, "todo-api-dev": 10}


def test_outside_a_run_the_own_run_keeps_the_seconds_and_null_for_a_sick_app_ac_250_5(w, store):  # AC-250.5
    w.argo.polls = [{"todo-api-dev": app(w.old, images=[OLD_IMAGE]), "addon-postgres-dev": app(w.head)}]
    w.wait("--env", "dev", "--timeout", "30")
    (r,) = stored(store)
    assert r["wait"]["result"] == "timeout"
    assert r["wait"].get("apps") == {"addon-postgres-dev": 0, "todo-api-dev": None}


def test_note_apps_merges_into_the_innermost_record_and_later_values_win_ac_250_5(w, store):  # AC-250.5
    def body():
        waits.note_apps({"a": None, "b": 3})
        waits.note_apps({"a": 7})
        return waits.REACHED, "reached"

    assert waits.record(w.repo, "demo wait", body) == waits.REACHED
    (r,) = stored(store)
    assert r["wait"]["apps"] == {"a": 7, "b": 3}


def test_a_wait_that_noted_no_app_has_no_apps_key_ac_250_5(w, store):  # AC-250.5
    def noted():
        waits.note_apps({"a": 1})
        return waits.REACHED, "reached"

    assert waits.record(w.repo, "noted wait", noted) == waits.REACHED
    assert waits.record(w.repo, "demo wait", lambda: (waits.REACHED, "reached")) == waits.REACHED
    by_command = {r["wait"]["command"]: r["wait"] for r in stored(store)}
    assert by_command["noted wait"].get("apps") == {"a": 1}          # a note of the first wait does not leak into the second
    assert "apps" not in by_command["demo wait"]


def test_note_apps_outside_a_record_does_nothing_ac_250_5():  # AC-250.5
    waits.note_apps({"a": 1})
