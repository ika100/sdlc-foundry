---
spec_id: 247-every-system-that-deploys-is-listed-by-a
shape: platform
spec_hash: 2b284ef74ad1
summary: The cluster repo becomes the only owner of operators; /system:new creates or joins it, /platform:update --migrate moves 5.x systems
tasks:
  - id: d1
    title: Point the gitops-app cluster recipes at the cluster repo
    files: [templates/system/devbox.json]
    covers: []
    parallel_safe: true
    depends_on: []
    done: true
  - id: t1
    title: 6.0 system render without operators, one operator_needs rule, and every reader of the shared renderer
    files:
      - templates/system/scripts/render.py
      - templates/cluster-gitops/scripts/system_render.py
      - templates/cluster-gitops/scripts/check.py
      - templates/system/copier.yml
      - "templates/system/applications/{{ app_name }}/system.yaml.jinja"
      - scripts/cplat/model.py
      - scripts/cplat/systemset.py
      - scripts/check-pins.py
      - tests/cplat/test_resources_115.py
      - tests/cplat/test_bucket_116.py
      - tests/cplat/test_backup_117.py
      - tests/cplat/test_backup_bucket_139.py
      - tests/cplat/test_broker_119.py
      - tests/cplat/test_scale_120.py
      - tests/cplat/test_scale_120_cmds.py
      - tests/cplat/test_upgrade_121.py
      - tests/cplat/test_upgrade_121_ops.py
      - tests/cplat/test_upgrade_121_cmds.py
      - tests/cplat/test_update_121_fleet.py
      - tests/cplat/test_system_render_114.py
      - tests/cplat/test_system_set.py
      - tests/cplat/test_cluster_125_check.py
      - tests/cplat/test_cluster_125_cmds.py
    covers: [AC-247.1, AC-247.2, AC-247.5]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t2
    title: clusterops module (discovery by topic, provided and missing operators, cluster PR, local mode), cluster topic, kube context record
    files: [scripts/cplat/clusterops.py, scripts/cplat/settings.py, scripts/cplat/newsvc.py, tests/cplat/test_clusterops.py]
    covers: [AC-247.4, AC-247.5, AC-247.6]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t3
    title: System repo cluster commands become pointers; bootstrap.sh goes
    files:
      - templates/system/scripts/cluster-pointer.sh
      - templates/system/scripts/bootstrap.sh
      - templates/system/CLAUDE.md.jinja
      - scripts/check-pins.py
      - tests/cplat/test_425_operator_handover.py
      - tests/cplat/test_142_bootstrap_ff.py
    covers: [AC-247.3]
    parallel_safe: true
    depends_on: [t1]
    done: true
  - id: t5
    title: Doctor compares exactly the operators operator_needs names with the cluster
    files:
      - scripts/cplat/doctor.py
      - tests/cplat/test_upgrade_121_ops.py
      - tests/cplat/test_backup_117_cmds.py
      - tests/cplat/test_broker_119_cmds.py
      - tests/cplat/test_bucket_116_cmds.py
      - tests/cplat/test_resources_115_cmds.py
      - tests/cplat/test_scale_120_cmds.py
    covers: [AC-247.1]
    parallel_safe: true
    depends_on: [t1, t2]
    done: true
  - id: t7
    title: /system:ship applies no operator and stops before deploying when the cluster lacks one
    files: [scripts/cplat/appship.py, scripts/cplat/appship_joint.py, tests/cplat/test_142_operators_local.py]
    covers: [AC-247.4]
    parallel_safe: true
    depends_on: [t2]
    done: true
  - id: t8
    title: /system:new creates or joins the cluster repo
    files:
      - scripts/cplat/newapp.py
      - scripts/cplat/clusterrepo.py
      - templates/cluster-gitops/copier.yml
      - templates/cluster-gitops/cluster.yaml.jinja
      - tests/cplat/test_newapp.py
      - tests/cplat/test_upgrade_121_cmds.py
      - tests/cplat/test_cluster_125_cmds.py
    covers: [AC-247.5, AC-247.6]
    parallel_safe: true
    depends_on: [t1, t2]
    done: true
  - id: t6
    title: System commands name a missing operator and open the cluster PR
    files:
      - scripts/cplat/addon.py
      - scripts/cplat/systemset.py
      - scripts/cplat/compose.py
      - tests/cplat/test_system_set.py
      - tests/cplat/test_cache_118_cmds.py
      - tests/cplat/test_broker_119_cmds.py
      - tests/cplat/test_bucket_116_cmds.py
      - tests/cplat/test_resources_115_cmds.py
      - tests/cplat/test_cluster_down_name_1182.py
    covers: [AC-247.4]
    parallel_safe: true
    depends_on: [t2, t5]
    done: true
  - id: t9
    title: /platform:update --migrate moves a 5.x system to a cluster repo; plain update and fleet refuse it
    files:
      - scripts/cplat/migrate6.py
      - scripts/cplat/update.py
      - scripts/cplat/fleet_pr.py
      - tests/cplat/test_migrate6.py
      - tests/cplat/test_update_121_fleet.py
      - tests/cplat/test_upgrade_121_cmds.py
    covers: [AC-247.7, AC-247.8, AC-247.9, AC-247.11]
    parallel_safe: true
    depends_on: [t1, t2, t8]
    done: true
  - id: t11a
    title: Existing end-to-end scripts run on 6.0 inputs
    files:
      - tests/e2e/run.sh
      - tests/e2e/cluster.sh
      - tests/e2e/clusters.sh
      - tests/e2e/external-namespace.sh
      - tests/e2e/upgrade.sh
      - tests/e2e/upgrade-drill.sh
    covers: []
    parallel_safe: true
    depends_on: [t1, t3]
    done: true
  - id: t11b
    title: End-to-end test of the migration on a local cluster with data
    files: [tests/e2e/migrate.sh, .github/workflows/e2e.yml]
    covers: [AC-247.10]
    parallel_safe: true
    depends_on: [t9]
    done: true
  - id: t12
    title: Release material - ADR, changelog, guides, quickstart, prompts, plugin versions
    files:
      - tests/cplat/test_174_plugin_deps.py
      - docs/adr/162-cluster-repo-owns-operators.md
      - docs/adr/README.md
      - docs/adr/058-pinned-versions-and-platform-installed-operators.md
      - docs/adr/060-a-cluster-repo-owns-shared-services.md
      - docs/changelog.d/247-cluster-repo-owns-operators.changed.md
      - docs/CLUSTERS.md
      - docs/UPGRADES.md
      - docs/DOMAIN-MODEL.md
      - docs/QUICKSTART.md
      - docs/USER-JOURNEY.md
      - docs/BACKUP-AND-RESTORE.md
      - docs/specs/246-the-cluster-repo-installs-lgtm-and/spec.md
      - templates/cluster-gitops/CLAUDE.md.jinja
      - templates/cluster-gitops/README.md.jinja
      - site/src/content/docs/scenarios/own-clusters.md
      - site/src/content/docs/concepts/addons.md
      - plugins/platform/commands/update.md
      - plugins/system/commands/new.md
      - plugins/resource/commands/add.md
      - docs/rules/plugins/platform/commands/update.yml
      - docs/rules/plugins/system/commands/new.yml
      - docs/rules/plugins/resource/commands/add.yml
      - docs/rules/register.yml
      - plugins/platform/.claude-plugin/plugin.json
      - plugins/system/.claude-plugin/plugin.json
      - plugins/resource/.claude-plugin/plugin.json
      - .claude-plugin/marketplace.json
      - tests/cplat/test_cluster_125_delivery.py
      - tests/cplat/test_227_delivery.py
    covers: [AC-247.11]
    parallel_safe: true
    depends_on: [t8, t9]
    done: true
