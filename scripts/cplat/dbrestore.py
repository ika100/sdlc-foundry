"""`cplat resource restore <db> --env <env> (--to <time|latest> | --switch | --discard)`: restore a database by generation (spec 117).

`--to` adds a restored instance `<system>-<db>-g<n>` next to the running one (state in git: `restore-state.yaml`), `--switch` makes
it the active one and repoints the connection Secret, `--discard` removes the restored (else the previous) instance with its
volumes. The change goes through Argo CD (a pull request, merged) when the addon application exists, else it is committed and
applied with kubectl."""
from __future__ import annotations

import argparse
import base64
import copy
import datetime
import json
import re
import sys
import time
from pathlib import Path

import backupstate
import core
import envcluster
import gitops
import model
from core import PlatformError, Report

POLL_S = 10.0
TIMEOUT_S = 30 * 60.0
ARGO_TIMEOUT_S = 10 * 60.0
TERMINATE_S = 2 * 60.0   # #1168: the controller closes out a terminated sync within seconds; longer means it is wedged
STUCK_S = 5 * 60.0       # #1168: a retry whose attempt finished this long ago without starting again is stuck
RESYNC_S = 60.0          # #1168: a sync request the controller took no notice of is sent again after this
PR_TIMEOUT_S = 30 * 60.0
PLUGIN_TIMEOUT_S = 10 * 60.0
FIRST_SETTLE_S = 180.0   # longer than backupstate.FIRST_GRACE: then a cluster without any Backup gets its first one
ARCHIVE_WAIT_S = 3 * 60.0  # #1460: how long a restore waits for the WAL segment it switched to be archived
SWITCH_SQL = "select pg_walfile_name(l) || ' ' || l from pg_switch_wal() l"
LSN = re.compile(r"^[0-9A-Fa-f]{1,8}/[0-9A-Fa-f]{1,8}$")
CLUSTER_KIND = "clusters.postgresql.cnpg.io"
SECRET_KEYS = ("host", "uri", "jdbc-uri", "pgpass", "fqdn-uri", "fqdn-jdbc-uri")
OFFSET_TIME = re.compile(r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(\.\d+)?(Z|z|[+-]\d\d:\d\d)$")
CHOOSE = "choose one of --to <time>, --switch or --discard"
PROD = model.ENVIRONMENTS[-1]


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="cplat resource restore", description=__doc__)
    p.add_argument("name", help="the database resource")
    p.add_argument("--env", required=True)
    p.add_argument("--to", metavar="TIME", help="restore to this RFC 3339 time (with an offset), or latest")
    p.add_argument("--switch", action="store_true", help="make the restored instance the active one")
    p.add_argument("--discard", action="store_true", help="remove the restored (else the previous) instance and its volumes")
    p.add_argument("--confirm", help=f"--switch and --discard in {PROD} need --confirm {PROD}; --to needs none: it only adds a copy "
                   "next to the running database (#415)")
    p.add_argument("--app")
    p.add_argument("--repo-dir", default=".")
    p.add_argument("--context", help="kube context (default: the environment's cluster for a system spread over clusters, else the current one)")
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--json", action="store_true")
    return p


def _now() -> str:
    return backupstate.fmt_time(datetime.datetime.fromtimestamp(time.time(), datetime.UTC).replace(microsecond=0))


def _read_cluster(name: str, kns: str, context: str | None) -> dict:
    try:
        return backupstate.get_json([CLUSTER_KIND, name, "-n", kns], context)
    except backupstate.ReadError as e:
        raise PlatformError(f"cannot read the cluster: {e}") from e


def check(ns: argparse.Namespace, m: model.Model) -> model.ResourceInstance:
    db, env = ns.name, ns.env
    actions = [bool(ns.to), ns.switch, ns.discard]
    if sum(actions) != 1:
        raise PlatformError(CHOOSE)
    if ns.confirm is not None and ns.confirm != PROD:
        raise PlatformError(f"--confirm takes {PROD}")
    if env not in model.ENVIRONMENTS:
        raise PlatformError(f"--env must be {', '.join(model.ENVIRONMENTS[:-1])} or {PROD}")
    res = {r.name: r for r in m.resources}
    if db not in res:
        raise PlatformError(f"{db} is not a resource of the system (resources: {', '.join(res) or 'none'})")
    if res[db].type != "database":
        raise PlatformError(f"{db} is a {res[db].type}: only a database is backed up with /resource:backup")
    ri = next((i for i in m.resource_instances if i.resource == db and i.environment == env), None)
    if ri is None:
        raise PlatformError(f"{db} has no instance in {env} (no component that runs in {env} uses it)")
    if ri.external:
        raise PlatformError(f"{db} in {env}: an external database is backed up by its provider")
    if ns.to:
        if not ri.backup:
            raise PlatformError(f"{db} has no backup in {env}: set resources.{db}.instances.{env}.backup in system.yaml")
        if ns.to != "latest" and not (OFFSET_TIME.match(ns.to) and backupstate.parse_time(ns.to)):
            raise PlatformError(f"--to must be an RFC 3339 time with an offset (e.g. 2026-10-27T09:30:00Z) or latest, got '{ns.to}'")
    return ri


