# Design — 247 Every system that deploys is listed by a cluster repo

## Decisions

- **Prerequisite: spec 246 is built first.** This design uses `lgtm` as an allowed `cluster.yaml` operator, the cluster repo's `operator-lgtm` and the check's lgtm need (AC-246.1, AC-246.3). The build of 247 starts after 246 is merged. 246 also edits `templates/cluster-gitops/scripts/check.py`, so building the two in parallel would conflict.
- **A 6.0 system renders every environment the way 5.x rendered an `operators: owner` environment.** The cluster repo installs every operator before a system deploys: bootstrap waits for each CRD (ADR-060 decision 7), and `/system:ship` stops when an operator is missing (AC-247.4). So the hook Jobs that waited for an operator installed in the same rollout are not rendered: the bucket credentials Job's SeaweedFS webhook step (#926) and the database's `plugin-wait-job.yaml` (#864). Their inputs (`webhook=`, `env not in cfg["operators"]`) become constants. The rendered model document (spec 226) keeps its `operators` field. Its value is always `"owner"` (the cluster's owner, the cluster repo, installs the operators), so a 5.x system registered with a cluster repo renders byte-identical in 6.0. `model.py`'s document (`to_dict`) changes in step, because the spec 226 equality test holds the two together. `Environment.operators` itself is left alone until t5 removes doctor's use of it.
- **The migration's byte-identical proof (AC-247.9) compares against the 5.x render in which every environment has `operators: owner`.** That is how 5.x writes "the cluster repo installs the operators". The 5.x renderer is the repo's own `scripts/render.py`, read before the template update. It runs on a temporary copy that has `operators: owner` set in every environment. The 6.0 `applications/` and `bootstrap/` must equal that copy's output byte for byte, or the migration stops. Some systems installed their own operators and have an in-cluster bucket or a backed-up database. For them the PR also removes the hook Jobs named in the decision above, and its body lists each such file. Those are the only files of `applications/` that may change. Departs from the literal "changes nothing else" of AC-247.9, which no single 6.0 render can meet for both kinds of 5.x systems (see the BLOCKER in the architect's report).
- **One rule for the operators an environment needs: `operator_needs(system, metrics_server)` in the system renderer.** The cluster check (`check.py` through `system_render.py`), `/platform:doctor`, the system commands (AC-247.4) and `/system:ship` all call it. Its rules are those of the 5.x `operator_files` and `property_operators`, per environment and without the `owned` exclusion. This means the cluster check now also requires `velero`, `plugin-barman-cloud`, `cert-manager`, `lgtm` and (where the cluster lists it) `metrics-server` (AC-247.1).
- **A 6.0 render also refuses an existing `operators/` folder.** Before deleting it, a render would have to let `platform-operators` (prune: true) prune the operator applications, and `operator-velero` carries a resources finalizer. So a repo that still holds `operators/` gets the same one-line refusal as the old keys (AC-247.1).
- **Cluster repos are found by topic.** `gh repo list <org> --topic cluster-gitops`, then the cluster repo whose `cluster.yaml` on `main` lists the system's repo (A1). All GitHub access of the new flows goes through one module, `scripts/cplat/clusterops.py`, which also has a local mode for the end-to-end test (`--no-github --cluster-dir`).
- **A cluster repo that `/system:new` creates lists the system in its first commit.** It gets this through a new cluster template answer, `systems`. The dev environment's `observability: {ui: lgtm}` comes from a new gitops-app answer, `dev_observability`, which `/system:new` sets only when it creates the cluster repo (A3, A4). The operators listed are `operator_needs` of the new system's `system.yaml` after the components were added, plus `lgtm`.
- **The migration's cluster repo is chosen in this order, so a second run finds the same repo without writing anything into the system repo (AC-247.8 "opens no PR in the system repo yet"):** the cluster repo that lists the system; then the cluster repo with a branch `cluster/migrate-<system>` (its first run's PR); then the only cluster repo of the organization; then a new `<org>-cluster`, or the `--cluster` name.
- **A cluster repo the migration creates starts empty (`systems: {}`, `operators: []`).** The operators come in the one reviewed PR of AC-247.8, and the system comes in the registration PR of AC-247.9. "As in AC-247.5" covers its name, its privacy and its topic.
- **An owner-managed operator is declared external at its installed chart version.** That version is read from the `helm.sh/chart` label of the Deployment that doctor's selector finds, because ADR-140 compares `external` with the chart version. A Deployment without that label counts as known only when its image tag equals the pin's `operator_version` (it then states the pin's chart version). Otherwise the version "cannot be read" (AC-247.8).
- **The system repo PR is the regular 6.0 platform update plus the removals.** It re-applies the template, stamps 6.0 and runs the proof. The AC-247.2 check needs the stamp, and the pointer recipes of AC-247.3 come with the template. Unlike a plain update, the migration pushes its branches and opens PRs (AC-247.8, AC-247.9). It never merges one.
- **`/platform:update` decides "needs the migration" from the repo's content, not from version numbers.** A gitops-app repo needs it when it holds `operators/`, an `environments.<env>.operators` key, or a `property_operators` or `resource_metrics` answer. Without `--migrate`, such a repo is refused. This works during the build too, when the platform version is still 5.x. Component and cluster repos take 6.0 with a plain `/platform:update`: their files carry no operator ownership, and AC-247.1 requires a cluster repo with an unchanged `cluster.yaml` to render the same tree. The 4.x → 5.0 path stays as it is.
- **The system repo keeps `scripts/local-cluster.sh` and `scripts/operator-handover.sh`.** They are the sources of the cluster template's copies (`scripts/sync-template-copies.py`). Only the three recipes point away (A6), and `scripts/bootstrap.sh`, which applies `operators/root.yaml`, is deleted.
- **The upgrade end-to-end test does not cross a major.** When the previous release's major is below the candidate's, `tests/e2e/upgrade.sh` prints `UPGRADE E2E SKIPPED: a major step is proved by tests/e2e/migrate.sh` and exits 0. The new `tests/e2e/migrate.sh` proves the 5 → 6 step with Argo CD and the local git server of `tests/e2e/clusters.sh`. A12 means no pin moves between the last 5.x and 6.0.
- **The cluster repo is the single owner of operators: a new ADR**, created in t12 with `cplat adr add cluster-repo-owns-operators --decision "From 6.0 the cluster repo is the single owner of a cluster's operators; a system repo installs none"`. For 6.0 it supersedes ADR-058 decisions 2, 3 and 5 and ADR-060's consequence "a system that does not use a cluster repo keeps ADR-058 unchanged" (AC-247.11). The architect had no shell to run `cplat`, so the ADR is created in the build.
- Following the note on AC-246.6, t12 amends only that criterion's last sentence ("a system with `property_operators: install` still renders its own LGTM"). The rest still holds for a 6.0 cluster repo.

## Modules

| Module | Responsibility | New / changed |
|---|---|---|
| `templates/gitops-app/scripts/render.py` (+ copy `templates/cluster-gitops/scripts/system_render.py`) | no `operators/`; refuses the old keys, answers and folder; `operator_needs()`; owner-mode output for every environment | changed |
| `scripts/cplat/model.py` | the model document's `operators` is always `"owner"` (spec 226 equality) | changed |
| `scripts/check-pins.py` | coverage render without the old answers, plus a cluster render that lists every operator for the chart rows | changed |
| `templates/gitops-app/` (`copier.yml`, `system.yaml.jinja`, `CLAUDE.md.jinja`, `devbox.json`, `scripts/cluster-pointer.sh`) | no operator answers; `dev_observability`; the three pointer recipes | changed / new |
| `templates/cluster-gitops/` (`copier.yml`, `cluster.yaml.jinja`, `scripts/check.py`) | `systems` answer; the AC-247.2 lines; needs from `operator_needs` | changed |
| `scripts/cplat/clusterops.py` | discovery by topic, the cluster repo that lists a system, what a cluster provides per environment, the missing operators, the cluster PR, the local mode | new |
| `scripts/cplat/settings.py` | `record_kube_context(cluster, ctx)` in the user file (A10) | changed |
| `scripts/cplat/newsvc.py` | topic `cluster-gitops` on a cluster-gitops repo | changed |
| `scripts/cplat/clusterrepo.py` | `create()` with operators and systems; `register()` on a clone with preflight and token check optional | changed |
| `scripts/cplat/newapp.py` | `--cluster`; create, join or skip the cluster repo; next steps | changed |
| `scripts/cplat/doctor.py` | operator rows from `operator_needs`, compared with the cluster; no answer or owner branches | changed |
| `scripts/cplat/addon.py`, `systemset.py`, `compose.py` | AC-247.4 report and cluster PR; `--operators` refused; `/component:add` prints `/cluster:add` when no cluster lists the system (A5) | changed |
| `scripts/cplat/appship.py`, `appship_joint.py` | no operator apply; stop before deploying when the cluster lacks an operator | changed |
| `scripts/cplat/migrate6.py` | the 5.x → 6.0 migration (AC-247.7–.9) | new |
| `scripts/cplat/update.py` | routes repos that need the migration to `migrate6`, refuses them without `--migrate`; adds the topic to a cluster repo | changed |
| `scripts/cplat/fleet_pr.py` | a repo that needs the migration is skipped, not migrated | changed |
| `tests/e2e/migrate.sh` | AC-247.10 | new |

## Contract

### Render (AC-247.1)

`devbox run render` / `render-check` in a gitops-app repo writes nothing under `operators/`. Each of the following refuses before anything is written, prints exactly one `ERROR:` line on stderr and exits 1. With several offenders, it prints the first in this order:

```
ERROR: applications/<s>/system.yaml: environments.<env>.operators is gone in 6.0 (the cluster repo installs every operator): run /platform:update --migrate
ERROR: .copier-answers.yml: property_operators is gone in 6.0 (the cluster repo installs every operator): run /platform:update --migrate
ERROR: .copier-answers.yml: resource_metrics is gone in 6.0 (list metrics-server in the cluster repo): run /platform:update --migrate
ERROR: operators/: a 6.0 system repo installs no operators (the cluster repo does): run /platform:update --migrate
```

```python
def operator_needs(system: dict, metrics_server: bool = False) -> dict[str, set[str]]:
    """env -> operator names (keys of OPERATORS, plus "lgtm") the environment needs; every env in ENVS is a key."""
```

The rules, per environment: an in-cluster database, bucket or broker adds its `OPERATOR_OF_TYPE` operator. A backed-up in-cluster database adds `plugin-barman-cloud` and `cert-manager`. `environments.<env>.backup` adds `velero`. A `consumes`/`cache` scale trigger adds `keda`. A `cpu`/`memory` scale trigger adds `metrics-server`, only when `metrics_server` is true. Where a component runs, these are also added: `external-secrets` for secrets or secretRefs, an external instance, a bucket, cache or broker, or an environment backup; `kyverno` for policy other than `Off`; `lgtm` for `observability.ui: lgtm`.

### Cluster repo check (AC-247.2)

`devbox run check` prints, per system, the first line that applies, and then exits 1:

```
ERROR: <system> (<owner>/<repo>): still installs operators itself (operators/ on main): run /platform:update --migrate in <owner>/<repo>
ERROR: <system> (<owner>/<repo>): still installs operators itself (environments.<env>.operators on main): run /platform:update --migrate in <owner>/<repo>
ERROR: <system> (<owner>/<repo>): on platform <x.y.z>, below 6.0: run /platform:update --migrate in <owner>/<repo>
ERROR: <system>: cannot read <owner>/<repo> (main): <gh's first line>; fix: gh secret set SYSTEMS_TOKEN -R <org>/<cluster> with a fine-grained token that has Contents: read on the system repos
```

These checks run on the raw files before `load_system`, which refuses the old key. A 6.0 system gets today's lines `needs <op>, which cluster.yaml does not list in operators` and `which cluster <c> does not install`, now built from `operator_needs(system, metrics_server="metrics-server" in the cluster's operators)` (AC-125.10). The line `would install operators itself: set environments.<env>.operators: owner` is gone.

### Cluster template answer (AC-247.5)

`templates/cluster-gitops/copier.yml` gains `systems` (str, default `""`): comma-separated `<name>=<owner>/<repo>`, which `cluster.yaml.jinja` writes as `systems: {<name>: {repo: <owner>/<repo>}}` in block style. The template's render task runs when `operators` or `systems` is set.

### gitops-app template (AC-247.1, AC-247.3, AC-247.5)

- `copier.yml` drops `resource_metrics` and `property_operators`. It adds `dev_observability` (choices `none`, `lgtm`, default `none`). When `lgtm`, `system.yaml.jinja` writes `observability: {ui: lgtm}` under `environments.dev`.
- `devbox.json`: `"bootstrap": "bash scripts/cluster-pointer.sh bootstrap"`, `"cluster-up": "bash scripts/cluster-pointer.sh cluster-up"`, `"cluster-down": "bash scripts/cluster-pointer.sh cluster-down"`.
- `scripts/cluster-pointer.sh <recipe>` runs no kubectl, k3d or docker, writes no file, prints this one line on stderr and exits 1:

```
<recipe>: this system's cluster is managed by the cluster repo that lists it; run it there: cd <cluster repo> && devbox run <recipe>
```

### `cplat system new` (AC-247.5, AC-247.6)

New flag `--cluster <name>` (`clusterrepo.NAME_RE`). The cluster repo is resolved in `resolve()`, before anything is created. The preview (`will_do`) holds one of:

```
[outward] create the private cluster repo <org>/<cluster> (topic cluster-gitops) listing <system>; operators: <op>, ..., lgtm; dev gets observability: {ui: lgtm}
[outward] open the registration PR in <org>/<cluster> (as /cluster:add does)
nothing to deploy: registered on no cluster
```

The default `<cluster>` is `<org>-cluster`, lowercased and cut to 40 characters, with a trailing hyphen stripped. These fail before any repo is created (exit 1, `fix:` line):

```
<org> has several cluster repos (<a>, <b>): pass --cluster <name>
--cluster <x> is not a cluster repo of <org> (cluster repos: <a>[, <b>])
```

`did` holds `created the private cluster repo <org>/<cluster> listing <system> (operators: ...)` or `registered in <org>/<cluster>: <PR URL>`. `next_steps`, in this order when the repo was created: `review and merge the pull request in <org>/<system>-gitops`; `let the cluster repo's CI read the system repos: gh secret set SYSTEMS_TOKEN -R <org>/<cluster> (a fine-grained token with Contents: read on the system repos)`; `cd <cluster> && devbox run cluster-up (starts the local cluster <cluster>-local from the cluster repo)`. When it joins, the token step instead asks to add `<org>/<system>-gitops` to the existing token's repositories. With `--no-github` the cluster repo is created locally under `--dir` and the `gh repo create` and `gh repo edit --add-topic cluster-gitops` commands are printed. `--data property_operators=install` is no longer passed.

