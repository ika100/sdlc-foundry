---
spec_id: 258-a-component-runs-on-a-schedule-as-a
shape: platform
spec_hash: 199cd606f948
summary: A service component with `schedule` renders a CronJob from the shared pod definition; pins, waits, status, smoke and component add/set handle it
tasks:
  - id: t1
    title: Render scheduled components as CronJobs (keys, validation, shared pod, policy, reference docstring)
    files: [templates/gitops-app/scripts/render.py, templates/cluster-gitops/scripts/system_render.py, tests/cplat/test_render_schedule_unit.py]
    covers: [AC-258.1, AC-258.2, AC-258.3, AC-258.8, AC-258.9]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t2
    title: Model knows a component's schedule and an instance's suspend
    files: [scripts/cplat/model.py, tests/cplat/test_model_schedule_unit.py]
    covers: [AC-258.4, AC-258.5]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t3
    title: Waits follow the pin in a CronJob and ignore its run health
    files: [scripts/cplat/envwait.py, scripts/cplat/ship.py, tests/cplat/test_waits_cronjob_unit.py]
    covers: [AC-258.4]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t4
    title: Domain model guide, site concept page, gitops-app CLAUDE.md and changelog fragment
    files: [docs/DOMAIN-MODEL.md, site/src/content/docs/concepts/domain-model.md, templates/gitops-app/CLAUDE.md.jinja, docs/changelog.d/258-scheduled-components.added.md]
    covers: [AC-258.9]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t5
    title: Smoke skip for components without a URL (ship, system ship, staging step, instance verify)
    files: [scripts/cplat/smoke.py, scripts/cplat/ship.py, scripts/cplat/appship_joint.py, scripts/cplat/staging_deploy.py, tests/cplat/test_smoke_skip_unit.py]
    covers: [AC-258.5]
    parallel_safe: true
    depends_on: [t2, t3]
    done: true
  - id: t6
    title: system status shows the last run, its result and suspended
    files: [scripts/cplat/status.py, tests/cplat/test_status_schedule_unit.py]
    covers: [AC-258.4]
    parallel_safe: true
    depends_on: [t2]
    done: true
  - id: t7
    title: component add --schedule/--command and set --schedule/--suspend/--resume
    files: [scripts/cplat/compose.py, tests/cplat/test_compose_schedule_unit.py]
    covers: [AC-258.6]
    parallel_safe: true
    depends_on: [t1]
    done: true
  - id: t8
    title: /component:add and /component:set flags, component plugin bump
    files: [plugins/component/commands/add.md, plugins/component/commands/set.md, plugins/component/README.md, plugins/component/.claude-plugin/plugin.json, .claude-plugin/marketplace.json, docs/rules/plugins/component/commands/add.yml, docs/rules/plugins/component/commands/set.yml]
    covers: [AC-258.6]
    parallel_safe: true
    depends_on: [t7]
    done: true
  - id: t9
    title: End-to-end step for a scheduled component in dev
    files: [tests/e2e/run.sh]
    covers: [AC-258.7]
    parallel_safe: true
    depends_on: [t1, t3, t6]
    done: true
human_steps:
  - "Only if `cplat platform rules check` reports the prompts over `baseline.prompt_bytes` after t8: run the quick-task and build benchmarks, then `cplat platform rules rebaseline --reason \"/component:add and set gain the schedule flags\"` and commit docs/rules/register.yml"
  - "Create the ADR named in design.md (Decisions): `cplat adr add workload-kind-from-keys --decision \"A component's workload kind follows from its keys (schedule makes a CronJob), never from a type\"`, then fill in its MADR sections"
  - "Run tests/e2e/run.sh on a local machine with the release candidate (it needs a cluster) and record the scheduled-component steps in the verification"
---

# Plan — 258 A component runs on a schedule as a CronJob

Levels: t1, t2, t3 and t4 run at the same time. Then t5 (after t2 and t3, because it shares `ship.py` with t3), t6 (after t2) and t7 (after t1). Then t8 and t9. The binding interfaces are in [design.md](design.md), under Contract. Adopting repos need `/platform:update` only once they use the keys (AC-258.8), so there is no gitops task.

## t1 — Render scheduled components as CronJobs (keys, validation, shared pod, policy, reference docstring)