def _retarget_secret(secret: dict, old: str, new: str) -> list[dict]:
    """The JSON patch that detaches the connection Secret from CloudNativePG and points it at `<new>-rw`."""
    ops: list[dict] = []
    if (secret.get("metadata") or {}).get("ownerReferences"):
        ops.append({"op": "remove", "path": "/metadata/ownerReferences"})
    for key in SECRET_KEYS:
        raw = (secret.get("data") or {}).get(key)
        if raw is None:
            continue
        text = base64.b64decode(raw).decode()
        ops.append({"op": "replace", "path": f"/data/{key}", "value": base64.b64encode(text.replace(f"{old}-rw", f"{new}-rw").encode()).decode()})
    return ops


def _major_before_upgrade(state: dict, server: str) -> tuple[int, int] | None:
    """(major of the archive `server`, major of the next archive) when the restore source is an archive before a later upgrade."""
    archives = state.get("archives") or []
    if archives and server not in {a.get("server") for a in archives}:
        # spec 121 (changed after review, AC-121.16): a server missing from the archives predates the first major step
        if len(archives) > 1 and int(archives[1]["major"]) > int(archives[0]["major"]):
            return int(archives[0]["major"]), int(archives[1]["major"])
        return None
    for i, a in enumerate(archives[:-1]):
        if a.get("server") == server and int(archives[i + 1]["major"]) > int(a["major"]):
            return int(a["major"]), int(archives[i + 1]["major"])
    return None


def _write(args: list[str], context: str | None, what: str, **kw) -> str:
    rc, out, err = backupstate.kubectl(args, context, **kw)
    if rc != 0:
        raise PlatformError(f"{what}: {backupstate._why(rc, err, out)}")
    return out


def _argo_app(name: str, context: str | None) -> bool:
    try:
        backupstate.get_json(["applications.argoproj.io", name, "-n", "argocd"], context)
        return True
    except backupstate.ReadError:
        return False


def _publish(repo: Path, app_dir: Path, ns: argparse.Namespace, title: str, action: str, kns: str, r: Report) -> bool:
    """Commit the change and bring it to the cluster: a merged pull request synced by Argo CD, else commit and `apply -k`.
    Returns True on the Argo CD path. A ScheduledBackup's cluster cannot change in place, so on a switch the old one is deleted:
    after the sync (Argo CD recreates it) or, on the apply path, before the apply (which creates it for the new active cluster)."""
    db, env, ctx = ns.name, ns.env, ns.context
    app = f"addon-{db}-{env}"
    if _argo_app(app, ctx):
        import pr
        import ship
        branch = core.run(["git", "rev-parse", "--abbrev-ref", "HEAD"], cwd=repo).stdout.strip() or "main"
        url = gitops.open_pr(repo, f"restore/{db}-{env}-{action}", title, f"`/resource:restore {db} --env {env}` ({action}). State in restore-state.yaml.")
        r.did.append(f"opened {url}")
        ok, lines = pr.wait(repo, url, True, PR_TIMEOUT_S, 20, ship.QUEUE_TIMEOUT)
        if not ok:
            raise PlatformError(f"the pull request {url} did not merge: {'; '.join(lines)}")
        core.run(["git", "checkout", "-q", branch if branch != "HEAD" else "main"], cwd=repo)
        core.run(["git", "pull", "-q"], cwd=repo, check=False)
        head = core.run(["git", "rev-parse", "HEAD"], cwd=repo).stdout.strip()
        _end_stale_sync(app, head, ctx, r, again="run the discard again" if action == "discard" else
                        f"check that Argo CD applies {head[:7]} ({_ctl(ctx)} -n argocd get applications.argoproj.io {app})")
        rc, _out, err = backupstate.kubectl(["-n", "argocd", "annotate", "applications.argoproj.io", app,
                                             "argocd.argoproj.io/refresh=normal", "--overwrite"], ctx)
        if rc == 0:
            r.did.append(f"asked Argo CD to refresh {app} now")
        else:
            why = (err or "").strip().splitlines()[-1:] or ["no reason given"]
            r.did.append(f"could not ask Argo CD to refresh {app} ({why[0]}); waiting for its poll")
        deadline = time.monotonic() + ARGO_TIMEOUT_S
        while True:
            try:
                st = (backupstate.get_json(["applications.argoproj.io", app, "-n", "argocd"], ctx).get("status") or {}).get("sync") or {}
            except backupstate.ReadError:
                st = {}
            if st.get("revision") == head and (st.get("status") == "Synced" or (action == "discard" and _only_prune_left(app, ctx))):
                break                          # a discard: the addon app never prunes (#424); the cluster is deleted below
            if time.monotonic() >= deadline:
                raise PlatformError(f"Argo CD application {app} did not sync {head[:7]} within 10 minutes")
            time.sleep(POLL_S)
        if action == "discard":
            _wait_synced(app, head, repo, ctx, r)
        r.did.append(f"merged and synced by Argo CD ({app})")
        return True
    core.run(["git", "add", "-A"], cwd=repo)
    core.run(["git", *core.git_identity(repo), "commit", "-q", "-m", title], cwd=repo)
    r.did.append(f"committed: {title}")
    if action == "switch":
        _delete_scheduled_backup(f"{app_dir.name}-{db}", kns, ctx)
    _write(["apply", "-n", kns, "-k", str(app_dir / "addons" / env / db)], ctx, "cannot apply the database objects")
    r.did.append(f"applied applications/{app_dir.name}/addons/{env}/{db}")
    return False


