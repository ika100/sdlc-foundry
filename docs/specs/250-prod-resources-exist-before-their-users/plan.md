---
spec_id: 250-prod-resources-exist-before-their-users
shape: platform
spec_hash: 83cd77d6a81e
summary: "An in-cluster database with a backup in an environment gets its instance, backup bucket and backup chain there without a running consumer (render.py backup_databases, the model the same), resource backup --off refuses on such an instance, and system wait names each app's seconds until healthy on a TIMES line and in the run record"
tasks:
  - id: t1
    title: render.py and model.py — a database with a backup has its instance without a consumer; the cluster-gitops copy; the spec 139 test of the old rule
    files: [templates/gitops-app/scripts/render.py, templates/cluster-gitops/scripts/system_render.py, scripts/cplat/model.py, tests/cplat/test_backup_bucket_139.py]
    covers: [AC-250.1, AC-250.2, AC-250.3, AC-250.6]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t2
    title: resource backup --off refuses on a database instance that exists only because of its backup
    files: [scripts/cplat/dbbackupset.py]
    covers: [AC-250.4]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t3
    title: system wait — per-app seconds until healthy on a TIMES line and in the run record
    files: [scripts/cplat/envwait.py, scripts/cplat/waits.py]
    covers: [AC-250.5, AC-250.2]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t4
    title: BACKUP-AND-RESTORE.md and the changelog fragment
    files: [docs/BACKUP-AND-RESTORE.md, docs/changelog.d/250-prod-resources-before-users.changed.md]
    covers: [AC-250.1, AC-250.4, AC-250.5]
    parallel_safe: true
    depends_on: []
    done: true
---

# Plan — 250 Prod resources exist before their users arrive

One level, four parallel tasks. t1 is the render rule (design decisions 1–5) in the renderer, its cluster-gitops copy and the
model, in one task because the spec 226 equality test needs both; t2 is the `--off` guard (decision 6); t3 the wait timings
(decision 7); t4 the guide and the fragment. The acceptance tests for this spec are written before the build and are not listed.

## t1 — render.py and model.py: a database with a backup has its instance without a consumer

**Files:** templates/gitops-app/scripts/render.py, templates/cluster-gitops/scripts/system_render.py, scripts/cplat/model.py, tests/cplat/test_backup_bucket_139.py
**Covers:** AC-250.1, AC-250.2, AC-250.3, AC-250.6
**Goal:** a backup on an in-cluster database instance renders the database, its bucket and the backup chain in that environment
whether or not a component runs there, and the model (both copies) lists the same instances, so `system wait` waits for their
addon apps after the backup PR.