### `cplat platform update --migrate` on a gitops-app repo that needs it (AC-247.7–.9, AC-247.11)

The flags are `--migrate [--dry-run] [--cluster <name>] [--context [ENV=]CTX]... [--no-github --cluster-dir <path>] [--json]`.

Refusals, each one line, exit 1, nothing changed:

```
this repo is on platform <x>: 6.0 moves the operators to a cluster repo            fix: /platform:update --migrate (preview with --dry-run)   [without --migrate]
cannot migrate: this repo holds several systems (<a>, <b>); give each its own repo first
cannot choose a cluster repo: <org> has several (<a>, <b>) and none lists <system>; pass --cluster <name>
cannot migrate: operator <op> would move from <5.x version> to <6.0 version>; update this repo to the last 5.x release first
cannot migrate: <org>/<cluster> is on platform <x>, this migration on <y>; run /platform:update in <org>/<cluster> first
cannot migrate: the installed version of <op> (operators: owner in <envs>) cannot be read through <ctx|no kube context>; pass --context [ENV=]<ctx> for a context that reaches that cluster
waiting for <PR URL> to be merged
the cluster's platform-operators application is not synced from <org>/<cluster> yet: in <org>/<cluster> run KUBE_CONTEXT=<ctx> REPO_TOKEN=<read-only token> devbox run bootstrap[ <cluster>]
no kube context reaches the cluster to prove the takeover (tried <ctx|none>): pass --context <ctx> from a machine that reaches it
cannot migrate: the 6.0 render differs from the 5.x render: <file>, <file>, ...
```

