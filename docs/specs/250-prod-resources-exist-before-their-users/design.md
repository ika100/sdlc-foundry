# Design — 250 Prod resources exist before their users arrive

## Decisions

1. **An in-cluster database whose instance in `<env>` has a `backup` has that instance there, with or without a running consumer**
   (AC-250.1, AC-250.6, assumption A1). One new function in `render.py`, `backup_databases(cfg, env)`, answers it. `addons_in`,
   `resource_instances` and `backup_buckets` read it, so the database's `addons/<env>/<db>/` and its bucket's `addons/<env>/<bucket>/`
   render in the backup PR, and `operator_files` (which reads `resource_instances`) adds CloudNativePG as it does for a used database.
   An external database cannot have a `backup` (`render.py` refuses it), so the rule only ever adds in-cluster instances.
2. **`backup_buckets` drops its `uses_in` check.** With decision 1, every database backup in `<env>` belongs to an instance that
   exists in `<env>`, so its `to` is always a backup target there. Spec 139's decision 6 ("no database instance without a
   component") is replaced by this spec; the spec 139 test that pins it changes with the rule (t1).
3. **Nothing a component sees changes.** Component overlays still take resource variables only from their own `uses`. A backup-only
   database's app Secret `<system>-<db>-app` (written by CloudNativePG) is read by no overlay until a component that uses the
   database runs in `<env>` (AC-250.1, second sentence).
4. **The addon files do not depend on the consumers.** `database_cluster`, the ObjectStore, the waits and the ScheduledBackup read
   only the resource's own values, and `bucket_files` reads only the bucket's. So the promotion PR, which only adds component
   overlays and the guard-rail policy, changes no file under `addons/prod/` that the backup PR rendered (AC-250.3). The 90 s bound is
   measured in a journey (assumption A3), not in CI.
5. **The model applies the same rule twice, as for spec 139:** `scripts/cplat/model.py` (`build`) and its port in `render.py`
   (`model_document`, held equal by the spec 226 tests). `system wait` takes its apps from the model (`envwait.env_targets`), so after
   the backup PR merges it waits for `addon-<db>-<env>` and `addon-<bucket>-<env>` and ends `READY: 2 app(s) in prod` (AC-250.2) with
   no change in `envwait.py` for that. Restore, status and doctor see the instance through the same model. Both files change in one
   task, because the spec 226 equality test fails while only one of them has the rule.
6. **`resource backup --off` refuses on a backup-only instance** (AC-250.4, assumption A2), before the dry run and before any write,
   because the stateful addons ApplicationSet never prunes and the database would keep running unmanaged. "Backup-only" uses the
   render rule: no component in the model (`model.load_dir`) has the database in `uses` and `<env>` in its environments. `cplat
   resource remove` is not touched.
7. **Per-app seconds are measured in `envwait.watch` and kept by `waits.record`** (AC-250.5). `watch` already polls every app; it
   notes, per app, the seconds from the wait's start to the poll where the app turned `reached` and stayed so. It prints them on one
   `TIMES:` line right after the verdict line (the TIMEOUT hint stays the last line, which callers and tests read), and hands them to
   `waits.note_apps`, which the innermost `waits.record` writes into its wait entry. So `system wait`, `cluster wait`, and every
   ship step that runs `watch` inside its own `waits.record` (`system ship land`, `system ship next --wait`) keep them in their run
   record without threading a value through each caller; a wait run outside a ship writes them into its own `wait` run record, which
   is what a journey measures.
8. **No ADR.** The render rule is a refinement of spec 139's instance rule and lives in `render.py`; the timing is feature-local.

## Modules

| Module | Responsibility | New / changed |
|---|---|---|
| `templates/gitops-app/scripts/render.py` | `backup_databases`; `backup_buckets`, `addons_in`, `resource_instances` and the model port use it | changed |
| `templates/cluster-gitops/scripts/system_render.py` | byte copy of `render.py` (`scripts/sync-template-copies.py`) | changed |
| `scripts/cplat/model.py` | the same instance rule in `build` | changed |
| `scripts/cplat/dbbackupset.py` | the `--off` guard | changed |
| `scripts/cplat/envwait.py` | per-app seconds, the `TIMES:` line, `waits.note_apps` | changed |
| `scripts/cplat/waits.py` | `note_apps`; `record` writes `apps` into the wait entry | changed |