def _ctl(ctx: str | None) -> str:
    return "kubectl" + (f" --context {ctx}" if ctx else "")


def _restart_hint(ctx: str | None, again: str) -> str:
    return (f"restart Argo CD's application controller ({_ctl(ctx)} -n argocd rollout restart statefulset "
            f"argocd-application-controller), then {again}")


def _when(text: object) -> datetime.datetime | None:
    try:
        when = datetime.datetime.fromisoformat(str(text)) if text else None
        return when.replace(tzinfo=datetime.UTC) if when and when.tzinfo is None else when
    except ValueError:
        return None


def _stale_sync(obj: dict, at) -> tuple[bool, str, str]:
    """(stale, revision, first message line) of the application's sync operation. #1168: a sync is stale while it is Running
    (or Terminating) for a revision `at` does not accept, also when the application has no `.operation` any more (Argo CD
    removes it once it takes the request; a sync in retry keeps only `status.operationState`). A Running retry for an
    accepted revision is stale too once its attempt finished more than STUCK_S ago without the retry starting."""
    op = (obj.get("status") or {}).get("operationState") or {}
    phase = str(op.get("phase") or "")
    rev = str((op.get("syncResult") or {}).get("revision") or ((op.get("operation") or {}).get("sync") or {}).get("revision") or "")
    msg = ((op.get("message") or "").strip().splitlines()[:1] or [f"revision {rev[:7] or '?'}"])[0]
    if phase not in ("Running", "Terminating"):
        return False, rev, msg
    if not at(rev):
        return True, rev, msg
    done = _when(op.get("finishedAt"))
    stuck = bool(done) and not obj.get("operation") and (datetime.datetime.now(datetime.UTC) - done).total_seconds() > STUCK_S
    return stuck, rev, msg


def _end_stale_sync(app: str, head: str, ctx: str | None, r: Report, at=None, again: str = "run the command again") -> bool:
    """J21-5, #1168: a sync still running for another revision than `head` (or a retry that never ran) is ended the way
    `argocd app terminate-op` ends it: `status.operationState.phase` set to Terminating (and a pending `.operation` removed).
    Then the command waits until Argo CD's application controller has closed it out, so the next sync request is not
    swallowed. A controller that does not act within TERMINATE_S is wedged: that is said at once, with the next step.
    Returns True when a sync was ended."""
    at = at or (lambda rev: rev == head)
    try:
        obj = backupstate.get_json(["applications.argoproj.io", app, "-n", "argocd"], ctx)
    except backupstate.ReadError:
        return False
    stale, rev, waits = _stale_sync(obj, at)
    if not stale:
        return False
    body: dict = {"status": {"operationState": {"phase": "Terminating"}}}
    if obj.get("operation"):
        body["operation"] = None
    rc, _out, err = backupstate.kubectl(["-n", "argocd", "patch", "applications.argoproj.io", app, "--type", "merge",
                                         "-p", json.dumps(body)], ctx)
    if rc != 0:
        why = (err or "").strip().splitlines()[-1:] or ["no reason given"]
        raise PlatformError(f"Argo CD application {app} still runs a sync of {rev[:7] or 'an older revision'} ({waits}) and "
                            f"it could not be ended: {why[0]}",
                            hint=(f"end it with: {_ctl(ctx)} -n argocd patch applications.argoproj.io {app} --type merge "
                                  f"-p '{json.dumps(body)}', then {again}"))
    deadline = time.monotonic() + TERMINATE_S
    while True:
        try:
            phase = str((((backupstate.get_json(["applications.argoproj.io", app, "-n", "argocd"], ctx).get("status") or {})
                          .get("operationState") or {}).get("phase")) or "")
        except backupstate.ReadError:
            phase = "Terminating"
        if phase not in ("Running", "Terminating"):
            r.did.append(f"ended the sync of {app} that was still running ({waits})")
            return True
        if time.monotonic() >= deadline:
            raise PlatformError(f"Argo CD's application controller did not end the stuck sync of {app} "
                                f"({rev[:7] or '?'}: {waits}) within {int(TERMINATE_S // 60)} minutes: the controller is "
                                f"not acting on {app}", hint=_restart_hint(ctx, again))
        time.sleep(POLL_S)


def _sync_op(obj: dict) -> tuple[str, str, bool]:
    """(phase, revision, running) of the application's last or current sync operation."""
    op = (obj.get("status") or {}).get("operationState") or {}
    rev = (op.get("syncResult") or {}).get("revision") or ((op.get("operation") or {}).get("sync") or {}).get("revision") or ""
    phase = str(op.get("phase") or "")
    return phase, str(rev), bool(obj.get("operation")) or phase in ("Running", "Terminating")