**Files:** templates/gitops-app/scripts/render.py, templates/cluster-gitops/scripts/system_render.py, tests/cplat/test_render_schedule_unit.py
**Covers:** AC-258.1, AC-258.2, AC-258.3, AC-258.8, AC-258.9
**Goal:** `schedule` on a service component renders one `cronjob.yaml` per instance and nothing HTTP. The validation lines match the design.md table. Every system without the keys renders byte-identical files.

**Implementation notes:**
- Keys: add `schedule` and `command` to `SERVICE_KEYS`, and `schedule` and `suspend` to `INSTANCE_KEYS`. Add `cronjob.yaml` to `MANAGED_FILES`.
- `validate_component`:
  - With `schedule`, require only `image`; the `port`/`probes` loop and the probes shape check are skipped.
  - Check, in the design.md order: type service; the excluded keys `port`, `probes`, `expose`, `replicas`, `scale`, `metrics`; `provides`; `check_cron(f"components.{c}", ...)`; `command` (a non-empty list of `str`); `command` without `schedule`.
  - Put `schedule` and `command` on `svc`.
- `validate_instances`: per instance, check `schedule` (`check_cron(label, …)`, refused without the component's `schedule`), `suspend` (a bool, refused without a schedule), and `replicas`/`scale` on a scheduled component. The effective values go into `eff["schedule"]` and `eff["suspend"]` (default `False`) only for a scheduled component, so `_eff` of every other component is unchanged.
- Shared pod: `workload_pod(app, svc, env, obs, resources, events, http: bool) -> dict` builds the container in today's key order: `name`, `image`, [`command`], [`ports`], `env`, `envFrom`, `resources`, [probes], `securityContext`, `volumeMounts`. It adds `PORT`, `ports` and the probes only when `http`. `deployment()` calls it with `http=True` and keeps its output byte for byte. Add `cronjob(app, svc, env, obs, resources, events) -> dict` per design.md, with `restartPolicy: Never` appended to the pod.
- Overlay loop (`for comp in services`): a component with `schedule` gets `{"cronjob.yaml": cronjob(...)}` plus `secret_manifests` and `ext_secrets`. It gets no `service`, `httproute` or `autoscaler_files`. The kustomization stays as it is (`resources`, `images`).
- Policy: `guardrail_policy(..., cronjobs: bool = False)`. The caller passes `True` when a scheduled component has an instance in that environment. The CronJob rule and the conditional `pod` expression follow design.md; with `False` the policy is unchanged.
- Docstring (the system.yaml reference):
  - Add `schedule`, `command` and `instances.<env>.schedule|suspend` with a short example next to `scale`.
  - In the external-component note, drop `CronJobs` from the list of what the generator cannot express.
- Run `uv run scripts/sync-template-copies.py` so that `system_render.py` equals `render.py`.
- Unit tests: `workload_pod` with `http=False` leaves out `PORT`, `ports` and the probes, and with `http=True` equals today's container; `cronjob()` field values; the kustomize image transformer is not needed in these tests (assert `images` in the kustomization).

**Done when:** the acceptance tests for AC-258.1, AC-258.2, AC-258.3 and AC-258.8 and the docstring part of AC-258.9 pass. The existing render tests (golden overlays, policy, `test_system_render_114.py`, the spec 226 model parity) stay green, and `scripts/sync-template-copies.py --check` passes.

## t2 — Model knows a component's schedule and an instance's suspend

**Files:** scripts/cplat/model.py, tests/cplat/test_model_schedule_unit.py
**Covers:** AC-258.4, AC-258.5
**Goal:** cplat code can tell a scheduled component and read its effective schedule and suspend per environment, without changing `to_dict()`.

**Implementation notes:**
- `Component.schedule: str | None = None`, set in `_component` from `entry.get("schedule")` when it is a string.
- `Instance.schedule: str | None = None` (the instance's `schedule`, else the component's) and `Instance.suspended: bool = False` (`idoc.get("suspend") is True`), both only when the component has a schedule. Set them in `build`.
- `Model.no_url_reason(component) -> str | None`: `"scheduled"` when the component has a schedule, else `None`. Spec 259 extends it with `"worker"`, so keep it one function with one `if` per reason.
- `to_dict()` stays unchanged (design.md, Decisions). `Instance.replicas` stays as `_replicas` computes it, for parity with render's `model_document`.
- The model stays lenient: a malformed `schedule` or `suspend` is ignored, because the renderer is the validator.

**Done when:** `tests/cplat/test_model_schedule_unit.py` passes, `cplat model show --json` output is unchanged for the existing fixtures, and the spec 226 parity tests stay green.

## t3 — Waits follow the pin in a CronJob and ignore its run health

**Files:** scripts/cplat/envwait.py, scripts/cplat/ship.py, tests/cplat/test_waits_cronjob_unit.py
**Covers:** AC-258.4
**Goal:** A pin of a scheduled component counts as landed once the CronJob's pod template carries the tag and the application's other resources are healthy, whatever the last run did. Deployment applications behave exactly as before.

**Implementation notes:**
- `ship.cronjob_images(context, status) -> list[str]` per design.md. It makes no kubectl call when `status.resources` has no `CronJob` of group `batch`.
- `ship.argo_health`: when `images` is set, add `cronjob_images(context, s)` to `have`. Use `envwait.effective_health(s)` where the health status is read, both for the state string and for the `Degraded` early return.
- `envwait.effective_health(status) -> str` per design.md. For an application without a CronJob it returns `status.health.status` unchanged.
- `envwait.judge`: for a component target, add `ship.cronjob_images(ctx, st)` to `images` when a tag is wanted, and set `hstatus = effective_health(st)`.
- Leave `WORKLOADS` and `workload_images` as they are, so that Deployment, StatefulSet and DaemonSet reads do not change.
- Unit tests:
  - a CronJob application whose health is `Suspended` or `Degraded` (CronJob only) with the pinned tag: reached / `Synced/Healthy`;
  - a non-CronJob resource that is `Degraded`: red;
  - an old tag in `summary.images` (from finished Job pods) and the new tag in the template: reached;
  - a Deployment application: identical results to today.

**Done when:** `tests/cplat/test_waits_cronjob_unit.py` passes, the existing envwait and ship deploy tests stay green, and the waiting part of the AC-258.4 acceptance tests passes.

## t4 — Domain model guide, site concept page, gitops-app CLAUDE.md and changelog fragment

**Files:** docs/DOMAIN-MODEL.md, site/src/content/docs/concepts/domain-model.md, templates/gitops-app/CLAUDE.md.jinja, docs/changelog.d/258-scheduled-components.added.md
**Covers:** AC-258.9
**Goal:** The release documents `schedule`, `command` and `suspend` with an example, and no text names CronJobs as a reason for an external component.

**Implementation notes:**
- `DOMAIN-MODEL.md` key table: add `schedule` and `command` to the service component row, and `schedule` and `suspend` to the `components.<c>.instances.<env>` row.
- `DOMAIN-MODEL.md`: a new section `### Running on a schedule`, after "Scaling an instance", with a `<!-- sample: illustration -->` example. It covers:
  - UTC only, `Forbid`, three successful and three failed runs kept, 300 s starting deadline, one retry, `restartPolicy: Never`;
  - `command` as a list of arguments;
  - the keys that are refused together with `schedule`;
  - `instances.<env>.schedule` and `suspend`, with removing `suspend` resuming the job;
  - status (last run, result, suspended) and the smoke skip line;
  - that a one-off run is not offered.
- Site `concepts/domain-model.md`: a short `## Running on a schedule` paragraph that links to the guide, in the style of "Scaling an instance".
- `templates/gitops-app/CLAUDE.md.jinja:33`: drop `CronJobs` from the external-component reasons, and add one line that a scheduled component uses `schedule`.
- Changelog fragment in the format of `docs/changelog.d/README.md`: the keys, `/component:add --schedule`, `/component:set --schedule|--instance <env> --suspend|--resume`, and status and smoke behaviour. Also: `/platform:update` is needed only to use the keys.

**Done when:** the docs part of the AC-258.9 acceptance tests passes, `scripts/check-docs.py` and the Markdown link check are green, the site builds (`npm ci && npm run build` in `site/`), and `cplat platform pr-check` finds the fragment.

## t5 — Smoke skip for components without a URL (ship, system ship, staging step, instance verify)

**Files:** scripts/cplat/smoke.py, scripts/cplat/ship.py, scripts/cplat/appship_joint.py, scripts/cplat/staging_deploy.py, tests/cplat/test_smoke_skip_unit.py
**Covers:** AC-258.5
**Goal:** Wherever a smoke would run, a scheduled component prints `<component>: no URL (scheduled), smoke skipped` and the run continues. Spec 259 reuses this as its one rule.

**Implementation notes:**
- `smoke.py`:
  - add `skip_line`, `is_skip` and `skipped`, and `SmokeResult.skip` with its `lines()` and `row()` forms, per design.md;
  - in `dev_url`, return `(None, skip_line(...))` when `m.no_url_reason(c.name)` is set;
  - in `main`, on a skip print the line and exit 0, with no `record` and no `follow_staging`.
- `ship._smoke_step`: when `smoke.is_skip(why)`, append `why` to `lines`, then finish through `_smoke_finish` with `smoke.skipped("dev", why, acs)`. The rest of `deploy` is untouched; t3 owns the health changes in this file.
- `appship_joint._smoke`: before `m.url`, `if (reason := m.no_url_reason(comp)): return smoke.skipped(env, smoke.skip_line(comp, reason), acs)`.
- `staging_deploy._smoke`: when `dev_url` returns a skip, the result is `smoke.skipped("staging", why, acs)`.
- `promote --smoke` needs no change: it calls `smoke.main`, which now exits 0 for a skip.
- Unit tests:
  - `dev_url` against a model with a scheduled component;
  - the ship smoke step's lines and the state's `smoke.outcome == "not-run"`;
  - `instance verify` exits 0 and writes no record;
  - `appship_joint._smoke` makes no URL or digest call.

**Done when:** `tests/cplat/test_smoke_skip_unit.py` and the AC-258.5 acceptance tests pass, and the existing smoke, ship deploy, staging and system ship tests stay green.

## t6 — system status shows the last run, its result and suspended

**Files:** scripts/cplat/status.py, tests/cplat/test_status_schedule_unit.py
**Covers:** AC-258.4
**Goal:** `/system:status` shows a scheduled instance's pinned version (as today), its last run's start and result, and `suspended`, in place of replicas.

**Implementation notes:**
- `_job_of(namespace, component, context) -> dict` returns `{"last_run", "result"}` per design.md, through `sh([...kubectl get jobs -l app.kubernetes.io/name=<c> -o json])`. With no context, or output that cannot be read, it returns `{"last_run": None, "result": "unknown"}`. It never raises.
- In `collect_all`, when `inst.schedule` is set, the cell gets `"job": {"schedule": inst.schedule, **_job_of(...), "suspended": inst.suspended}` and no `scale`.
- `_cell`: the text forms per design.md.
- Unit tests feed `sh` canned Job lists:
  - succeeded newest;
  - failed newest;
  - running newest with an older succeeded run;
  - none;
  - unreadable;
  - no context.

**Done when:** `tests/cplat/test_status_schedule_unit.py` and the status part of the AC-258.4 acceptance tests pass, and the existing status tests stay green, with output unchanged for systems without a schedule.

## t7 — component add --schedule/--command and set --schedule/--suspend/--resume

**Files:** scripts/cplat/compose.py, tests/cplat/test_compose_schedule_unit.py
**Covers:** AC-258.6
**Goal:** One PR writes `schedule`, `command` and `suspend` as design.md lists them, and never `port`, `probes` or `expose` for a scheduled component.

**Implementation notes:**
- Parser: `--schedule CRON`, `--command TEXT` (`shlex.split`), `--suspend`, `--resume`.
- The refusals per design.md come before any edit:
  - `--command` without `--schedule`;
  - `--schedule` with `--expose`, `--port`, `--replicas` or `--provides` on add;
  - `--suspend`/`--resume` without `--instance`, or both together;
  - `--instance` with anything other than exactly one of `--replicas`, `--suspend`, `--resume`.
- Extend the "nothing to change" check of `set` with the new flags.
- `build_entry` with `ns.schedule`: leave out `port`, `probes` and `metrics`, add `schedule` and, when given, `command`. `user`, `volumes`, `env`, `resources` and `secretRefs` come from the shape runtime as today.
- `half` (the in-place completion of a half-written entry) is false for an old entry that has `schedule`.
- `set`:
  - `--schedule` writes `entry["schedule"]`;
  - `--instance <env> --suspend` writes `instances.<env>.suspend: true` (an instance that is `None` becomes `{}`);
  - `--resume` pops the key.
  - Edit the round-trip entry in place, as the other keys do.
- On a render failure after any of the new flags, call `restore_tree(repo)`. Map `unknown key 'schedule'|'command'|'suspend'` to the `/platform:update` hint in design.md.
- The `will_do` lines name the schedule, the command, suspend and resume.

**Done when:** `tests/cplat/test_compose_schedule_unit.py` and the AC-258.6 acceptance tests pass. The existing compose tests (`test_compose*`, `test_plugins_114.py`) stay green.

## t8 — /component:add and /component:set flags, component plugin bump

**Files:** plugins/component/commands/add.md, plugins/component/commands/set.md, plugins/component/README.md, plugins/component/.claude-plugin/plugin.json, .claude-plugin/marketplace.json, docs/rules/plugins/component/commands/add.yml, docs/rules/plugins/component/commands/set.yml
**Covers:** AC-258.6
**Goal:** The slash commands advertise and pass the new flags.

**Implementation notes:**
- `add.md` description: add `[--schedule "<cron>" [--command "<arg> …"]]`. Body: one sentence that `--schedule` writes a scheduled component (no port, probes or exposure; UTC cron) and that `/system:status` shows its runs. Skip the exposure merge step for it, because there is no URL.
- `set.md` description: add `[--schedule "<cron>"] [--instance <env> --suspend|--resume]`. Body: the `--instance` sentence now says it takes `--replicas`, `--suspend` or `--resume`.
- Keep the descriptions within the frontmatter limit. A new rule sentence gets its reason and an entry in the matching `docs/rules/.../*.yml`. If no rule sentence changes, the `.yml` files stay as they are.
- README row of `/component:add`, `set`, `remove`: mention `--schedule`, `--suspend` and `--resume`.
- Bump the `component` plugin from 1.34.0 to 1.35.0 in `plugin.json` and `marketplace.json`.
- Run `cplat platform rules check`; if the total is over the baseline, see human_steps.

**Done when:** `cplat platform rules check`, `devbox run validate` and `tests/cplat/test_plugins_114.py` pass, and the plugin part of the AC-258.6 acceptance tests passes.

## t9 — End-to-end step for a scheduled component in dev

**Files:** tests/e2e/run.sh
**Covers:** AC-258.7
**Goal:** On a real cluster, a scheduled component on `*/1 * * * *` completes a run within three minutes and status shows `succeeded`. With `suspend: true`, no new run starts.

**Implementation notes:**
- A new optional section, in the style of the scaling section (`sstep`/`sok`/`sfail`) with its own prefix and its time budget printed.
- Add `e2e-job` to `components:` of `system.yaml` and render:
  - the image is one the run already builds and pushes (or a pinned image that `registries` allows);
  - `schedule: "*/1 * * * *"`;
  - `command:` that exits 0 under a read-only root filesystem as the declared non-root user;
  - `resources` that satisfy the enforced guard rails.
- Assert the rendered overlay: `cronjob.yaml` with the design.md fields; no `deployment.yaml`, `service.yaml` or `httproute.yaml`; the dev `policy.yaml` matches `cronjobs`.
- Apply the overlay as Argo CD would (`kubectl apply -k`), so that the enforced Kyverno policy admits the CronJob. Wait at most 180 s for a Job of `e2e-job` with condition `Complete`.
- `cplat system status --json` shows `job.result == "succeeded"` and a `last_run` for `e2e-job` in dev.
- Set `instances.dev.suspend: true`, render, and apply. Record the Job count, wait 90 s, and assert that no new Job started and the CronJob has `.spec.suspend == true`. Status shows `suspended: true`.
- Clean up: remove `e2e-job`, render, and delete what Argo CD's prune would delete.

**Done when:** `tests/e2e/run.sh` passes on a local machine with the release candidate (see human_steps), and the acceptance checks for AC-258.7 that read the script pass.
