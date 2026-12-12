---
spec_id: 251-system-set-changes-several-environments
title: system set changes several environments in one PR
status: draft
priority: P1
shape: platform
---

# 251 — system set changes several environments in one PR

## Problem

`cplat system set` (`scripts/cplat/systemset.py`, `/system:set`) changes one environment per call: `--env` is required once, and the call takes any of `--promote`, `--policy`, `--host`, `--operators` and `--observability` for that environment and opens one PR (`system/set-<env>`). A request that touches several environments therefore becomes one PR per environment, each with its own check wait, merge and `cplat system wait`, one after another, because each branch is cut from the `main` the previous one merged into.

Journey 41 (platform 5.39.0), sentence 8: "Give staging and prod local hosts I can open in the browser, turn on the Grafana observability stack for dev and staging, and promote both components to staging." The coordinator ran three `system set` PRs in a row, #12 (staging: host, observability), #13 (prod: host) and #14 (dev: observability), each with `pr wait` (46, 41 and 71 s) and `system wait` (4, 18 and 37 s): **4.7 min from 09:23:05 to 09:27:48**, in the person's foreground (journey 40: 4.5 min for the same sentence). Prod ran no app yet, so its 18 s wait checked nothing. One PR and one wait would take about 1.5 min.

## Stories

As someone setting up a system's environments, I want to change several environments in one `system set` call, so that I wait for one PR and one rollout instead of one per environment.

As the coordinator, I want one wait that covers every changed environment and skips the ones that run no app, so that I do not run a wait that checks nothing.

## Acceptance criteria

- **AC-251.1** Given a call with several environment groups, where each `--env <env>` starts a group and the key flags after it (`--promote`, `--policy`, `--host`, `--operators`, `--observability`) apply to that environment, when `cplat system set --env staging --host H --observability lgtm --env prod --host H --env dev --observability lgtm --pr` runs, then `system.yaml` changes for all three environments, the manifests are rendered once, and one PR is opened on one branch.
- **AC-251.2** Given a call with one `--env`, when it runs, then its output, files, branch name and PR title are the same as before this spec. (guard)
- **AC-251.3** Given a group that fails its checks (an unknown environment, a value its environment does not take, a host with an unknown placeholder, a group with no key, or the same environment twice), when the call runs, then it changes no file, opens no PR, and the error names the key `environments.<env>.<key>` as today.
- **AC-251.4** Given a multi-environment PR, when it is opened, then its title is at most 72 characters (`chore(system): set staging, prod, dev` when the keys do not fit), its body lists each environment with its changed keys, and `--json` reports `changed` and the keys per environment.
- **AC-251.5** Given several environments in one call, when the report ends, then it names one wait command for the environments that run at least one app (`cplat system wait --env staging --env dev --refresh`) and says, per environment that runs no app, that it needs no wait.
- **AC-251.6** Given `cplat system wait` with `--env` given more than once, when it runs, then it waits for the apps of all those environments in one call against one deadline, prints a line per app state change with its environment, and ends with one `READY:`, `RED:` or `TIMEOUT:` that names the environment of every app that is not ready. An environment with no app adds the line `<env>: no app runs here` and is not waited for.
- **AC-251.7** Given `/system:set` with a request that names several environments, when the coordinator runs it, then it makes one `cplat system set` call with one group per environment, and after the merge one `cplat system wait` call.

## Non-goals

- New keys for `system set`, or other values for the existing ones.
- Changing components or resources in the same PR (`/component:set`, `/resource:*` stay separate commands).
- Promotions: `/instance:promote` keeps its own PR.

## Assumptions

- **A1** The repeated `--env` group form is the only new syntax (other options, see the open question: a comma list `--env staging,prod` applying the same keys to each, or both forms; affects AC-251.1).
- **A2** The branch of a multi-environment PR is `system/set-<env1>-<env2>…` in the order given (other option: `system/set-environments`; affects AC-251.1).
- **A3** The same environment given twice is refused rather than merged into one group, so a typo cannot silently override a key (other option: merge the groups, a later key winning; affects AC-251.3).

## Open questions

- **Which form names several environments?**
  - **A, repeated groups** (`--env staging --host H --observability lgtm --env prod --host H`): any mix of keys per environment in one call; journey 41's sentence 8 is one call. Argument parsing splits the argument list at each `--env`.
  - **B, a comma list** (`--env staging,prod --host '{component}.{system}-{env}.localhost'`): shorter when every environment gets the same keys, but sentence 8 still needs two calls (hosts for staging and prod, observability for dev and staging), so two PRs.
  - **C, both**: a group's `--env` may be a comma list.
  - **Recommendation: A.** It covers every mix in one PR with one syntax to learn; C can follow if the comma form is asked for.

<!-- Priority levels (spec 196) for the product-manager's PRIORITY line: P0 an outage, data loss, a security problem, or something that blocks all other work; P1 a normal bug or feature; the fallback when nothing signals urgency; P2 cosmetic, a convenience, or something with an easy workaround. A reason is "P<n>: <phrase>", one of: P0: outage, data loss, security problem, blocks all other work; P1: normal bug or feature; P2: cosmetic, convenience, easy workaround. -->

## Changelog

- 2026-12-12 created
- 2026-12-12 priority P1 given by you