def _ask_sync(app: str, head: str, rev: str, ctx: str | None, r: Report) -> None:
    body = json.dumps({"operation": {"initiatedBy": {"username": "cplat"}, "sync": {"revision": head, "prune": False}}})
    rc, _out, err = backupstate.kubectl(["-n", "argocd", "patch", "applications.argoproj.io", app, "--type", "merge",
                                         "-p", body], ctx)
    if rc == 0:
        r.did.append(f"asked Argo CD to sync {app} to {head[:7]} (it was at {rev[:7] or 'no sync yet'})")
    else:
        why = (err or "").strip().splitlines()[-1:] or ["no reason given"]
        r.did.append(f"could not ask Argo CD to sync {app} ({why[0]}); waiting for its own sync")


def _wait_synced(app: str, head: str, repo: Path, ctx: str | None, r: Report) -> None:
    """#1153: a copy is deleted only once the application has synced `head` (the discard's merge commit) or a later commit.
    Until then Argo CD's selfHeal still holds the copy's revision and re-creates a deleted copy, which `prune: false` then
    never removes. Argo CD does not sync a change that only removes a resource while automated prune is off, so the
    command starts that sync itself (without prune: the copy is deleted below, by the command).
    #1168: a sync stuck in Running for an older revision is ended first (it would hold the application for good), and a
    request the controller took no notice of is sent again after RESYNC_S; a controller that never acts is named."""
    import envwait
    at = envwait.Ancestry(repo, head)
    again = "run the discard again"
    asks, asked_at, ended = 0, 0.0, False
    deadline = time.monotonic() + ARGO_TIMEOUT_S
    phase, rev, obj = "", "", {}
    while True:
        try:
            obj = backupstate.get_json(["applications.argoproj.io", app, "-n", "argocd"], ctx)
        except backupstate.ReadError:
            obj = {}
        phase, rev, running = _sync_op(obj)
        if obj and not running and phase == "Succeeded" and at(rev):
            r.did.append(f"Argo CD synced {app} at {rev[:7]}")
            return
        if obj and not running and phase in ("Failed", "Error") and asks and at(rev):
            msg = (((obj.get("status") or {}).get("operationState") or {}).get("message") or "").strip().splitlines()[:1]
            raise PlatformError(f"Argo CD could not sync {app} to {head[:7]}: {phase}" + (f": {msg[0]}" if msg else ""),
                                hint=f"the copy is kept; fix the sync ({_ctl(ctx)} -n argocd get applications.argoproj.io {app} "
                                     f"-o yaml), then {again}")
        if obj and running and not ended and _stale_sync(obj, at)[0]:
            ended = _end_stale_sync(app, head, ctx, r, at, again)
            continue
        if obj and not running and (asks == 0 or (asks < 3 and not obj.get("operation") and not at(rev)
                                                   and time.monotonic() - asked_at >= RESYNC_S)):
            _ask_sync(app, head, rev, ctx, r)
            asks, asked_at = asks + 1, time.monotonic()
        if time.monotonic() >= deadline:
            if obj.get("operation") and asks:
                raise PlatformError(f"Argo CD's application controller did not take the sync request of {app} "
                                    f"({head[:7]}) within 10 minutes: the controller is not acting on {app}; the copy is "
                                    "kept, since Argo CD would re-create it", hint=_restart_hint(ctx, again))
            raise PlatformError(f"Argo CD application {app} did not sync {head[:7]} within 10 minutes (last synced "
                                f"{rev[:7] or 'unknown'}, {phase or 'no sync'}); the copy is kept, since Argo CD would "
                                "re-create it", hint=_restart_hint(ctx, again))
        time.sleep(POLL_S)


def _uid(name: str, kns: str, ctx: str | None) -> str | None:
    """The uid of the cluster object, else None (also when it is gone or unreadable)."""
    try:
        meta = backupstate.get_json([CLUSTER_KIND, name, "-n", kns], ctx).get("metadata") or {}
    except backupstate.ReadError:
        return None
    return str(meta.get("uid") or meta.get("creationTimestamp") or "") or None


def _delete_copy(name: str, kns: str, ctx: str | None, app: str | None) -> None:
    """Delete the cluster and wait until its volumes are gone. A cluster that comes back with a new uid was re-created (by
    Argo CD's selfHeal from an older revision, #1153): that is said at once, never waited out for 30 minutes."""
    before = _uid(name, kns, ctx)
    _write(["delete", CLUSTER_KIND, name, "-n", kns, "--ignore-not-found"], ctx, f"cannot delete the cluster {name}")
    _wait_volumes_gone(name, kns, ctx, before, app)


def _only_prune_left(app: str, ctx: str | None) -> bool:
    """True when every OutOfSync resource of the Argo CD application only waits to be pruned. The database addon's
    application has `prune: false` (automation never removes data), so after a discard the removed cluster stays OutOfSync
    with `requiresPruning` and the application never reports Synced (#424)."""
    try:
        res = (backupstate.get_json(["applications.argoproj.io", app, "-n", "argocd"], ctx).get("status") or {}).get("resources") or []
    except backupstate.ReadError:
        return False
    out = [x for x in res if isinstance(x, dict) and x.get("status") == "OutOfSync"]
    return bool(out) and all(x.get("requiresPruning") for x in out)


