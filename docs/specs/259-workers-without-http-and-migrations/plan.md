---
spec_id: 259-workers-without-http-and-migrations
shape: platform
spec_hash: 7ed2baa0c56d
summary: "`port: none` renders a worker Deployment without HTTP; `migrate` renders a Sync-hook Job before the Deployment; waits, status, component add/set, the Python image and docs follow"
tasks:
  - id: t1
    title: Render workers (port none, exec probes, validation, shared pod switch, reference docstring)
    files: [templates/gitops-app/scripts/render.py, templates/cluster-gitops/scripts/system_render.py, tests/cplat/test_render_worker_unit.py]
    covers: [AC-259.1, AC-259.2, AC-259.3, AC-259.9]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t2
    title: Model knows workers and migrate; smoke skips a worker
    files: [scripts/cplat/model.py, tests/cplat/test_model_worker_migrate_unit.py]
    covers: [AC-259.4]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t11
    title: Python template gives a migrations-only repo a PostgreSQL driver (dependency change)
    files: [templates/service-python/pyproject.toml]
    covers: []
    parallel_safe: true
    depends_on: []
    done: true
  - id: t3
    title: Python template ships the migrations in the image and checks them in CI
    files: [templates/service-python/Dockerfile, templates/service-python/.github/workflows/ci.yml, templates/service-python/CLAUDE.md, tests/cplat/test_service_python_migrations_unit.py]
    covers: [AC-259.8, AC-259.9]
    parallel_safe: true
    depends_on: [t11]
    done: true
  - id: t4
    title: Domain model guide, site pages, gitops-app CLAUDE.md and changelog fragment
    files: [docs/DOMAIN-MODEL.md, site/src/content/docs/concepts/domain-model.md, site/src/content/docs/scenarios/promote-safely.md, templates/gitops-app/CLAUDE.md.jinja, docs/changelog.d/259-workers-and-migrations.added.md]
    covers: [AC-259.10]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t5
    title: Render the migration Job (migrate validation, migrate_job, Deployment wave 2)
    files: [templates/gitops-app/scripts/render.py, templates/cluster-gitops/scripts/system_render.py, tests/cplat/test_render_migrate_unit.py]
    covers: [AC-259.5, AC-259.7, AC-259.9]
    parallel_safe: true
    depends_on: [t1]
    done: true
  - id: t6
    title: Ship and promotion waits end red on a failed migration; prod PR names the command
    files: [scripts/cplat/envwait.py, scripts/cplat/ship.py, scripts/cplat/promote.py, tests/cplat/test_waits_migration_unit.py]
    covers: [AC-259.6]
    parallel_safe: true
    depends_on: [t2]
    done: true
  - id: t7
    title: system status shows migration failed with the Job's name
    files: [scripts/cplat/status.py, tests/cplat/test_status_migration_unit.py]
    covers: [AC-259.4, AC-259.6]
    parallel_safe: true
    depends_on: [t2]
    done: true
  - id: t8
    title: component add writes migrate; component set --migrate and --migrate off
    files: [scripts/cplat/compose.py, tests/cplat/test_compose_migrate_unit.py]
    covers: [AC-259.8]
    parallel_safe: true
    depends_on: [t5]
    done: true
  - id: t9
    title: /component:add and /component:set document migrate, component plugin bump
    files: [plugins/component/commands/add.md, plugins/component/commands/set.md, plugins/component/README.md, plugins/component/.claude-plugin/plugin.json, .claude-plugin/marketplace.json, docs/rules/plugins/component/commands/add.yml, docs/rules/plugins/component/commands/set.yml]
    covers: [AC-259.8]
    parallel_safe: true
    depends_on: [t8]
    done: true
  - id: t10
    title: End-to-end steps for a worker and a migration (success and failure) in dev
    files: [tests/e2e/run.sh]
    covers: [AC-259.1, AC-259.5, AC-259.6]
    parallel_safe: true
    depends_on: [t5, t6, t7]
    done: true