`--dry-run` prints:

```
cluster repo: <org>/<cluster> (<why>)
would open, in order:
  1. <org>/<cluster>: feat(cluster): take over the operators of <system> — operators: <op> <ver>, ...; external: <op> <ver>, ...
  2. bootstrap (a person, after 1 is merged): KUBE_CONTEXT=<ctx> REPO_TOKEN=<read-only token> devbox run bootstrap[ <cluster>] in <org>/<cluster>
  3. <org>/<system-repo>: chore: platform update <old> → <new>: the cluster repo installs the operators
  4. <org>/<cluster>: feat(cluster): install <system> from <org>/<system-repo>
```

`<why>` is one of `lists <system>`, `holds the migration PR of <system>`, `the only cluster repo of <org>` or `<org> has no cluster repo: would create it`. Steps that are not needed are left out: 1 and 2 when the cluster repo already lists everything and `operators/root.yaml` does not exist, and 4 when the cluster repo already lists the system.

The state machine is the same for every run and holds no state file:

1. Resolve the cluster repo (Decisions). A created repo is private, carries the topic and has `systems: {}`.
2. **Operator PR**, needed when `cluster.yaml` on `main` lacks an operator that `operators/apps/*.yaml` (or `operators/lgtm/`) installs, or an operator an owner environment needs. Before it is opened, the version check runs: `targetRevision` against `OPERATORS[op]["chart_version"]`, and the LGTM image against `LGTM_IMAGE`. Then the cluster release check, then the installed-version read of owner operators. The PR is on branch `cluster/migrate-<system>`. No open or merged PR yet: open it, print `opened <url>`, the bootstrap command and (for a created repo) the `SYSTEMS_TOKEN` step, then stop. An open PR: refuse with `waiting for … to be merged`.
3. **Takeover**, needed when `operators/root.yaml` exists. The context comes from `--context`, then `kube_contexts.<cluster>`, then `kubectl config current-context`. The context must answer, and `argocd/platform-operators` must have `spec.source.repoURL` equal to the cluster repo's URL and `status.sync.status: Synced`. When it passes, `settings.record_kube_context(<cluster>, <ctx>)` runs.
4. **System PR**, on branch `chore/platform-migrate-6`. It removes the keys (ruamel, comments kept), the two answers and `operators/`, then runs the regular update (copier, stamp) and the proof, then pushes and opens the PR. Its body lists the owner-mode hook-Job files (Decisions). If that PR is already open, the run prints its URL and changes nothing.
5. **Registration PR**, via `clusterrepo.register(..., preflight=False, require_token=False)`, when the cluster repo does not list the system.