def leftover_clusters(system: str, db: str, kns: str, state: dict | None, ctx: str | None) -> list[str]:
    """Clusters of `db` in the namespace that restore-state.yaml no longer lists: a discard whose state change merged, but
    whose cluster was not deleted (it stopped on the way, #424)."""
    listed = {c["name"] for c in (state or {}).get("clusters") or []} | {f"{system}-{db}"}
    try:
        items = backupstate.get_items([CLUSTER_KIND, "-n", kns], ctx)
    except backupstate.ReadError:
        return []
    names = [str((i.get("metadata") or {}).get("name") or "") for i in items]
    return sorted(n for n in names if n.startswith(f"{system}-{db}-g") and n[len(f"{system}-{db}-g"):].isdigit() and n not in listed)


def _delete_scheduled_backup(name: str, kns: str, ctx: str | None) -> None:
    _write(["delete", "scheduledbackup.postgresql.cnpg.io", name, "-n", kns, "--ignore-not-found"], ctx, "cannot delete the ScheduledBackup")


def _wait_ready(name: str, kns: str, ctx: str | None, db: str, env: str) -> None:
    rc, out, err = backupstate.kubectl(["wait", "--for=condition=Ready", f"cluster.postgresql.cnpg.io/{name}", "-n", kns,
                                        f"--timeout={int(TIMEOUT_S)}s"], ctx, timeout=TIMEOUT_S + 60)
    if rc == 0:
        return
    reason = backupstate._why(rc, err, out)
    try:
        st = backupstate.get_json([CLUSTER_KIND, name, "-n", kns], ctx).get("status") or {}
        reason = str(st.get("phaseReason") or "") or backupstate.cluster_phase({"status": st}) or reason
    except backupstate.ReadError:
        pass
    raise PlatformError(f"restore failed: {db}/{env}: {reason}", hint="the restored instance stays for inspection until --discard")


def _lsn(text: str) -> int:
    hi, lo = text.split("/")
    return (int(hi, 16) << 32) + int(lo, 16)


def _switch_wal(active: str, kns: str, ctx: str | None, archived: str | None) -> tuple[dict | None, str | None]:
    """#1460: close the active cluster's current WAL segment and wait (ARCHIVE_WAIT_S) until it is archived, so a restore to
    latest (or to a time after the newest archived WAL) has the newest writes and not only those of an archive_timeout ago.
    Returns (switch point {"segment", "lsn"} or None, warning or None): the restore continues with what is archived."""
    so_far = f"the copy gets only the WAL archived so far (up to {archived or 'none'})"
    try:
        obj = backupstate.get_json([CLUSTER_KIND, active, "-n", kns], ctx)
    except backupstate.ReadError as e:
        return None, f"cannot reach {active} to switch its WAL segment ({e}); {so_far}"
    out = backupstate._primary_sql(obj, kns, SWITCH_SQL, ctx) or ""
    parts = out.split()
    if len(parts) != 2 or not backupstate.WAL_NAME.match(parts[0].upper()) or not LSN.match(parts[1]):
        return None, f"could not switch the WAL segment on the primary of {active} ({out or 'psql did not run'}); {so_far}"
    point = {"segment": parts[0].upper(), "lsn": parts[1].upper()}
    deadline = time.monotonic() + ARCHIVE_WAIT_S
    while True:
        done, last = backupstate.end_wal_archived(obj, kns, point["segment"], ctx)
        if done:
            return point, None
        if time.monotonic() >= deadline:
            return point, (f"the WAL segment {point['segment']} with the newest writes of {active} is not archived after "
                           f"{int(ARCHIVE_WAIT_S // 60)} minutes (newest archived: {last or 'none'}); {so_far}")
        time.sleep(POLL_S)


def _check_reached(name: str, kns: str, ctx: str | None, db: str, env: str, active: str, point: dict) -> str | None:
    """#1460: after a restore to latest, the copy's WAL position must be at or past the switch point taken before it, else its
    newest writes are missing: that is a failure that names the gap. A warning when the copy's position cannot be read."""
    try:
        obj = backupstate.get_json([CLUSTER_KIND, name, "-n", kns], ctx)
    except backupstate.ReadError as e:
        return f"could not check that {name} reached WAL position {point['lsn']}: {e}"
    got = (backupstate._primary_sql(obj, kns, "select pg_current_wal_lsn()", ctx) or "").strip()
    if not LSN.match(got):
        return f"could not check that {name} reached WAL position {point['lsn']} (its position reads '{got or 'nothing'}')"
    if _lsn(got) < _lsn(point["lsn"]):
        raise PlatformError(f"restore incomplete: {db}/{env}: the copy {name} ends at WAL position {got.upper()}, short of "
                            f"{point['lsn']} where {active} stood when the restore started (segment {point['segment']}): "
                            "its newest writes are missing",
                            hint=f"the copy stays for inspection; discard it (/resource:restore {db} --env {env} --discard), "
                                 f"take a backup (/resource:backup {db} --env {env}), then restore again")
    return None