human_steps:
  - "Create the ADR named in design.md (Decisions): `cplat adr add migrations-as-sync-hook --decision \"A component's database migration runs as an Argo CD Sync hook Job (wave 1) in its own application, before its Deployment (wave 2); a failed migration fails the sync and keeps the old version\"`, then fill in its MADR sections"
  - "Only if `cplat platform rules check` reports the prompts over `baseline.prompt_bytes` after t9: run the quick-task and build benchmarks, then `cplat platform rules rebaseline --reason \"/component:add and set gain migrate\"` and commit docs/rules/register.yml"
  - "Run tests/e2e/run.sh on a local machine with the release candidate (it needs a cluster) and record the worker and migration steps in the verification"
---

# Plan — 259 Workers without HTTP and migrations before rollout

Levels: t1, t2, t11 and t4 run at the same time. Then t3 (after t11, the dependency change), t5 (after t1, because it shares `render.py`), and t6 and t7 (both after t2). Then t8 (after t5) and t10 (after t5, t6 and t7). Then t9 (after t8). The binding interfaces are in [design.md](design.md), under Contract. This is the platform repo, so there is no gitops task. Adopting systems need `/platform:update` only to use the keys, and a Python component repo needs it only for the image change (AC-259.9).

## t1 — Render workers (port none, exec probes, validation, shared pod switch, reference docstring)

**Files:** templates/gitops-app/scripts/render.py, templates/cluster-gitops/scripts/system_render.py, tests/cplat/test_render_worker_unit.py
**Covers:** AC-259.1, AC-259.2, AC-259.3, AC-259.9
**Goal:** `port: none` renders a Deployment without `PORT`, ports, HTTP probes, Service or HTTPRoute, with exec probes when declared. Every validation line matches design.md. Every system without the keys renders byte-identical files.

**Implementation notes:**
- `validate_component` (non-external, non-schedule branch):
  - With `spec.get("port") == "none"`, run the worker checks in design.md order: website, `expose`, `metrics`, `probes.liveness|readiness`, other probes keys, `probes.exec` shape.
  - The `probes needs liveness and readiness` check applies only to a numeric port. `probes` stays optional for a worker. `port` stays required (`missing 'port'`).
  - With a numeric port, `probes.exec` gives its line. Note that `"exec" in probes` would also fail today's liveness/readiness check: give the exec line first.
- Put the worker `provides` check (request API types `REQUEST_API_TYPES`) in `validate_apis`, or right after it in `load_system`, where API types are known. Use the exact design.md line.
- `workload_pod(..., http: bool, probes: bool = True)`: `http` adds `PORT` and `ports`. With `probes`: the `httpGet` probes when `http`, else the exec probes from `svc["probes"]["exec"]` when present, with today's periods and thresholds. Keep the key order. `cronjob()` passes `http=False, probes=False`.
- `deployment()`: `http = svc.get("port") != "none"`.
- Overlay loop: a worker gets no `service.yaml` and no `httproute.yaml`. Everything else (autoscaler files, secrets, kustomization) is unchanged.
- Docstring reference: `port: none` and `probes: {exec: [...]}` with a short example next to `schedule`.
- Run `uv run scripts/sync-template-copies.py`.
- Unit tests: `workload_pod` with `http=False, probes=True` and exec probes; `deployment()` for a worker; `http=True` equals today's container.

**Done when:** the acceptance tests for AC-259.1, AC-259.2 and AC-259.3, and the render part of AC-259.9, pass. The golden overlays, policy tests, spec 258 render tests, `test_system_render_114.py` and the spec 226 parity stay green, and `scripts/sync-template-copies.py --check` passes.

## t2 — Model knows workers and migrate; smoke skips a worker

