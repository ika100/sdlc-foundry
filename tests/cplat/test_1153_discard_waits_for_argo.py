"""#1153: a discard deletes the copy only once Argo CD has synced the discard's merge commit (or a later one), and a copy that
comes back after its deletion is said at once instead of a silent 30-minute wait for its volumes.

Seams: the restore world of spec 117 (a committed gitops checkout, `FakeKube` behind `backupstate.kubectl` with its fake Argo CD
sync, the scripted clock) and the merged pull request of spec 186 (`gitops.open_pr` and `pr.wait` replaced)."""
import json

from backup_fixtures import argo_app, clock, kube  # noqa: F401  (fixtures)
import gitops
from test_186_restore_refresh import APP, merged_pr as merged, patches
from test_backup_117_restore import commit_all, head_of, restore, switch_world
from test_backup_117_restore import repo  # noqa: F401  (fixture)

COPY = "shop-orders-db-g1"


def stale_app(restore_rev):
    """After the refresh the app compares the merged head (only the copy left, to be pruned), but its last sync ran on the
    restore commit: Argo CD never auto-syncs a diff that only prunes while automated prune is off."""
    app = argo_app(APP, revision=restore_rev, sync="OutOfSync")
    app["status"]["operationState"] = {"phase": "Succeeded", "syncResult": {"revision": restore_rev}}
    app["status"]["resources"] = [{"kind": "Cluster", "name": COPY, "status": "OutOfSync", "requiresPruning": True}]
    return app


def refreshes(repo, kube):
    """The refresh request makes the app compare the merged head."""
    def hook(args, stdin):
        if "annotate" in args:
            app_of(kube)["status"]["sync"]["revision"] = head_of(repo)
        return None
    kube.hooks.append(hook)


def merged_pr(monkeypatch, kube):
    """The PR merges at once: its change is the new head of main, a commit after the restore's."""
    seen = merged(monkeypatch, kube)
    monkeypatch.setattr(gitops, "open_pr", lambda r, branch, title, body: commit_all(r, title) or "https://github.com/acme/shop-gitops/pull/7")
    return seen


def app_of(kube):
    return next(o for o in kube.store["application"] if o["metadata"]["name"] == APP)


def copy_deletes(kube):
    return [i for i, (args, _, _) in enumerate(kube.calls) if args[:1] == ["delete"] and COPY in args]


def discard_world(repo, kube, monkeypatch, app=None):
    merged_pr(monkeypatch, kube)
    switch_world(repo, kube)
    seen = {"restore": head_of(repo)}    # the commit before the discard: the restore's state
    kube.put("application", app or stale_app(seen["restore"]))
    refreshes(repo, kube)

    def on_delete(args, stdin):          # what Argo CD had synced when the copy was deleted
        if args[:1] == ["delete"] and COPY in args:
            seen["synced"] = ((app_of(kube)["status"].get("operationState") or {}).get("syncResult") or {}).get("revision")
        return None
    kube.hooks.append(on_delete)
    return seen


def test_the_copy_is_deleted_only_after_argo_synced_the_merge_commit(repo, kube, capsys, clock, monkeypatch):
    seen = discard_world(repo, kube, monkeypatch)
    rc, out = restore(repo, capsys, "--discard", "--json")
    assert rc == 0, out
    head = head_of(repo)
    syncs = [json.loads(p[-1]) for p in patches(kube) if '"operation"' in p[-1] and '"sync"' in p[-1]]
    assert [s["operation"]["sync"] for s in syncs] == [{"revision": head, "prune": False}]   # never prune: the command deletes
    assert len(copy_deletes(kube)) == 1 and seen["synced"] == head
    did = json.loads(out[out.index("{"):])["did"]
    assert any(d.startswith(f"asked Argo CD to sync {APP} to {head[:7]}") and seen["restore"][:7] in d for d in did)


def test_an_app_that_already_synced_the_merge_commit_is_not_synced_again(repo, kube, capsys, clock, monkeypatch):
    merged_pr(monkeypatch, kube)
    switch_world(repo, kube)
    kube.put("application", argo_app(APP, revision="x"))
    refreshes(repo, kube)

    def synced_head(args, stdin):        # Argo CD synced the merged head by itself
        if "annotate" in args:
            app_of(kube)["status"]["operationState"] = {"phase": "Succeeded", "syncResult": {"revision": head_of(repo)}}
        return None
    kube.hooks.append(synced_head)
    rc, out = restore(repo, capsys, "--discard", "--json")
    assert rc == 0, out
    assert not [p for p in patches(kube) if '"sync"' in p[-1]] and len(copy_deletes(kube)) == 1


def test_a_sync_that_never_reaches_the_merge_commit_keeps_the_copy(repo, kube, capsys, clock, monkeypatch):
    seen = discard_world(repo, kube, monkeypatch)
    kube.hooks.insert(0, lambda args, stdin: (0, "", "") if "patch" in args and '"sync"' in args[-1] else None)  # Argo ignores it
    rc, out = restore(repo, capsys, "--discard")
    assert rc == 1
    assert f"Argo CD application {APP} did not sync" in out and seen["restore"][:7] in out and "the copy is kept" in out
    assert copy_deletes(kube) == []


def test_a_copy_that_comes_back_after_its_deletion_fails_at_once(repo, kube, capsys, clock, monkeypatch):
    discard_world(repo, kube, monkeypatch)
    began = clock.now

    def recreated(args, stdin):          # selfHeal on a stale revision applies the copy again: a new object, a new uid
        if args[:1] == ["delete"] and COPY in args:
            cl = next(o for o in kube.store["cluster"] if o["metadata"]["name"] == COPY)
            cl["metadata"]["uid"] = "new-uid"
            cl["metadata"]["creationTimestamp"] = "2026-10-27T17:49:45Z"
        return None
    kube.hooks.append(recreated)
    rc, out = restore(repo, capsys, "--discard")
    assert rc == 1
    assert f"the cluster {COPY} came back after it was deleted" in out and APP in out
    assert clock.now - began < 15 * 60, "said at once, not after the 30-minute wait for the volumes"