def _wait_archiving(name: str, kns: str, ctx: str | None) -> bool:
    """Wait until the cluster has loaded the backup plugin (ContinuousArchiving True); False after PLUGIN_TIMEOUT_S."""
    deadline = time.monotonic() + PLUGIN_TIMEOUT_S
    while True:
        try:
            arch = backupstate._cond(backupstate.get_json([CLUSTER_KIND, name, "-n", kns], ctx), "ContinuousArchiving")
            if arch and arch.get("status") == "True":
                return True
        except backupstate.ReadError:
            pass
        if time.monotonic() >= deadline:
            return False
        time.sleep(POLL_S)


def _first_backup_lines(system: str, db: str, env: str, name: str, kns: str, ctx: str | None, state: dict) -> list[str]:
    """After a switch: wait for the plugin on the new active cluster, then take its first base backup (CloudNativePG never retries
    the immediate Backup that failed because the plugin was not loaded yet)."""
    if not _wait_archiving(name, kns, ctx):
        return [f"the plugin is not loaded on {name} yet; the alert poll takes the first base backup when it is"]
    # The immediate Backup may be recorded as failed a moment after archiving starts: look again for FIRST_SETTLE_S, and stop as soon
    # as the cluster has a Backup that did not fail (running or completed).
    deadline = time.monotonic() + FIRST_SETTLE_S
    while True:
        try:
            backup = backupstate.take_first_backup(system, db, env, ctx, datetime.datetime.fromtimestamp(time.time(), datetime.UTC), state)
            if backup:
                return [f"first base backup of {name} started (Backup {backup})"]
            fine = [b for b in backupstate.database_backups(system, db, kns, [name], ctx) if (b.get("status") or {}).get("phase") != "failed"]
        except backupstate.ReadError as e:
            return [f"could not take the first base backup of {name}: {e}; the alert poll takes it when it can"]
        if fine or time.monotonic() >= deadline:
            return []
        time.sleep(POLL_S)


def _wait_volumes_gone(name: str, kns: str, ctx: str | None, uid: str | None = None, app: str | None = None) -> None:
    deadline = time.monotonic() + TIMEOUT_S
    while True:
        again = _uid(name, kns, ctx) if uid else None
        if again and again != uid:
            by = f"Argo CD ({app}) still syncs a revision that has it" if app else "something in the cluster applied it again"
            raise PlatformError(f"the cluster {name} came back after it was deleted: {by}; its volumes stay",
                                hint=(f"check `argocd app get {app}` (synced revision, selfHeal), then run the discard again"
                                      if app else "find what applies it, then run the discard again"))
        try:
            left = backupstate.get_items(["persistentvolumeclaims", "-n", kns, "-l", f"cnpg.io/cluster={name}"], ctx)
        except backupstate.ReadError as e:
            raise PlatformError(f"cannot read the volumes of {name}: {e}") from e
        if not left:
            return
        if time.monotonic() >= deadline:
            raise PlatformError(f"the volumes of {name} are still there after 30 minutes: {', '.join(p['metadata']['name'] for p in left)}")
        time.sleep(POLL_S)


def _finish_leftover(ns: argparse.Namespace, name: str, kns: str, ctx: str | None, r: Report, repo: Path | None = None) -> int:
    """Finish a discard that stopped after its state change merged: delete the cluster and wait for its volumes (#424)."""
    what = f"delete the cluster {name}, which restore-state.yaml no longer lists (an unfinished discard), and wait until its volumes are gone"
    r.will_do.append(what)
    if ns.env == PROD and ns.confirm != PROD and not ns.dry_run:
        raise PlatformError(f"would {what}; nothing was changed: add --confirm {PROD} to do it")
    if ns.dry_run:
        print("\n".join([f"## {r.title}  (dry run - nothing was changed)", f"will_do: {what}"]))
        return 0
    app = f"addon-{ns.name}-{ns.env}" if repo is not None else None
    if app is not None and not _argo_app(app, ctx):
        app = None
    elif app is not None and repo is not None:           # #1153: the merged discard must be what Argo CD last synced, or selfHeal re-creates the copy
        _wait_synced(app, core.run(["git", "rev-parse", "HEAD"], cwd=repo).stdout.strip(), repo, ctx, r)
    _delete_copy(name, kns, ctx, app)
    print(f"discarded {name} (left by an unfinished discard) and its volumes; the backups in the bucket are unchanged")
    return 0


