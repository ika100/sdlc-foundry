# Design — 251 system set changes several environments in one PR

## Decisions

- **Groups by position, parsed by argparse actions.** `--env` is an `append`-style action that opens a new group; each key flag (`--promote`, `--policy`, `--host`, `--operators`, `--observability`) is an action that writes into the newest group. That keeps one parser (help text, `--dry-run`, `--json`, the console preview's `systemset.main(argv)`) and needs no hand-written argv splitter (AC-251.1).
- **One `--env` keeps today's order-free parsing.** A key flag given before the only `--env` still applies to it (`--host H --env staging` works today), so a single-environment call behaves exactly as before (AC-251.2). With several `--env`, a key flag before the first one is refused, because it would belong to no environment.
- **Every group is checked before anything is written** (A3: the same environment twice is refused). The existing `check_*` functions run per group; the first error stops the call before `require_clean`, `gitops.save` and `render` (AC-251.3).
- **Single-environment output stays byte for byte.** Report title, `will_do`/`did` lines, branch, PR title, PR body and the `--json` keys of a one-group call are unchanged; the new `environments`, `wait` and `no_wait` keys and the wait hint appear only with two or more groups (AC-251.2, AC-251.4, AC-251.5).
- **Branch `system/set-<env1>-<env2>…`** in the order given (A2).
- **"Runs an app" has one definition**, in `envwait`: the environment has at least one target that is not shared (a component instance, a resource instance's app, or the observability app). `system set` asks the same function on the working tree that `system wait` asks at the wanted revision, so the hint and the wait agree on which environments need a wait (AC-251.5, AC-251.6).
- **One wait, one deadline, sequential per cluster.** `system wait` with several `--env` reads the wanted revision and the model once and merges the targets of all environments (the shared Grafana app once). Environments whose clusters resolve to the same kube context are watched in one `watch` call. A system whose environments sit on different clusters (spec 201) is watched one context after the other, each with what is left of the single `--timeout`; after a TIMEOUT the remaining contexts are judged once (timeout 0), so the final TIMEOUT names every app not ready. A RED ends the wait at once, as today. Generalising `watch` to several contexts per poll was rejected: it rewrites the poll loop for a case (multi-cluster plus multi-environment request) that is rare, and sequential waiting costs nothing when every environment must be ready anyway.
- **Components with several `--env` are refused** (`name components with one --env`), because a component list per environment is not asked for and a shared list is ambiguous.
- No ADR: the group syntax and the multi-environment wait are local to these two commands.

## Modules

| Module | Responsibility | New / changed |
|---|---|---|
| `scripts/cplat/envwait.py` | `targets_of`/`runs_apps` (pure, from a model); `system wait` takes `--env` more than once; `watch` prefixes lines with the environment and builds multi-environment result lines | changed |
| `scripts/cplat/systemset.py` | group parsing, per-group checks, one write + one render, multi-environment report, PR, JSON and wait hint | changed |
| `plugins/system/commands/set.md` | one call with one group per environment, one wait after the merge | changed |

## Contract

### `cplat system set`

```
cplat system set --env ENV KEY... [--env ENV KEY...]... [--system S] [--repo-dir D] [--pr] [--dry-run] [--json]
KEY := --promote RULE | --policy POLICY | --host HOST | --operators WHO | --observability VALUE
```

Values and their checks are unchanged. A key repeated inside one group: the last one wins (argparse, as today).

**Errors** (exit 1, `PlatformError`, nothing written, no PR; checked in this order, groups in the order given):

| Case | Message | Hint |
|---|---|---|
| several `--env`, a key before the first | `--<key> comes before the first --env` | `put each key after the --env it is for` |
| same environment twice | `environments.<env>: given twice` | `give each environment one --env group` |
| unknown environment | `no environment '<env>' in <system>` (today's) | `environments: …` (today's) |
| group without key, one group | `nothing to change` (today's) | today's |
| group without key, several groups | `environments.<env>: nothing to change` | `pass at least one of --promote, --policy, --host, --operators, --observability after --env <env>` |
| bad value | today's `environments.<env>.<key>…` messages from `check_promote`, `check_policy`, `check_host`, `check_operators`, `check_observability` | today's |

A group whose only key is `--observability off` on an environment without the block is a no-op group: its `will_do` line is today's `environments.<env>.observability is not set; nothing to remove`, its `keys` are `[]`, and it is left out of branch, title and body. All groups no-op: the report says `nothing to change` and opens no PR (exit 0).

**One group** (AC-251.2): output, files, branch `system/set-<env>`, title `chore(system): set <env> <keys>`, body and JSON exactly as before this spec.

**Several groups** (AC-251.1, AC-251.4, AC-251.5):

- Report title: `system set: staging, prod, dev (<system>)`.
- `will_do`: today's per-key lines for each group in order, then `regenerate ApplicationSets and manifests (render.py)` once, then (with `--pr`) `[outward] open a pull request (branch system/set-…)`. `did` repeats the applied key lines, `updated system.yaml and regenerated <n> file(s)`, `opened <url>`.
- `system.yaml` is saved once and `gitops.render` runs once; a render failure restores the snapshot (today's `restore`).
- Branch: `system/set-` + `-`.join(`gitops.slug(env)` for each changed group).
- PR title: `chore(system): set ` + `, `.join(`<env> <keys space-separated>`); if longer than 72 characters, `chore(system): set ` + `, `.join(envs); if still longer, `chore(system): set <n> environments`.
  Example: `--env staging --host H --observability lgtm --env prod --host H --env dev --observability lgtm` → `chore(system): set staging, prod, dev` (the long form is 75 characters).
- PR body:
  ```
  `/system:set`: changes several environments.

  - staging: host, observability
  - prod: host
  - dev: observability

  Generated files regenerated by `devbox run render`.
  ```
- `next_steps`, after today's PR / no-PR step:
  - when at least one changed environment runs an app: ``after the merge, wait once: `cplat system wait --env staging --env dev --refresh` `` (environments in the order given; ` --system <S>` appended when `--system` was passed);
  - per changed environment that runs no app: `prod runs no app: it needs no wait`.
- Text mode prints `Grafana (<env>): <model.grafana_location(host, system)>` per group that sets `--observability lgtm`, after the report (one group: today's `Grafana: …` line).
- `--json` `data` (in addition to `will_do`, `did`, … from `Report`; paths and URLs below are illustrative, `grafana_url` is `model.grafana_url(host, system)` with the group's host or the environment's current one):

  ```json
  {
    "changed": ["applications/shop/…", "bootstrap/…"],
    "pr": "https://github.com/acme/shop-gitops/pull/7",
    "environments": {
      "staging": {"keys": ["host", "observability"], "grafana_url": "<model.grafana_url(...)>"},
      "prod":    {"keys": ["host"]},
      "dev":     {"keys": ["observability"], "grafana_url": "<model.grafana_url(...)>"}
    },
    "wait": "cplat system wait --env staging --env dev --refresh",
    "no_wait": ["prod"]
  }
  ```
  `environments` keys are in the order given. `keys` lists the applied keys in flag order (`[]` for a no-op group). `grafana_url` is present when the group sets `observability` (`null` unless the value is `lgtm`), as today's top-level key. `wait` is `null` when no changed environment runs an app. With `--dry-run`: `changed` absent, `pr` `null`, the rest as above. With every group no-op: `changed` `[]`, `pr` `null`, `wait` `null`, `no_wait` `[]`.

"Runs an app" is `envwait.runs_apps(model.load_dir(app_dir), env)` on the working tree (after the save; before it for `--dry-run`; system set changes no instance, so both give the same answer).

### `envwait` helpers

```python
def targets_of(m: model.Model, system: str, env: str, names: list[str]) -> list[Target]
    # today's body of env_targets after the model is loaded: same targets, same order;
    # every non-shared Target carries env=env (the observability app too)
def runs_apps(m: model.Model, env: str) -> bool
    # any(not t.shared for t in targets_of(m, m.system, env, []))
```

`env_targets` keeps its signature and calls `targets_of`.

### `cplat system wait`

```
cplat system wait --env ENV [--env ENV]... [<component>…] [--revision SHA] [--refresh] [--timeout S] [--context C] [--system S] [--repo-dir D]
```

- One `--env`: exactly today's behaviour and output (`system_wait(repo, ns, command)` keeps taking `ns.env: str`; `promote.py` calls it unchanged).
- Several `--env` (AC-251.6), errors (exit 1): the same environment twice → `--env <env> given twice`; components named → `name components with one --env` (hint `run one wait per environment for single components`); an unknown environment → today's `no environment '<env>' in system <system>`.
- The wanted revision is read once; the model is loaded at it once; targets are merged across environments, an app name occurring twice (the shared `operator-lgtm`) is kept once.
- An environment without a non-shared target is not waited for and adds the line `<env>: no app runs here` (in the returned lines, before the result line, in the order given).
- Progress lines (one per state change, as today) are prefixed with the environment of the target: `staging: shop-api-staging: Synced/Healthy at 1a2b3c4, runs 1.4.0`. Shared targets keep no prefix.
- Hard-refresh notice: unchanged wording.
- Result lines (exit codes unchanged: 0 READY, 1 RED, 2 TIMEOUT):
  - `READY: <n> app(s) in staging, dev run 1a2b3c4` — `n` the non-shared targets, the environments waited for in the order given; shared-app `WARNING:` lines follow as today. Every environment without an app: `READY: 0 app(s) in <all given envs> run 1a2b3c4`.
  - `RED: <env>: <app> at <rev7>: <why>`.
  - `TIMEOUT: <k> of <n> app(s) in <envs of the apps not ready> not ready after <t>s (wanted revision <rev7>)`, then one `  <env>: <app>: <why>` per app not ready, then today's `--refresh` hint lines with the full command.
- Context: per environment as today (`--context`, configured context, `kube_contexts` of the environment's cluster, the system's own cluster, the current context); environments that resolve to the same context share one `watch`. Several contexts: watched in the order of their first environment, one deadline (`--timeout` counted from the start of the call), as in Decisions.

## Data

No schema change: `system.yaml` keys and values are those of spec 122.