**Files:** scripts/cplat/model.py, tests/cplat/test_model_worker_migrate_unit.py
**Covers:** AC-259.4
**Goal:** cplat code can tell a worker and read a component's `migrate`. Every smoke path from spec 258 skips a worker with `<component>: no URL (worker), smoke skipped`.

**Implementation notes:**
- `Component.worker: bool = False` (`entry.get("port") == "none"`) and `Component.migrate: tuple[str, ...] = ()`. `migrate` is set only from a non-empty list of strings, else `()`. Set both in `_component`.
- `Model.no_url_reason`: after the `"scheduled"` check, return `"worker"` when `c.worker`.
- Module function `migrate_job_name(component) -> str` per design.md.
- `to_dict()` stays unchanged.
- Unit tests: `no_url_reason` for a worker, a scheduled component and an HTTP component; `migrate` parsing of a list, a string and a missing key; `migrate_job_name` for a long name; and `smoke.dev_url` against a worker model (it returns the skip line).

**Done when:** `tests/cplat/test_model_worker_migrate_unit.py` and the smoke part of the AC-259.4 acceptance tests pass, `cplat model show --json` is unchanged for the existing fixtures, and the spec 226 parity and the spec 258 smoke-skip tests stay green.

## t11 — Python template gives a migrations-only repo a PostgreSQL driver (dependency change)