human_steps:
  - Build this spec only after spec 246 (the cluster repo installs LGTM) is merged; both edit templates/cluster-gitops/scripts/check.py and 247 lists lgtm as a cluster operator
  - Delete the stray file docs/specs/247-every-system-that-deploys-is-listed-by-a/design_patch.tmp (left by the architect, who had no shell)
---

# Plan — 247 Every system that deploys is listed by a cluster repo

The levels are d1, t1, t2 → t3, t5, t7, t8 → t6, t9, t11a → t11b, t12. Read `design.md` first: its Contract section gives the exact lines and signatures the acceptance tests expect. Spec 246 must be merged before this build starts.

## d1 — Point the gitops-app cluster recipes at the cluster repo

**Files:** templates/system/devbox.json
**Covers:** none (a dependency-file task: the build runs it before the acceptance tests)
**Goal:** In 6.0 the system repo's `bootstrap`, `cluster-up` and `cluster-down` recipes run `bash scripts/cluster-pointer.sh <recipe>` (design, gitops-app template).

**Implementation notes:**
- Change only those three recipes. Leave `cluster-ui` and every other recipe as they are.
- t3 creates `scripts/cluster-pointer.sh`, and t3 owns the criterion.

**Done when:** `jq` reads the file, and the three recipes are exactly the strings in design.md.