## Contract

### Render (`render.py`)

```python
def backup_databases(cfg: dict, env: str) -> set[str]:
    """The in-cluster databases whose instance in `env` has a `backup` (spec 250): each has its instance in `env` without a
    running consumer."""
    # {r for r, rc in cfg["resources"].items() if rc["type"] == "database" and not rc["envs"][env]["external"]
    #  and rc["envs"][env].get("backup")}

def backup_buckets(services, cfg, env) -> set[str]       # the env backup's `to` | the `to` of every database backup in env
def addons_in(services, env, cfg) -> list[str]           # today's names | backup_databases(cfg, env)
def resource_instances(system) -> list[tuple[str, str, str, bool]]   # used, a backup target, or in backup_databases
```

Rendered in `<env>` for a database `<db>` with `instances.<env>.backup: {to: <bucket>}` and no running consumer: exactly the files a
running consumer would get, byte for byte: `addons/<env>/<db>/{cluster.yaml, objectstore.yaml, scheduledbackup.yaml,
kustomization.yaml}` plus `bucket-wait-job.yaml` (in-cluster bucket) and `plugin-wait-job.yaml` (operators not owned);
`addons/<env>/<bucket>/` as spec 139 renders it; `<db>` and `<bucket>` in the elements of the `<system>-addons-<env>`
ApplicationSet. No file under `overlays/<env>/` and no component Application. Without a `backup` and without a consumer: nothing
(AC-250.6).

### Model (`model.py`, `render.py` `model_document`)

A backup-only database instance is a `ResourceInstance` as for a used one: `argo_application: "addon-<db>-<env>"`, `secret:
"<system>-<db>-app"`, `external: false`, `backup: {to, schedule, retention}`, sizing, version and pin as for a used one. Its bucket
is listed in `<env>` as spec 139 lists a backup target.

### `cplat resource backup <db> --env <env> --off`

On an instance that exists only because of its backup (no component that runs in `<env>` uses `<db>`), with or without `--dry-run`:
exit 1, nothing written, the error line

```
resources.<db>.instances.<env>: <db> in <env> exists only because of its backup (no component that runs in <env> uses it); turning the backup off would leave an unmanaged database (stateful addons are never pruned)
```

with the hint `keep the backup, or first run a component that uses <db> in <env>`. With a running consumer `--off` works as today.

### `cplat system wait` / `cplat cluster wait` output

Every verdict (`READY:`, `RED:`, `TIMEOUT:`) is followed, as the second line, by:

```
TIMES: <app> <n>s, <app> <n>s, <app> not healthy
```

- one entry per app the wait waited for (shared apps such as `operator-lgtm` are left out, as they never hold the wait);
- `<n>`: whole seconds from the wait's start to the poll at which the app turned `reached` (Synced, Healthy, at the wanted
  revision, running its pin) and stayed `reached` until the wait ended; an app already there at the first poll is `0s`;
- healthy apps first, by seconds then name; then `<app> not healthy` for each other app, in the wait's order;
- `TIMES: none` when the wait had no apps.

The lines after it are unchanged (the shared-app warnings after READY, the per-app reasons, the hint and the `--refresh` command
after TIMEOUT, the last line still the command).

### Run record

```python
def note_apps(apps: dict[str, int | None]) -> None:
    """Per-app seconds until healthy (None: not healthy) for the innermost running `record`; merged, later values win; a no-op
    outside a `record`."""
```

`waits.record` adds `"apps": {"<app>": <int seconds> | null, ...}` to the wait entry it writes: in the run it attaches to
(`waits: [{"wait", "result", "seconds", "apps"}]`) and in an own run's `fields.wait` (`{"command", "result", "seconds", "apps"}`).
Without a noted app the key is absent, so every other wait's record is unchanged.