def main(argv: list[str]) -> int:
    ns = build_parser().parse_args(argv)
    repo = Path(ns.repo_dir).resolve()
    gitops.say_sync(repo, pr=not ns.dry_run)
    app_dir = gitops.find_app(repo, ns.app)
    m = model.load_dir(app_dir)
    ri = check(ns, m)
    ns.context = envcluster.acting_context(repo, m, ns.env, ns.context)
    system, db, env, ctx = app_dir.name, ns.name, ns.env, ns.context
    kns = f"{system}-{env}"
    try:
        state = backupstate.restore_state(app_dir, env, db)
    except backupstate.StateError as e:
        raise PlatformError(str(e)) from e
    roles = backupstate.cluster_roles(system, db, state)
    base_state = state if state is not None else {"next": 1, "clusters": [{"name": f"{system}-{db}", "role": "active"}]}
    new = copy.deepcopy(base_state)
    r = Report(title=f"resource restore {db} --env {env} ({system})")
    lines: list[str] = []
    warnings: list[str] = []

    if ns.to:
        when = ns.to if ns.to == "latest" or ns.to.endswith("Z") else backupstate.norm_time(ns.to)
        have = [(label, hit) for label, hit in (("restored", roles["restored"]), ("previous", (roles["previous"] or {}).get("name"))) if hit]
        if have:
            raise PlatformError(f"{db}/{env} already has a {have[0][0]} instance {have[0][1]}; discard it first: /resource:restore {db} --env {env} --discard")
        row = backupstate.database_state(system, db, env, ctx, backup=True, state=state)
        if row["backup"]["state"] == "unknown":
            raise PlatformError(f"cannot read the cluster: {row['backup']['error']}")
        pts = backupstate.restore_points(row)
        point = None
        at, newest = backupstate.parse_time(when), backupstate.parse_time(pts["latest"])
        newer = when == "latest" or bool(at and (not newest or at > newest) and at <= backupstate.parse_time(_now()))
        if newer and pts["earliest"] and not ns.dry_run:   # #1460: the newest writes still wait in the primary's pg_wal
            point, warn = _switch_wal(roles["active"], kns, ctx, pts["latest"])
            warnings += [warn] if warn else []
            if point and when != "latest":
                row = backupstate.database_state(system, db, env, ctx, backup=True, state=state)
                pts = backupstate.restore_points(row) if row["backup"]["state"] != "unknown" else pts
        server = backupstate.source_server(row, state, when, system, db) if (when != "latest" or pts["earliest"]) else None
        if server is None and newer and ns.dry_run and pts["earliest"]:
            server = backupstate.current_archive(state, system, db)
        if server is None:   # spec 154 (#559): name the way out; right after go-live no backup has completed yet
            first = not pts["earliest"]
            raise PlatformError(f"{when} is outside the restore points of {db}/{env}: earliest {pts['earliest'] or 'none'}, latest {pts['latest'] or 'none'}"
                                + ("; no backup of it has completed yet" if first else ""),
                                hint=f"take a backup now with /resource:backup {db} --env {env}, then run the restore again"
                                     if first or when == "latest" or (pts["latest"] and when > pts["latest"]) else None)
        name = f"{system}-{db}-g{base_state['next']}"
        new["clusters"].append({"name": name, "role": "restored", "from": {"server": server, "to": when}})
        new["next"] = base_state["next"] + 1
        title = f"chore(restore): restore {db}/{env} to {when}"
        action = "restore"
        if newer:
            r.will_do.append(f"switch the WAL segment of {roles['active']} and wait up to {int(ARCHIVE_WAIT_S // 60)} minutes until it is "
                             "archived, so the copy has the newest writes")
        r.will_do += [f"add the restored instance {name} (from {server}, to {when}) to restore-state.yaml and regenerate manifests (render.py)",
                      f"commit '{title}' and bring it to {kns} (Argo CD pull request if addon-{db}-{env} exists, else applied directly)",
                      f"wait up to 30 minutes for {name} to be ready"]
        old_major = _major_before_upgrade(base_state, server)
    elif ns.switch:
        if not roles["restored"]:
            raise PlatformError(f"{db}/{env} has no restored instance to switch to; restore one first: /resource:restore {db} --env {env} --to <time>")
        name, old = roles["restored"], roles["active"]
        cl = _read_cluster(name, kns, ctx)
        if not backupstate.cluster_ready(cl):
            raise PlatformError(f"{db}/{env}: the restored instance {name} is not ready ({backupstate.cluster_phase(cl)})")
        for c in new["clusters"]:
            if c["name"] == name:
                c["role"] = "active"
            elif c["name"] == old:
                c["role"], c["until"] = "previous", _now()
        archives = new.get("archives")
        if archives:      # spec 121 (changed after review): the switched generation archives to its own server, the old one keeps its archive
            frm = next((c.get("from") or {} for c in new["clusters"] if c["name"] == name), {})
            major = next((a["major"] for a in archives if a["server"] == frm.get("server")), archives[-1]["major"])
            for c in new["clusters"]:
                if c["name"] == old:      # the previous cluster keeps the archive it wrote to; the new active one gets the entry below
                    c["archive"] = c.get("archive") or archives[-1]["server"]
            if name not in {a["server"] for a in archives}:
                archives.append({"server": name, "major": major})
        title = f"chore(restore): switch {db}/{env} to {name}"
        action = "switch"
        what = f"switch {db}/{env} from {old} to {name}"
        r.will_do += [f"make {name} the active instance and {old} previous in restore-state.yaml; regenerate manifests (render.py)",
                      f"commit '{title}' and bring it to {kns}",
                      f"delete ScheduledBackup {system}-{db} (recreated for {name})",
                      f"point Secret {system}-{db}-app at {name}-rw and detach it from CloudNativePG",
                      f"delete the pods of the components that use {db} and wait for their rollout"]
    else:
        name = roles["restored"] or (roles["previous"] or {}).get("name")
        if not name:
            left = leftover_clusters(system, db, kns, state, ctx)
            if not left:
                raise PlatformError(f"{db}/{env} has no restored or previous instance to discard")
            return _finish_leftover(ns, left[0], kns, ctx, r, repo)
        role = "restored" if roles["restored"] else "previous"
        new["clusters"] = [c for c in new["clusters"] if c["name"] != name]
        title = f"chore(restore): discard {name} of {db}/{env}"
        action = "discard"
        what = f"discard {name} ({role}) of {db}/{env} and its volumes"
        r.will_do += [f"remove {name} from restore-state.yaml; regenerate manifests (render.py)",
                      f"commit '{title}' and bring it to {kns}",
                      f"delete the cluster {name} and wait until its volumes are gone"]

    if (ns.switch or ns.discard) and env == PROD and ns.confirm != PROD and not ns.dry_run:
        raise PlatformError(f"would {what}; nothing was changed: add --confirm {PROD} to do it")
    if ns.dry_run:
        if ns.json:
            r.emit(True, True)
        else:
            print("\n".join([f"## {r.title}  (dry run - nothing was changed)", *(f"will_do: {s}" for s in r.will_do)]))
        return 0
    gitops.require_clean(repo)
    if not ns.json:     # the plan a --dry-run prints, so a restore needs no separate preview (journey 35)
        print("\n".join([f"## {r.title}", *(f"will_do: {s}" for s in r.will_do)]), flush=True)
    if ns.to and warnings:      # #1460: said before the restore starts, so a failure below does not hide it
        print("\n".join(f"WARNING: {w}" for w in warnings), file=sys.stderr if ns.json else sys.stdout, flush=True)

    try:
        backupstate.write_restore_state(app_dir, env, db, new)
    except backupstate.StateError as e:
        raise PlatformError(str(e)) from e
    gitops.render(repo)
    r.did.append(f"updated restore-state.yaml and regenerated {len(gitops.rendered_changes(repo))} file(s)")
    via_argo = _publish(repo, app_dir, ns, title, action, kns, r)

    if ns.to:
        _wait_ready(name, kns, ctx, db, env)
        reached = _check_reached(name, kns, ctx, db, env, roles["active"], point) if point and when == "latest" else None
        lines = [f"restored {db}/{env} to {when} as {name}; components still use {roles['active']}",
                 f"check it: /resource:query {db} --env {env} --copy g{base_state['next']} \"SELECT …\"",
                 f"switch to it: /resource:restore {db} --env {env} --switch"]
        if old_major:
            lines.insert(1, f"the restored instance runs {db} {old_major[0]} (the data from before the upgrade to {old_major[1]})")
        lines += [f"WARNING: {w}" for w in [*warnings, reached] if w]
        r.data = {"result": "restored", "cluster": name, "to": when, "warnings": [w for w in [*warnings, reached] if w]}
    elif ns.switch:
        if via_argo:
            _delete_scheduled_backup(f"{system}-{db}", kns, ctx)
        secret_name = f"{system}-{db}-app"
        try:
            secret = backupstate.get_json(["secret", secret_name, "-n", kns], ctx)
        except backupstate.ReadError as e:
            raise PlatformError(f"switched in git, but cannot read Secret {secret_name}: {e}") from e
        ops = _retarget_secret(secret, old, name)
        if ops:
            _write(["patch", "secret", secret_name, "-n", kns, "--type=json", "-p", json.dumps(ops)], ctx, f"cannot patch Secret {secret_name}")
        r.did.append(f"Secret {secret_name} points at {name}-rw")
        users = [c.name for c in m.components if db in c.uses and m.instance(c.name, env) is not None]
        for c in users:
            _write(["delete", "pod", "-n", kns, "-l", f"app={c}"], ctx, f"cannot delete the pods of {c}")
        for c in users:
            _write(["rollout", "status", f"deployment/{c}", "-n", kns, "--timeout=300s"], ctx, f"{c} did not roll out again", timeout=360)
        r.did.append(f"restarted {', '.join(users) or 'no component'}")
        lines = [f"switched {db}/{env} to {name}; {old} is previous (no connections); discard it with /resource:restore {db} --env {env} --discard"]
        if ri.backup:
            lines += _first_backup_lines(system, db, env, name, kns, ctx, new)
        r.data = {"result": "switched", "cluster": name, "previous": old}
    else:
        _delete_copy(name, kns, ctx, f"addon-{db}-{env}" if via_argo else None)
        active = backupstate.cluster_roles(system, db, new)["active"]
        lines = [f"discarded {name} ({role}) of {db}/{env} and its volumes; {active} stays active, the backups in the bucket are unchanged"]
        r.data = {"result": "discarded", "cluster": name, "role": role}
    r.did += lines
    r.undo.append("git revert the commit and run the command again, or restore the state file from git history")
    if ns.json:
        r.emit(False, True)
    else:
        print("\n".join(lines))
    return 0