**Files:** templates/service-python/pyproject.toml
**Covers:** none (dependency change only, #1218)
**Goal:** A new repo created with `needs_migrations` and `needs_database: none` has a driver, so `alembic upgrade head` can reach the platform's PostgreSQL.

**Implementation notes:**
- Add `"psycopg2-binary>=2.9",` under `{%- if needs_migrations and needs_database == "none" %}`, right after the `alembic` line. Keep the Jinja whitespace control, so that every other combination of answers renders byte-identical.
- `pyproject.toml` is in `_skip_if_exists`, so existing repos keep theirs (design.md, Decisions).

**Done when:** rendering the template with `needs_migrations=true, needs_database=none` lists `psycopg2-binary`, and every other combination of answers renders unchanged.

## t3 — Python template ships the migrations in the image and checks them in CI

**Files:** templates/service-python/Dockerfile, templates/service-python/.github/workflows/ci.yml, templates/service-python/CLAUDE.md, tests/cplat/test_service_python_migrations_unit.py
**Covers:** AC-259.8, AC-259.9
**Goal:** An image built with `needs_migrations` runs `alembic upgrade head` against `DATABASE_URL`, and CI proves it once per build. A repo without migrations renders byte-identical files.

**Implementation notes:**
- `Dockerfile`: the two `COPY` lines in the runtime stage, inside `{% if needs_migrations %}`, per design.md.
- `ci.yml`: the `migrate-image` job per design.md, inside `{% if needs_migrations and needs_database != "mysql" %}`.
  - Keep the `${{ '{{' }} … {{ '}}' }}` escape pattern.
  - Use the pinned action SHAs already in the file.
  - Pin the postgres service image as `tag@sha256:<digest>`. Resolve the digest with `docker buildx imagetools inspect`.
  - The URL carries no password (`postgresql://postgres@127.0.0.1:5432/postgres`).
  - Add `migrate-image` to `docker-publish.needs` under the same condition.
- `CLAUDE.md` (template), Deployment section, under `needs_migrations`: one sentence. The platform runs `alembic upgrade head` in the cluster before each rollout (`migrate` in the system's `system.yaml`). Migrations must run in a transaction or be safe to repeat, and must stay compatible with the previous version.
- Unit tests render the template files with copier (or Jinja with the copier answers), with and without `needs_migrations`. They assert:
  - the `COPY` lines;
  - the job and its `docker run … alembic upgrade head`;
  - the `docker-publish` needs;
  - the `psycopg2-binary` line from t11 for `needs_database: none`;
  - identical output without migrations.
- Check: `scripts/` pinned-Actions check and `devbox run smoke-service` stay green.

**Done when:**
- the AC-259.8 template acceptance tests pass;
- `tests/cplat/test_service_python_migrations_unit.py` passes;
- the pinned-Actions check passes;
- `copier copy ./templates/service-python /tmp/x --defaults --data project_name=x --data needs_migrations=true --data needs_database=postgres`, then `docker build`, succeeds locally.

## t4 — Domain model guide, site pages, gitops-app CLAUDE.md and changelog fragment

**Files:** docs/DOMAIN-MODEL.md, site/src/content/docs/concepts/domain-model.md, site/src/content/docs/scenarios/promote-safely.md, templates/gitops-app/CLAUDE.md.jinja, docs/changelog.d/259-workers-and-migrations.added.md
**Covers:** AC-259.10
**Goal:** The release documents `port: none`, exec probes and `migrate`. The guide says migrations must run in a transaction or be safe to repeat, and must stay compatible with the version before (a rollback does not undo them).

**Implementation notes:**
- `DOMAIN-MODEL.md` key table: `port` (number or `none`), `probes` (`{liveness, readiness}` or `{exec}`), and `migrate` on the service component row.
- `DOMAIN-MODEL.md` section `### Workers without HTTP`, with a `<!-- sample: illustration -->` example. It covers what is left out, the refused combinations, exec probes, no probes means restart on exit only, and the smoke skip line.
- `DOMAIN-MODEL.md` section `### Migrations before rollout`. It covers:
  - the Job: Sync hook wave 1, Deployment wave 2, same image, env and secrets, no retry, 600 s;
  - a failure keeps the old version; the status line and the log command;
  - it runs on every sync, prod included, and the prod PR names the command;
  - the three rules: transactional or repeatable, backward compatible, no downgrade on rollback (spec 256);
  - `migrate` needs a database in `uses`;
  - the Python template's `alembic upgrade head` and `/component:set --migrate`.
- Site `concepts/domain-model.md`: two short paragraphs that link to the guide. `scenarios/promote-safely.md`: one paragraph on migrations in a promotion (A4, A7).
- `templates/gitops-app/CLAUDE.md.jinja`: one line each for `port: none` and `migrate`.
- Changelog fragment in the format of `docs/changelog.d/README.md`: the keys, `/component:set --migrate`, the Python image change, and when `/platform:update` is needed.

**Done when:** the docs part of the AC-259.10 acceptance tests passes, `scripts/check-docs.py` and the Markdown link check are green, the site builds (`npm ci && npm run build` in `site/`), and `cplat platform pr-check` finds the fragment.

## t5 — Render the migration Job (migrate validation, migrate_job, Deployment wave 2)

**Files:** templates/gitops-app/scripts/render.py, templates/cluster-gitops/scripts/system_render.py, tests/cplat/test_render_migrate_unit.py
**Covers:** AC-259.5, AC-259.7, AC-259.9
**Goal:** `migrate` renders `migrate-job.yaml` per instance and the Deployment's wave annotation, exactly as in design.md, and refuses the cases of AC-259.7.

**Implementation notes:**
- Add `migrate` to `SERVICE_KEYS` and `migrate-job.yaml` to `MANAGED_FILES`. Copy `migrate` onto `svc`.
- `validate_component`: the list shape check and the `schedule` refusal (design.md order). External and library components keep today's lines.
- Once resources are validated (`load_system`), check `migrate needs a database resource in uses` against the resources' `type == "database"`.
- `migrate_job_name()` and `migrate_job(app, svc, env, obs, resources, events)` per design.md. The pod is `workload_pod({**svc, "command": svc["migrate"]}, …, http=False, probes=False)` plus `restartPolicy: Never`. No YAML anchors: build fresh dicts.
- `deployment()`: add `metadata.annotations` with sync-wave `"2"` only when `svc.get("migrate")`.
- Overlay loop: add `migrate-job.yaml` for a non-scheduled component with `migrate`.
- Docstring reference: `migrate` with its rules.
- Run `uv run scripts/sync-template-copies.py`.
- Unit tests: the Job's fields and labels (no `app` label); a worker with `migrate`; the kustomization lists the file; the Deployment annotation; each AC-259.7 line.

**Done when:** the acceptance tests for AC-259.5 and AC-259.7 pass, the render part of AC-259.9 stays green (golden overlays unchanged), and `scripts/sync-template-copies.py --check` passes.

## t6 — Ship and promotion waits end red on a failed migration; prod PR names the command

**Files:** scripts/cplat/envwait.py, scripts/cplat/ship.py, scripts/cplat/promote.py, tests/cplat/test_waits_migration_unit.py
**Covers:** AC-259.6
**Goal:** A ship or promotion wait whose sync hit a failed `-migrate` hook ends red at once. The line names the Job and the `kubectl logs` command, even while Argo CD retries.

**Implementation notes:**
- `envwait.migration_failure(status)` and `envwait.migration_line(ctx, failure)` per design.md. They are pure, with no kubectl call.
- `envwait.judge`: insert the check after `at(rev)` and before the `operationState` phase check.
- `ship.argo_health`: check at the top of each successful poll, before the image and revision checks. Return the line.
- `promote.py`: for each promoted component whose entry has a `migrate` list, append `- <c> runs \`<migrate joined by spaces>\` before its new version starts (migration)` to the PR body, before the evidence section. Only the body changes.
- Unit tests:
  - a failed hook of the current revision gives red with the exact line, in both `judge` and `argo_health` (with `run` faked);
  - a failed hook of an older revision is ignored;
  - `phase: Running` with a failed hook in `syncResult` gives red;
  - no hook gives today's results;
  - the promotion body with and without `migrate`.

**Done when:** `tests/cplat/test_waits_migration_unit.py` and the waiting part of the AC-259.6 acceptance tests pass, and the existing envwait, ship deploy, promote and spec 258 wait tests stay green.

## t7 — system status shows migration failed with the Job's name

**Files:** scripts/cplat/status.py, tests/cplat/test_status_migration_unit.py
**Covers:** AC-259.4, AC-259.6
**Goal:** `/system:status` shows `migration failed (<job>)` for an instance whose migration Job failed. A worker's cell is like any other.

**Implementation notes:**
- `_migration_of(namespace, job, context) -> dict` per design.md, through `sh`. It never raises; `NotFound` means `none`.
- `collect_all`: when `c.migrate`, set `cells[env]["migration"] = {"job": model.migrate_job_name(c.name), "state": …}`. Components without `migrate` make no call.
- `_cell`: append `  migration failed (<job>)` only for `failed`.
- Unit tests use canned `sh` output:
  - failed, complete, running, not found, unreadable, and no context;
  - a worker row with `scale` shows replicas as today;
  - output unchanged for a system without `migrate`.

**Done when:** `tests/cplat/test_status_migration_unit.py` and the status parts of the AC-259.4 and AC-259.6 acceptance tests pass, and the existing status tests stay green.

## t8 — component add writes migrate; component set --migrate and --migrate off

**Files:** scripts/cplat/compose.py, tests/cplat/test_compose_migrate_unit.py
**Covers:** AC-259.8
**Goal:** One PR writes or removes `migrate` as design.md lists it. The tree is restored when the render refuses it.

**Implementation notes:**
- Parser: `--migrate TEXT` ("with set: the migration command run before each rollout, split like a shell line; off removes it").
- Refusals before any edit, per design.md: `--migrate` on add or remove; `--migrate` with `--instance` (extend that check); an empty `--migrate`. Extend the "nothing to change" check and hint.
- `add`: read `needs_migrations` from the answers text already fetched. Write `MIGRATE_PYTHON = ["alembic", "upgrade", "head"]` when it is true, there is no `--schedule`, and a `--uses` name is a `database` resource in `data["resources"]`. Otherwise, when it is true, add the next-step line. Extend the `will_do` add line.
- `set`: `--migrate off` pops `migrate`; any other text sets `shlex.split(text)`. Edit the round-trip entry in place.
- On a render failure after `--migrate`, call `restore_tree(repo)`. Map `unknown key 'migrate'` to the design.md hint.
- Unit tests:
  - add with and without a database `--uses`, and with `needs_migrations` false;
  - set, set off, and the refusals;
  - the restore and the hint on a render failure.

**Done when:** `tests/cplat/test_compose_migrate_unit.py` and the compose part of the AC-259.8 acceptance tests pass, and the existing compose tests (`test_compose*`, `test_plugins_114.py`) stay green.

## t9 — /component:add and /component:set document migrate, component plugin bump

**Files:** plugins/component/commands/add.md, plugins/component/commands/set.md, plugins/component/README.md, plugins/component/.claude-plugin/plugin.json, .claude-plugin/marketplace.json, docs/rules/plugins/component/commands/add.yml, docs/rules/plugins/component/commands/set.yml
**Covers:** AC-259.8
**Goal:** The slash commands advertise `--migrate` and say what `add` writes for a component with migrations.

**Implementation notes:**
- `set.md` description: add `[--migrate "<arg> …"|off]`. Body: one sentence that it runs before every rollout and needs a database in `uses`.
- `add.md` body: one sentence that a Python component created with migrations gets `migrate: [alembic, upgrade, head]` when it uses a database.
- Keep the descriptions within the frontmatter limit. A new rule sentence gets its reason and an entry in the matching `docs/rules/.../*.yml`. If no rule sentence changes, the `.yml` files stay as they are.
- README row of `/component:add`, `set`, `remove`: mention `--migrate`.
- Bump `component` from 1.35.0 to 1.36.0 in `plugin.json` and `marketplace.json`.
- Run `cplat platform rules check`; if the total is over the baseline, see human_steps.

**Done when:** `cplat platform rules check`, `devbox run validate` and `tests/cplat/test_plugins_114.py` pass, and the plugin part of the AC-259.8 acceptance tests passes.

## t10 — End-to-end steps for a worker and a migration (success and failure) in dev

**Files:** tests/e2e/run.sh
**Covers:** AC-259.1, AC-259.5, AC-259.6
**Goal:** On a real cluster, a worker runs without a Service. A good migration completes before the new pods start. A failing migration fails the sync and leaves the old pods running.

**Implementation notes:**
- A new optional section in the style of the spec 258 scheduled-component section, with its own prefix and its time budget printed.
- Worker: add `e2e-worker` to `system.yaml`:
  - `port: none`, `probes: {exec: [...]}`;
  - an image the run already builds, with a command that keeps running under a read-only root filesystem;
  - resources that satisfy the enforced guard rails.
  Render and apply. Assert that no `service.yaml` exists and the pod becomes Ready.
- Migration success: an existing database resource of the run, and a component with `migrate` set to a command that exits 0 after writing a row (or simply exits 0). Sync through Argo CD and wait. Assert that the Job `<c>-migrate` completed with a `completionTime` earlier than the new ReplicaSet's `creationTimestamp`.
- Migration failure: pin a new tag (or change `env` to force a new ReplicaSet) with a `migrate` command that exits non-zero.
  - Assert that the app's `operationState.phase` becomes `Failed`, or shows a failed `-migrate` hook.
  - Assert that the old ReplicaSet's pods stay Ready and no pod of the new template exists.
  - Assert that `cplat system status --json` shows `migration.state == "failed"`.
- Clean up: remove both components, render, and delete what Argo CD's prune would delete.

**Done when:** `tests/e2e/run.sh` passes on a local machine with the release candidate (see human_steps), and the acceptance checks that read the script for AC-259.5 and AC-259.6 pass.