## t1 — 6.0 system render without operators, one operator_needs rule, and every reader of the shared renderer

**Files:** templates/system/scripts/render.py, templates/cluster-gitops/scripts/system_render.py, templates/cluster-gitops/scripts/check.py, templates/system/copier.yml, templates/system/applications/{{ app_name }}/system.yaml.jinja, scripts/cplat/model.py, scripts/cplat/systemset.py, scripts/check-pins.py, and the legacy tests listed in the metadata
**Covers:** AC-247.1, AC-247.2, AC-247.5 (the `dev_observability` answer)
**Goal:** The system render writes no `operators/` and refuses the old keys, answers and folder with the four lines of the contract. `operator_needs(system, metrics_server)` becomes the one rule. Every environment renders in owner mode. The cluster check reads the new rule and prints the AC-247.2 lines. This task is larger than one pass on purpose: `system_render.py` must stay byte-equal to `render.py` (`scripts/sync-template-copies.py --check`), so `check.py`, `check-pins.py` and the tests that read the renderer have to change with it.

**Implementation notes:**
- `render.py`: delete `operator_files`, `property_operators` and the `operators/` write and stale loop in `main`. Add `operator_needs` (design, Contract) from those rules. `ENV_KEYS` loses `operators`, and the dedicated refusal runs before the unknown-key check. `answers()` refusals for `property_operators` and `resource_metrics`. An existing `ROOT / "operators"` refuses. `bucket_files(..., webhook=False)` always. No `plugin-wait-job.yaml`. The model document's `operators` is always `"owner"`. `nothing_compared` no longer counts operators. Update the module docstring (no `operators/` row, no `operators: owner` line).
- Copy `render.py` to `system_render.py` (`uv run scripts/sync-template-copies.py`).
- `check.py`: before `sr.load_system`, read the raw `system.yaml`, the presence of `operators/` and `release_of` (below 6.0 is a major < 6). Each case gives the one line of the contract. `needs()` delegates to `sr.operator_needs(system, "metrics-server" in ops_of_cluster)` per environment and cluster. The unreadable-repo line names `gh secret set SYSTEMS_TOKEN -R <org>/<cluster>` (org from cluster.yaml, cluster from `GITHUB_REPOSITORY` or `cluster`). Drop the `would install operators itself` branch.
- `copier.yml`: drop `resource_metrics` and `property_operators`, and add `dev_observability`. `system.yaml.jinja` writes `observability: {ui: lgtm}` under dev only for `lgtm`.
- `model.py`: only the document (`to_dict` / schema-2 output) writes `"operators": "owner"`. The dataclass attribute stays, because doctor still reads it until t5.
- `systemset.py`: `--operators` refuses with the contract line, and argparse keeps the flag so the message is the platform's own.
- `check-pins.py`: the coverage render writes no answers. For the chart rows it also renders a temporary cluster repo (`templates/cluster-gitops/scripts/render.py` + `system_render.py`) whose `cluster.yaml` lists every operator of `OPERATORS` plus `lgtm`, and it scans its `rendered/`.
- Legacy tests: rewrite fixtures that set `operators: owner` or the answers to 6.0 inputs. Delete the tests of replaced criteria AC-121.17, AC-121.18 and AC-125.11 and the copier-question tests of the dropped answers. Keep the tests of AC-117.30, AC-119.23 and AC-120.18 but word them for every environment (spec notes). A legacy test outside this list that fails only because the render refuses the old keys is adapted here and added to `files` (re-plan if it collides).