**Implementation notes:**
- Add `backup_databases(cfg, env) -> set[str]` next to `backup_buckets` (contract in design.md).
- `backup_buckets`: add the `to` of every database backup in `env`, without the `uses_in` check; update its docstring (spec 250
  replaces spec 139's "exists in env because a component uses it").
- `addons_in`: union with `backup_databases(cfg, env)`. `resource_instances`: include `r in backup_databases(cfg, e)`, and update its
  docstring. `operator_files` then needs no change (it reads `resource_instances`).
- `render.py` model port (`model_document`, the `targets` / `used(...)` block): a database instance exists when used, or when it is
  in-cluster and its instance doc has a `backup`; the `targets` comprehension reads the backups of those databases, not only of used
  ones. Same change in `scripts/cplat/model.py` `build` (the block under the spec 139 comment), with the same comment.
- Do not touch `database_cluster`, `bucket_files` or anything under `overlays/`: the addon files must stay byte-identical to what a
  running consumer gets (AC-250.3).
- Copy `render.py` to `system_render.py` with `scripts/sync-template-copies.py` (its `--check` must pass).
- `tests/cplat/test_backup_bucket_139.py`: `test_a_database_backup_where_no_component_runs_creates_no_bucket_ac_139_1` pins the
  replaced rule; turn it into the new expectation (prod renders `orders-db` and `backups`) or delete it, naming spec 250 in a comment.

**Done when:** the AC-250.1, AC-250.3 (the "no file under `addons/prod/` changes" part), AC-250.6 acceptance tests and the model
part of AC-250.2 pass, plus `tests/cplat/test_backup_bucket_139.py`, the spec 226 model-document tests, `test_sync_template_copies.py`
and the resource render tests (`test_resources_115*`, `test_bucket_116_cmds.py`, `test_cache_118_cmds.py`, `test_broker_119_cmds.py`).

## t2 — resource backup --off refuses on a backup-only instance

**Files:** scripts/cplat/dbbackupset.py
**Covers:** AC-250.4
**Goal:** `cplat resource backup <db> --env <env> --off` refuses, before the dry run and before any write, when no component that
runs in `<env>` uses `<db>`, with the error line and hint of design.md.

**Implementation notes:**
- After the existing `--off` checks (an instance with a backup), load the model with `model.load_dir(app_dir)` and test
  `any(db in c.uses and env in c.environments for c in m.components)`; refuse with `PlatformError(<line>, hint=<hint>)` when false.
- The check runs for `--off` only; `--to`, `--schedule`, `--retention` and the one-off backup keep their rules. `cplat resource
  remove` is not touched.

**Done when:** the AC-250.4 acceptance tests pass, plus the existing `resource backup` tests (spec 187, spec 117).

## t3 — system wait: per-app seconds until healthy

**Files:** scripts/cplat/envwait.py, scripts/cplat/waits.py
**Covers:** AC-250.5, AC-250.2
**Goal:** every `system wait` / `cluster wait` verdict is followed by the `TIMES:` line of design.md, and the run record's wait entry
keeps the same seconds as `apps`.

**Implementation notes:**
- `waits.py`: `note_apps(apps)` stores into the innermost running `record` (a module-level stack pushed and popped by `record`);
  `record` passes the noted apps to `_add_wait` and to the own run's `fields.wait` as `"apps"`, and leaves the key out when none was noted.
- `envwait.watch`: keep `since: dict[str, float | None]` per non-shared target; on each poll set it to `waits.now() - begin` when the
  app's kind turns `reached` and back to None when it leaves `reached`.
- On every return (READY, RED at once or after the timeout, TIMEOUT), insert the `TIMES:` line as the second line and call
  `waits.note_apps` with `{app: int(seconds) | None}`. The TIMEOUT hint and command stay the last lines.
- `watch` keeps returning `(code, lines)`, so `promote.py` and `appship_joint.py` need no change.

**Done when:** the AC-250.5 acceptance tests and the READY part of AC-250.2 pass, plus `test_143_envwait.py`, the
`test_*wait*` tests and the system ship land tests that read wait output.

## t4 — BACKUP-AND-RESTORE.md and the changelog fragment

**Files:** docs/BACKUP-AND-RESTORE.md, docs/changelog.d/250-prod-resources-before-users.changed.md
**Covers:** AC-250.1, AC-250.4, AC-250.5
**Goal:** the guide says that a database backup creates the database instance and its backup chain in that environment at once,
and that `--off` is refused while no component runs there; the fragment says it and names the new `TIMES:` line.

**Implementation notes:**
- In the `to` bullet, replace "For a database backup, that happens once a component that uses the database runs there." with the
  new rule; keep the phrase "no component needs to use" (the spec 139 guide test reads it).
- Add a line to the `--off` sentence: refused on an instance that exists only because of its backup, and why.
- Fragment (format in `docs/changelog.d/README.md`): the render change for prod (the backup PR brings the database up, the
  promotion waits only for components), the `--off` guard, and the `TIMES:` line with `apps` in the run record. No migration: an
  existing system with a backup on a database no component uses in that environment gets the database on its next render.

**Done when:** `cplat platform pr-check` accepts the fragment and the docs link check passes.
