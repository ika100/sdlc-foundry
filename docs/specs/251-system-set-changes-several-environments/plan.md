---
spec_id: 251-system-set-changes-several-environments
shape: platform
spec_hash: 2979e181a016
summary: "cplat system set takes one --env group per environment and opens one PR; cplat system wait takes --env more than once and waits for all of them against one deadline"
tasks:
  - id: t1
    title: "system wait: several --env in one call, one deadline"
    files: [scripts/cplat/envwait.py, tests/cplat/test_envwait_multi_env.py]
    covers: [AC-251.5, AC-251.6]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t2
    title: "system set: one --env group per environment, one render, one PR"
    files: [scripts/cplat/systemset.py, tests/cplat/test_systemset_groups.py]
    covers: [AC-251.1, AC-251.2, AC-251.3, AC-251.4, AC-251.5]
    parallel_safe: true
    depends_on: [t1]
    done: true
  - id: t3
    title: "/system:set: one call with a group per environment, one wait"
    files: [plugins/system/commands/set.md, docs/rules/plugins/system/commands/set.yml, plugins/system/README.md, plugins/system/.claude-plugin/plugin.json, .claude-plugin/marketplace.json, docs/changelog.d/251-system-set-several-environments.added.md]
    covers: [AC-251.7]
    parallel_safe: true
    depends_on: []
    done: true
---

# Plan — 251 system set changes several environments in one PR

The contract is [design.md](design.md). Levels: t1, t3 → t2. No gitops task (the platform repo has no gitops entry) and no ADR (the decisions are local to two commands).

## t1 — system wait: several --env in one call, one deadline

**Files:** scripts/cplat/envwait.py, tests/cplat/test_envwait_multi_env.py
**Covers:** AC-251.5, AC-251.6
**Goal:** `cplat system wait --env staging --env dev` waits for the apps of both environments in one call against one deadline, skips environments that run no app with `<env>: no app runs here`, and ends with one result line naming the environment of every app not ready; a single `--env` behaves exactly as today. It also offers `targets_of`/`runs_apps`, the one definition of "runs an app" that `system set` uses for its wait hint (AC-251.5).

**Implementation notes:**
- Extract `targets_of(m, system, env, names)` from `env_targets` (same targets, same order); non-shared targets carry `env=env`, including the observability app. `runs_apps(m, env)` = any non-shared target. `env_targets` keeps its signature.
- `main`: `--env` becomes `action="append"`, still required. One value: set `ns.env` to the string and call `system_wait` unchanged, because `promote.py` builds its own namespace with `env: str`. Several values: call the new `systems_wait(repo, ns, command)`.
- `systems_wait`: refuse a repeated env and named components with the design's messages; `wanted_revision` once; `model.load_remote` once; per env `targets_of` (unknown env error as today); `<env>: no app runs here` lines for envs without non-shared targets; merge targets, dropping a repeated app name.
- Context per waited env as in `system_wait` (`envcluster.cluster_of`, `kube_contexts_with_source`, `env_context`, `resolve_context`); group envs by the resolved context, and list each context's apps once.
- `watch` gets a keyword-only option for multi-environment output (default off, so single-env and `cluster wait` output is unchanged). It prefixes progress lines with `t.env` for non-shared targets, writes RED as `RED: <env>: <app> at …`, and writes TIMEOUT as `TIMEOUT: <k> of <n> app(s) in <envs not ready> not ready after …` with `  <env>: <app>: <why>` lines. READY takes the label it is given.
- Several contexts: run `watch` per context in the order of its first env, with `timeout - elapsed` each. A RED returns at once. After a TIMEOUT, judge the remaining contexts with timeout 0 and merge the behind apps into one TIMEOUT. A READY sums the app counts. Return lines are the no-app lines, then the one result block.
- Update the module docstring's usage line.
- Unit tests, with `kubectl`, `git` fetch, `waits.now`/`sleep` and `ship.say` replaced as in `test_143_envwait.py`: two envs on one context reach READY, a no-app env line, a TIMEOUT naming both envs, a RED with its env, two contexts sharing one deadline, the duplicate/components errors, and one `--env` matching today's lines.

**Done when:** the AC-251.6 acceptance tests pass, plus `test_143_envwait.py`, `test_148_transient_errors.py`, `test_wait_pending_892_902.py`, `test_db_pull_visible_925.py`, `test_registry_recheck_1003.py`, `test_201_commands.py`, `test_199_grafana.py` and the new unit tests.

## t2 — system set: one --env group per environment, one render, one PR