`--json` data is `{"cluster": "<org>/<name>", "why": str, "steps": [{"kind": "operators|bootstrap|system|register", "state": "todo|open|merged|done|skipped", "url": str|null}], "stopped": str|null}`.

Local mode (`--no-github --cluster-dir <path>`, for the end-to-end test): "open a PR" commits on the named branch of the local repo, and "merged" means that branch is an ancestor of `main`. The cluster repo is `<path>`.

### System commands and ship (AC-247.4)

After `/resource:add`, `/system:set` and `/component:set` render, `clusterops.report_missing(repo, report)` prints one line per missing operator and environment:

```
operator <op> (<env>): <org>/<cluster> does not provide it; opened <PR URL>
operator <op> (<env>): no cluster repo lists <org>/<repo>: register it with /cluster:add <org>/<repo> in the cluster repo
operator <op> (<env>): <org>/<a>, <org>/<b> list <org>/<repo>; add it to the one that runs <env>
```

The cluster PR (branch `cluster/operators-<system>`, title `feat(cluster): add <ops> for <system>`) is opened only when exactly one cluster repo lists the system. An open PR on that branch is reused and its URL printed. `/system:set --operators` refuses with `environments.<env>.operators is gone in 6.0 (the cluster repo installs every operator)`. `/system:ship` never applies operators. Before it merges the gitops PR, it stops with exit 1 and:

```
stopped before deploying: <org>/<cluster> does not provide <op>[, <op>] for <env>; merge <PR URL>
```

When no such PR exists, the line ends with `; run the system command again to open the cluster PR`.

### Fleet and doctor (AC-247.11, AC-247.1)

`/platform:fleet update` on a gitops-app repo that needs the migration opens no PR and reports `skipped: run /platform:update --migrate in <repo> (6.0 moves its operators to a cluster repo)`. In doctor, an operator row's `where` is `cluster repo <org>/<cluster>` (or `no cluster repo lists this system`). A missing operator's fix is `list <op> in <org>/<cluster>'s cluster.yaml (the system commands open that PR)`.

## Data

No new stored data. `~/.config/sdlc-foundry/settings.yml` gains `kube_contexts.<cluster>: <ctx>` after a proven takeover (A10).