**Done when:** the acceptance tests of AC-247.1 (render, check, guard of an unchanged cluster tree), AC-247.2 and the `dev_observability` part of AC-247.5 pass, together with `scripts/sync-template-copies.py --check`, `python3 scripts/check-pins.py` and `devbox run test-fast`.

## t2 — clusterops module, cluster topic, kube context record

**Files:** scripts/cplat/clusterops.py, scripts/cplat/settings.py, scripts/cplat/newsvc.py, tests/cplat/test_clusterops.py
**Covers:** AC-247.4, AC-247.5, AC-247.6 (the shared parts: discovery, the listing repo, missing operators, the cluster PR, the topic)
**Goal:** One module behind every GitHub access of the new flows (design, Decisions).

**Implementation notes:**
- `TOPIC = "cluster-gitops"`. `cluster_repos(org) -> list[str]` via `gh repo list <org> --topic cluster-gitops --json nameWithOwner --limit 1000`. `listing(org, slug) -> list[str]` reads `cluster.yaml` on `main` (`gh api repos/<c>/contents/cluster.yaml?ref=main`, base64) and matches `systems.*.repo`.
- `clone(slug, dest)`. `provided(cluster_dir, system) -> dict[env, set[str]]` loads the cluster repo's `scripts/render.py` the way doctor's `_load_module` does, then reads `effective()` (operators + external per cluster, environments assigned by `systems.<s>.environments`).
- `needs(repo) -> dict[env, set[str]]` loads the repo's `scripts/render.py` and calls `load_system` + `operator_needs`. `missing(repo, cluster_dir, system, metrics_server)`.
- `open_operator_pr(cluster_slug, system, ops, branch, title, body) -> url`. It clones, edits through `clusterrepo._edit`, renders and pushes, and reuses an open PR on the same branch. `report_missing(repo, report)` produces the three AC-247.4 lines (design).
- Local mode: a `Target` object that is either GitHub or `--cluster-dir` (branch commits, merged means ancestor of `main`), used by t8 and t9.
- `settings.record_kube_context(cluster, ctx)` writes `kube_contexts.<cluster>` into `user_file()` and keeps the other keys.
- `newsvc`: a `cluster-gitops` repo gets `gh repo edit <slug> --add-topic cluster-gitops` (and the printed command without gh), as `deployable-service` is added today.
- Unit tests mock `gh` in the style of `tests/cplat/dispatch_fake_gh.py`.

**Done when:** `tests/cplat/test_clusterops.py` passes, and so do the acceptance tests of the topic part of AC-247.5.

## t3 — System repo cluster commands become pointers; bootstrap.sh goes

**Files:** templates/system/scripts/cluster-pointer.sh, templates/system/scripts/bootstrap.sh (deleted), templates/system/CLAUDE.md.jinja, scripts/check-pins.py, tests/cplat/test_425_operator_handover.py, tests/cplat/test_142_bootstrap_ff.py
**Covers:** AC-247.3
**Goal:** `devbox run cluster-up|cluster-down|bootstrap` in a 6.0 system repo changes nothing and prints the one pointer line (design).