**Files:** scripts/cplat/systemset.py, tests/cplat/test_systemset_groups.py
**Covers:** AC-251.1, AC-251.2, AC-251.3, AC-251.4, AC-251.5
**Goal:** `cplat system set --env staging --host H --observability lgtm --env prod --host H --env dev --observability lgtm --pr` checks every group, writes `system.yaml` once, renders once and opens one PR with the design's branch, title, body, JSON and wait hint. A one-group call stays byte for byte as today.

**Implementation notes:**
- Parser: the `--env` action appends a group `{env, keys}`; the five key actions write into the newest group, or into a "before any group" holder when no group is open yet. After parsing, one group takes the holder's keys (the group's own keys win). With several groups, a non-empty holder raises `--<key> comes before the first --env`. Keep `--env` required and the help texts.
- Checks, before `require_clean` and any write, groups in order: a duplicate env (`environments.<env>: given twice`), an unknown env (today's message), a group with no key (today's message for one group, `environments.<env>: nothing to change` for several), then the existing `check_*` per key, with `check_observability` against that env's block. Then mark no-op groups (`observability off` without the block).
- Move today's per-group logic (the wanted dict, the `will_do` lines, applying keys to `conf`) into helpers called once per group, so the single-group path produces today's exact lines and the `did` slicing no longer relies on `noop` offsets.
- One `snapshot`, one `gitops.save`, one `gitops.render` (with `restore` on failure), one `rendered_changes`.
- Several groups: report title, branch (`system/set-` + slugs joined by `-`), PR title with the 72-character fallbacks, PR body, `next_steps`, the `Grafana (<env>):` lines and the `data` keys `environments`, `wait`, `no_wait`, all exactly as in design.md. One group: today's title, branch, body and `data`.
- Wait hint: `import envwait` inside the function, then `envwait.runs_apps(model.load_dir(app_dir), env)` per changed env, after the save (before it for `--dry-run`). Append ` --system <S>` when `--system` was passed.
- `console/preview.py` calls `systemset.main(argv)`. Its signature and the single-group output stay, so it needs no change.
- Unit tests on the spec 114 gitops checkout fixture (`gitops5`, as in `test_system_set.py`), with `gitops.open_pr` replaced: the parser's group assignment, a key before the first of several `--env`, the title fallbacks, the body, the JSON shape, a no-op group among changed ones, the wait hint with an env that runs no app, and a later group's error leaving every file untouched.

**Done when:** the AC-251.1 to AC-251.5 acceptance tests pass, plus `test_system_set.py`, `test_status_window_set_placement_429.py`, `test_199_grafana.py`, `test_settings_commands_187.py` and the new unit tests.

## t3 — /system:set: one call with a group per environment, one wait

**Files:** plugins/system/commands/set.md, docs/rules/plugins/system/commands/set.yml, plugins/system/README.md, plugins/system/.claude-plugin/plugin.json, .claude-plugin/marketplace.json, docs/changelog.d/251-system-set-several-environments.added.md
**Covers:** AC-251.7
**Goal:** the coordinator turns a request that names several environments into one `cplat system set` call with one `--env` group per environment, and after the merge into the one `cplat system wait` the report names.

**Implementation notes:**
- `set.md`: the description and the usage paragraph say one `--env` group per environment (`--env <env> <keys>` repeated) in one call. Step 3 waits with the wait command the report prints after the merge (one `--env` per environment that runs an app), and skips the environments the report says need no wait. Keep `cplat system wait` named, because `test_143_waits_docs.py` checks it.
- A new rule sentence (one call, not one per environment) carries its reason (one PR and one rollout to wait for instead of one per environment) and gets entry `R7` in `set.yml`, `class: practice`, `source: "spec 251"`. A reworded existing rule keeps its entry's `text` in sync.
- The prompt must not grow (rule 6 in `docs/rules/README.md`), so tighten other sentences of `set.md` until the file has at most its current bytes. Check with `cplat platform rules check --only plugins/system/commands/set.md`.
- `plugins/system/README.md`: the `/system:set` row says one or more environments, one PR.
- Bump the system plugin `1.27.3` → `1.28.0` in `plugin.json` and `marketplace.json`.
- Changelog fragment (`added`), format per `docs/changelog.d/README.md`: `/system:set` changes several environments in one PR, and `cplat system wait` takes `--env` more than once.

**Done when:** the AC-251.7 acceptance tests pass, plus `cplat platform rules check`, `test_143_waits_docs.py`, `devbox run validate`, and `cplat platform pr-check` for the changelog and plugin-version rules.
