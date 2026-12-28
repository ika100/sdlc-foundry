"""#1168: the discard ends an Argo CD sync stuck in Running for an older revision, also when Argo CD already removed the
application's `.operation` (a sync in retry keeps only `status.operationState`), then sends its own sync. A controller that does
not act at all is named, with the next step (restart it, run the discard again), instead of a silent 10-minute wait.

Seams: the discard world of #1153 (a committed gitops checkout, `FakeKube` behind `backupstate.kubectl` with its fake Argo CD,
the scripted clock, the merged pull request)."""
import json

import dbrestore
from backup_fixtures import argo_app, clock, kube  # noqa: F401  (fixtures)
from test_1153_discard_waits_for_argo import COPY, app_of, copy_deletes, discard_world, stale_app
from test_186_restore_refresh import APP, patches
from test_backup_117_restore import head_of, restore
from test_backup_117_restore import repo  # noqa: F401  (fixture)

RETRY = "one or more synchronization tasks completed unsuccessfully. Retrying attempt #2 at 12:53PM"


def retry_stuck(restore_rev):
    """Journey 30: the restore's sync failed and waits for a retry that never runs; Argo CD removed `.operation`."""
    app = stale_app(restore_rev)
    app["status"]["operationState"] = {"phase": "Running", "message": RETRY, "finishedAt": "2026-10-27T12:52:00Z",
                                       "operation": {"sync": {"revision": restore_rev}, "retry": {"limit": 5}},
                                       "syncResult": {"revision": restore_rev}}
    return app


def world(repo, kube, monkeypatch):
    seen = discard_world(repo, kube, monkeypatch)
    kube.store["application"] = [retry_stuck(seen["restore"])]
    assert "operation" not in app_of(kube)
    return seen


def bodies(kube):
    return [json.loads(p[-1]) for p in patches(kube)]


def test_a_retry_stuck_in_running_without_operation_is_ended_then_the_discard_syncs(repo, kube, capsys, clock, monkeypatch):
    seen = world(repo, kube, monkeypatch)
    rc, out = restore(repo, capsys, "--discard", "--json")
    assert rc == 0, out
    head = head_of(repo)
    first, *rest = bodies(kube)
    assert first["status"]["operationState"]["phase"] == "Terminating"          # as `argocd app terminate-op` does
    assert [b["operation"]["sync"] for b in rest] == [{"revision": head, "prune": False}]
    assert len(copy_deletes(kube)) == 1 and seen["synced"] == head
    did = json.loads(out[out.index("{"):])["did"]
    assert any(d.startswith(f"ended the sync of {APP}") and "Retrying attempt #2" in d for d in did)


def test_a_wedged_controller_is_named_with_the_restart_and_the_copy_is_kept(repo, kube, capsys, clock, monkeypatch):
    world(repo, kube, monkeypatch)
    kube.argo_wedged = True
    rc, out = restore(repo, capsys, "--discard")
    assert rc == 1
    assert f"did not end the stuck sync of {APP}" in out and "not acting" in out
    assert "rollout restart statefulset argocd-application-controller" in out and "run the discard again" in out
    assert "argocd app" not in out                                                # works without the argocd CLI
    assert copy_deletes(kube) == [] and not [b for b in bodies(kube) if "operation" in b and b["operation"]]
    # #1237: the waits themselves are bounded, not the clock as a whole (other code of the discard that sleeps on the test's
    # thread, such as a retry, moved the whole clock past 5 minutes on a slow runner and said nothing about this wait)
    assert clock.slept_in("_end_stale_sync") <= dbrestore.TERMINATE_S + dbrestore.POLL_S, clock.slept
    assert clock.slept_in("_wait_synced") == 0, "said within minutes, not after the 10-minute sync wait"


def test_a_sync_request_the_controller_never_takes_names_the_restart(repo, kube, capsys, clock, monkeypatch):
    discard_world(repo, kube, monkeypatch)
    kube.argo_wedged = True                       # nothing runs, but the controller takes no request either
    rc, out = restore(repo, capsys, "--discard")
    assert rc == 1
    assert f"did not take the sync request of {APP}" in out and "argocd-application-controller" in out
    assert "the copy is kept" in out and copy_deletes(kube) == []


def test_a_swallowed_sync_request_is_sent_again(repo, kube, capsys, clock, monkeypatch):
    seen = discard_world(repo, kube, monkeypatch)
    swallowed = {"n": 0}

    def swallow_first(args, stdin):               # the first request is lost while the old sync closes out
        if "patch" in args and '"sync"' in args[-1] and not swallowed["n"]:
            swallowed["n"] = 1
            return 0, "", ""
        return None
    kube.hooks.insert(0, swallow_first)
    rc, out = restore(repo, capsys, "--discard", "--json")
    assert rc == 0, out
    syncs = [b for b in bodies(kube) if (b.get("operation") or {}).get("sync")]
    assert len(syncs) == 2 and len(copy_deletes(kube)) == 1 and seen["synced"] == head_of(repo)


def test_a_finished_sync_is_not_ended(repo, kube, capsys, clock, monkeypatch):
    discard_world(repo, kube, monkeypatch)
    rc, out = restore(repo, capsys, "--discard", "--json")
    assert rc == 0, out
    assert not [b for b in bodies(kube) if "status" in b]
    assert COPY in out


def test_a_sleeping_thread_of_another_test_does_not_move_the_clock(clock):   # #1237: the wedged-controller test was flaky
    import threading
    began = clock.now
    stray = threading.Thread(target=lambda: [clock.sleep(0.001) for _ in range(50)])
    stray.start()
    stray.join()
    clock.sleep(10)
    assert clock.now - began == 10