**Implementation notes:**
- `cluster-pointer.sh <recipe>`: `set -eu`, one `echo … >&2`, `exit 1`. It calls no kubectl, k3d or docker and writes nothing.
- Delete `bootstrap.sh`, and remove it from `check-pins.py`'s `SCRIPT_FILES`. `local-cluster.sh` and `operator-handover.sh` stay (they are the sync sources).
- `CLAUDE.md.jinja`: no `operators/` row. The `bootstrap` row becomes the pointer, naming the cluster repo.
- `test_425`: drop the bootstrap.sh half (the cluster repo's copy keeps the handover). `test_142_bootstrap_ff`: retire it with bootstrap.sh (AC-142.2 is replaced).

**Done when:** the AC-247.3 acceptance tests pass, together with `python3 scripts/check-pins.py`.

## t5 — Doctor compares exactly the operators operator_needs names with the cluster

**Files:** scripts/cplat/doctor.py and the doctor-row tests listed in the metadata
**Covers:** AC-247.1 (the doctor part)
**Goal:** `/platform:doctor` in a system repo has one row per operator that `operator_needs` names, each compared with the cluster (design, Fleet and doctor).

**Implementation notes:**
- Load the repo's `scripts/render.py` (as `_operators()` does) and call `operator_needs(load_system(d), metrics_server)` for each system. `metrics_server` is true when the listing cluster repo lists `metrics-server` (`clusterops`, best effort; false when unknown).
- Delete `PROPERTY_OPERATORS`, `_property_operators_answer`, `_resource_metrics_answer`, `_operator_needs` and `_property_needs`, and drop the owner branches of `_one_operator_row`. The `where` and fix texts come from the contract.
- `check_metrics`: the fix becomes `list metrics-server in <cluster repo>'s cluster.yaml, or install a metrics server yourself`.
- Rewrite the row assertions in the listed tests (no `operators: owner in …`, no `apply operators/root.yaml`).

**Done when:** the doctor acceptance tests of AC-247.1 and the listed tests pass.

## t7 — /system:ship applies no operator and stops before deploying when the cluster lacks one

**Files:** scripts/cplat/appship.py, scripts/cplat/appship_joint.py, tests/cplat/test_142_operators_local.py
**Covers:** AC-247.4 (the ship part)
**Goal:** Ship never runs bootstrap or applies `operators/`. Before it merges the gitops PR, it compares `clusterops.needs` with `clusterops.provided` and stops with the contract line.

**Implementation notes:**
- Delete `install_operators` and its call sites. `appship_joint.GENERATED` drops `operators/`.
- The gate runs before the merge step, in `appship` and in the joint flow. The cluster PR it names is the open PR on `cluster/operators-<system>` (`clusterops`).
- Retire `test_142_operators_local` (it tested AC-142.2, now replaced) and add the stop case in its place.

**Done when:** the ship acceptance tests of AC-247.4 pass.

## t8 — /system:new creates or joins the cluster repo

**Files:** scripts/cplat/newapp.py, scripts/cplat/clusterrepo.py, templates/cluster-gitops/copier.yml, templates/cluster-gitops/cluster.yaml.jinja, tests/cplat/test_newapp.py, tests/cplat/test_upgrade_121_cmds.py, tests/cplat/test_cluster_125_cmds.py
**Covers:** AC-247.5, AC-247.6
**Goal:** The contract of `cplat system new` (design): resolve before creating, preview, create the cluster repo listing the system, or register it, or skip it; next steps in order.

**Implementation notes:**
- Cluster template: the `systems` answer and its block-style output in `cluster.yaml.jinja`. The render task runs when `operators` or `systems` is set.
- `clusterrepo`: `create(org, name, operators, systems, private=True, ...) -> Report`, which `cmd_new` uses. `register(cluster_dir, slug, system, *, preflight=True, require_token=True) -> url`, which `cmd_add` uses with today's defaults. `/system:new` calls it with `preflight=True, require_token=False`, and t9 with both false.
- `newapp.resolve`: `--cluster`, deployable check, `clusterops.cluster_repos(org)`. Then the 0/1/several decision and its two errors. `dev_observability=lgtm` goes into the gitops entry only when it creates. `--no-github` means "none found, create locally".
- `newapp.execute`: after compose, compute `clusterops.needs(app_dir)` and add `lgtm`, then create the cluster repo under `--dir` (name `<org>-cluster`, cut to 40, trailing hyphen stripped) or register through a temp clone. The next steps follow the contract order. Drop `property_operators=install`.
- Tests: update the newapp argument assertions (no `property_operators=install`) and the `cluster add` preflight test line that named `operators: owner`.

**Done when:** the AC-247.5 and AC-247.6 acceptance tests pass, and so does the AC-161.5 quickstart test (`system new --no-github`).

## t6 — System commands name a missing operator and open the cluster PR

**Files:** scripts/cplat/addon.py, scripts/cplat/systemset.py, scripts/cplat/compose.py, and the tests listed in the metadata
**Covers:** AC-247.4 (the command part)
**Goal:** `/resource:add`, `/system:set` and `/component:set` call `clusterops.report_missing` after their render and print the contract lines. When exactly one cluster repo lists the system, they open (or reuse) the cluster PR.

**Implementation notes:**
- Replace addon's three "the platform installs … through operators/" next steps with the `report_missing` output.
- `compose set` reports. `compose add` adds the A5 step (`/cluster:add <org>/<repo>` in the cluster repo) when no cluster repo lists the system.
- With no GitHub (or gh unavailable), print the missing operators and the cluster repo to change, and open no PR.
- This task depends on t5 only because they share the listed `*_cmds` test files.

**Done when:** the command acceptance tests of AC-247.4 pass, and so do the listed tests.

## t9 — /platform:update --migrate moves a 5.x system; plain update and fleet refuse it

**Amended 2026-12-23 (AC-247.9):** compare the takeover render with the same (candidate) renderer run on a copy of the system from before the migration with `operators: owner`; list files that differ from the 5.x render only through newer templates in the system repo PR body, under their own heading. A difference the migration causes still stops it.

**Files:** scripts/cplat/migrate6.py, scripts/cplat/update.py, scripts/cplat/fleet_pr.py, tests/cplat/test_migrate6.py, tests/cplat/test_update_121_fleet.py, tests/cplat/test_upgrade_121_cmds.py
**Covers:** AC-247.7, AC-247.8, AC-247.9, AC-247.11 (refusal without `--migrate`, fleet)
**Goal:** The state machine, outputs and refusals of the contract.

**Implementation notes:**
- `update.resolve`: `needs6 = shape == "gitops-app" and (operators/ exists or any env key or either answer)`. Without `--migrate`: the refusal line. With it: `migrate6.main(argv)`. A cluster-gitops update adds the topic (`gh repo edit --add-topic cluster-gitops`). When that fails, print a warning and its command, without failing.
- `migrate6`: (1) refuse several systems. (2) resolve the cluster repo (design order; `clusterops`). (3) the operator PR with the version, release and installed-version checks (helm label / image rule in Decisions; `--context [ENV=]CTX`). (4) the takeover check, then `settings.record_kube_context`. (5) the system PR: ruamel removal of the keys and answers, `rm -r operators/`, then `update.execute` on the branch `chore/platform-migrate-6`, push and open the PR. (6) the registration PR through `clusterrepo.register(preflight=False, require_token=False)`. `--dry-run` and `--json` follow the contract.
- The proof: copy the repo's `applications/`, `bootstrap/` and `scripts/` before the update into a tempdir, set `operators: owner` on every environment, and run that 5.x `scripts/render.py`. After the update, compare `applications/` and `bootstrap/` byte for byte. The allowed exceptions are only the owner-mode hook-Job files (design). Any other difference rolls back (`update.rollback`) and names the files.
- Local mode through the `clusterops` target, for t11b.
- `fleet_pr._run_update`: a repo that needs the migration yields `skipped: …` and opens no PR. Never pass `--migrate` for it.
- Tests: rewrite the update tests whose fixtures held `operators/apps` to the refusal, or to 6.0 inputs.

**Done when:** the AC-247.7, AC-247.8 and AC-247.9 acceptance tests pass, together with the AC-247.11 refusal and fleet tests and `tests/cplat/test_migrate6.py`.

## t11a — Existing end-to-end scripts run on 6.0 inputs

**Files:** tests/e2e/run.sh, tests/e2e/cluster.sh, tests/e2e/clusters.sh, tests/e2e/external-namespace.sh, tests/e2e/upgrade.sh, tests/e2e/upgrade-drill.sh
**Covers:** none (keeps the existing e2e jobs green after t1 and t3)
**Goal:** No fixture writes `operators: owner` or the answers. Scripts that relied on `operators/apps/*.yaml` defaults pass `WITH_CNPG=1` (and the other operator flags) explicitly or install from the cluster repo render. Nothing calls the system repo's `devbox run cluster-up` or `bootstrap`.

**Implementation notes:**
- `upgrade.sh`: when the from-tag's major is below this checkout's, print `UPGRADE E2E SKIPPED: a major step is proved by tests/e2e/migrate.sh` and exit 0 (design).

**Done when:** `bash -n` passes on each script, and their own pytest delivery checks (if any) pass. The e2e jobs run in CI.

## t11b — End-to-end test of the migration on a local cluster with data

**Files:** tests/e2e/migrate.sh, .github/workflows/e2e.yml
**Covers:** AC-247.10
**Goal:** A 5.x system, built with the previous release's cplat and templates (as `tests/e2e/lib/upgrade-system.sh` does), installs its own operators through Argo CD on a k3d cluster. It is served from a local HTTPS git server (as `clusters.sh` does) and runs an in-cluster database with a row. Then it is migrated with this checkout in local mode: run 1, merge the cluster branch, bootstrap the cluster repo into the same context, run 2, merge both branches.

**Implementation notes:**
- Record the UIDs of the operator Deployments, of the CNPG `Cluster` and of its pods, and the pods' restart counts, before and after. All must be equal, and the restart counts unchanged.
- The row reads back. `<system>-root` is managed by `system-<system>`: its owner or tracking annotation names the cluster repo's application, and the name is unchanged.
- A new job in `e2e.yml` with the path filters of the other jobs. It prints `E2E MIGRATE OK`.

**Done when:** the AC-247.10 acceptance test passes, and the script passes `bash -n` and shellcheck.

## t12 — Release material

**Files:** listed in the metadata
**Covers:** AC-247.11
**Goal:** The 6.0 documents of AC-247.11.

**Implementation notes:**
- `cplat adr add cluster-repo-owns-operators --decision "From 6.0 the cluster repo is the single owner of a cluster's operators; a system repo installs none"`, then fill in its MADR sections. If cplat assigns a number other than 162, rename the path in this plan's `files` (re-plan). Status lines in ADR-058 and ADR-060 say what the new ADR supersedes for 6.0. Update `docs/adr/README.md`.
- Changelog fragment `247-cluster-repo-owns-operators.changed.md`, starting `**BREAKING: the cluster repo is the only owner of operators.**`, with the `**Action:**` `/platform:update --migrate` steps.
- `docs/CLUSTERS.md`: replace "Moving an existing cluster" with the `--migrate` steps. `docs/QUICKSTART.md` step 3 runs `cd <org>-cluster && devbox run cluster-up`. Remove `property_operators`, `resource_metrics` and `operators: owner` from the guides and site pages, except where a page describes history.
- Amend the last sentence of AC-246.6 (spec notes).
- Prompts: `/platform:update` describes `--migrate` for 6.0 and allows the migration's PRs (an exception to "never push or open a PR"). This changes a rule, so it gets its register entry and reason. `/system:new` gets `--cluster`. `/resource:add` loses the `operators/` sentence. Run `cplat platform rules check`, and rebaseline only with a reason if the size grows.
- Bump platform and system (major: removed flag and refused repos) and resource (patch) in each `plugin.json` and in `marketplace.json`.
- `cplat platform pr-check` stays green.

**Done when:** the AC-247.11 acceptance tests pass, together with `python scripts/check-docs.py`, the link check and `cplat platform rules check`.
