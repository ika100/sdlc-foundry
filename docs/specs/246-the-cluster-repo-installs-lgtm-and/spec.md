---
spec_id: 246-the-cluster-repo-installs-lgtm-and
title: The cluster repo installs LGTM and checks who needs it
status: done
priority: P1
shape: platform
tracks: [265]
explored: true
---

# 246 — The cluster repo installs LGTM and checks who needs it

## Problem

A system environment with `observability: {ui: lgtm}` points its collector at the shared LGTM stack in the cluster's `observability` namespace. Today only a system repo with `property_operators: install` installs that stack. A cluster repo never does: `lgtm` is not an allowed name in its `operators`, and its `cluster-up` turns the stack off. So a system registered with a cluster repo (every environment `operators: owner`) sends its traces, metrics and logs to a backend nobody installed, and `devbox run check` passes anyway (issue #265). The cluster owner finds out only when Grafana shows nothing. This is the first of three specs for the repo model in which the cluster repo holds everything a cluster shares. It ships in 5.x, before the two 6.0 specs.

The picture shows the repo model the three specs lead to. The highlighted part is what this spec adds. The rest is context: a cluster repo for every system and a system for a lone library come with the two 6.0 specs and are not built here.

![Target repo model: a cluster repo lists system repos, a system repo lists component repos; Argo CD reads the operators, the LGTM stack and one app per system from the cluster repo and a system's apps, manifests and pins from its system repo; highlighted, the LGTM stack the cluster repo installs, the telemetry a system's environment sends to it, and the check that fails when a listed system asks for LGTM that cluster.yaml lacks](repo-model.svg)

This spec covers the part of #265 about the missing backend: the cluster repo can install LGTM, and its check catches a system that asks for LGTM on a cluster that has none. The rest of #265 stays open: a cluster-level `observability:` block in `cluster.yaml` (with `exportTo`), systems opting in with `observability: cluster`, and `/cluster:new` asking about observability.

## Stories

- As a cluster owner, I want to list `lgtm` in `cluster.yaml` like any other operator, so that the systems on my cluster have the telemetry backend their `ui: lgtm` points at, installed and upgraded once for the whole cluster.
- As a cluster owner, I want `devbox run check` to fail when a registered system asks for LGTM that my cluster does not provide, so that telemetry sent to nowhere shows up in CI and not weeks later in an empty Grafana.
- As a cluster owner who runs LGTM myself, I want to declare it as provided outside the repo, so that the check accepts it and the render installs no second one.
- As the owner of an existing cluster repo or system, I want this release to change nothing for me unless I use LGTM, so that `/platform:update` stays safe.

## Acceptance criteria

- **AC-246.1** Given a cluster whose `operators` (in `cluster.yaml`, or in its exception file with `clusters`) lists `lgtm`, when `devbox run render` runs, then that cluster's tree holds exactly one Argo CD application `operator-lgtm` in `argocd`, without a resources finalizer, under the operators root. Its manifests run the platform's pinned LGTM image as a Deployment and a Service named `lgtm` in the namespace `observability`, and the Service serves OTLP over HTTP on port 4318. They also hold the HTTPRoute `grafana` in `observability` for the host `grafana.localhost` on the shared Gateway, as a system repo renders it. The application name, the resource names (route included) and the namespace are the ones a system repo with `property_operators: install` renders, so a cluster where a system installed LGTM is taken over in place and the stack is not installed a second time. A cluster that does not list `lgtm` gets no `operator-lgtm` and no LGTM file. The error for an unknown operator name lists `lgtm` among the allowed names.
- **AC-246.2** Given a cluster that lists `lgtm`, when a person runs `devbox run bootstrap [<cluster>]` or `devbox run cluster-up [<cluster>]`, then Argo CD installs the stack through `operator-lgtm`, and the cluster ends with exactly one Deployment `lgtm` in `observability`, managed by that application. Bootstrap does not wait for LGTM before it applies the systems root, because LGTM has no CRD. `cluster-up` installs no LGTM of its own outside Argo CD.
- **AC-246.3** Given a registered system with an environment whose `observability.ui` is `lgtm`, and that environment runs on a cluster that neither lists `lgtm` nor declares it external, when `devbox run check` runs, then it exits 1 and prints one line per such environment: `ERROR: <system> (<env>): needs lgtm, which cluster.yaml does not list in operators`, or, in a repo with `clusters`, `ERROR: <system> (<env>): needs lgtm, which cluster <cluster> does not install`.
- **AC-246.4** Given a registered system, when `devbox run check` runs, then only environments whose `observability.ui` is `lgtm` need `lgtm`, and each one is checked against the cluster that runs it. An environment with `ui: none`, with `exportTo` or without an `observability` block needs no `lgtm`, even when another environment of the same system needs it on another cluster. When every such environment runs on a cluster that provides `lgtm`, the check reports no error for it, and the system's `OK:` line lists `lgtm` among the needed operators.
- **AC-246.5** Given a cluster that declares `lgtm` external (`- lgtm: {external: "<x.y.z>"}`, or the same entry in its exception file), when render, check and bootstrap run, then that cluster's tree holds no `operator-lgtm` and no LGTM file, and the check counts `lgtm` as provided on that cluster. The stated version is compared with the version of the platform's pinned LGTM image, as AC-233.2 compares operator versions: no line when they are equal, a `WARNING:` line and exit 0 when only the patch number differs, an `ERROR:` line and exit 1 when the major or minor number differs. Bootstrap creates, changes and deletes nothing for it and checks no CRD for it.
- **AC-246.6** Given a cluster repo that does not list `lgtm`, whose registered systems have no environment with `observability.ui: lgtm`, when it takes this release with `/platform:update` and runs `devbox run render`, then no rendered file changes, and `devbox run check`, `devbox run bootstrap` and `devbox run cluster-up` print and do what they did before. A system repo's rendered tree does not change with this release. (From 6.0, spec 247 removes `property_operators`: a system renders no LGTM of its own.) (guard)
- **AC-246.7** Given the cluster template and the cluster guide of this release, when a person reads them, then the comment on `operators` in the template's `cluster.yaml` lists `lgtm` among the allowed names. The guide no longer says that a cluster repo never installs LGTM. It says how to list `lgtm`, how to declare it external, that a system needs it for every environment with `ui: lgtm`, and how to replace an LGTM extra with the listed operator. It also warns that anyone who reaches the cluster's Gateway with the Host header `grafana.localhost` reaches Grafana, and it says to declare LGTM external on a shared or public cluster.

## Non-goals

- `/system:new` turning LGTM on for a new local cluster: it belongs to the later 6.0 spec in which `/system:new` creates the cluster repo.
- Issue #268: runners, the gateway and other shared infrastructure in `cluster.yaml` stay a separate change.
- A cluster-level `observability:` block in `cluster.yaml` (with `exportTo`), systems opting in with `observability: cluster`, and `/cluster:new` asking about observability (the rest of #265).
- Persistent storage, dashboards, retention or high availability for the LGTM stack: the cluster repo installs the same single-instance stack a system repo installs today.
- Moving an LGTM that runs as an extra to the listed operator automatically: the guide describes the steps (AC-246.7).
- Changing how a system repo outside a cluster repo installs LGTM.

## Assumptions

- **A1** LGTM is named as one more entry `lgtm` in the existing `operators` list, with the same per-cluster exceptions (ADR-114) and the same `{external: "<x.y.z>"}` form (ADR-140), not under a key of its own (other option: an `observability:` key in `cluster.yaml`, which belongs to the open part of #265; affects AC-246.1, AC-246.5).
- **A2** A system that installs LGTM itself never meets a cluster repo's LGTM, because the check already refuses any registered environment without `operators: owner` (AC-125.11), and a system renders no LGTM for an owned environment. The shared application name `operator-lgtm` makes a cluster that a system set up converge on one owner (ADR-060 decision 6) (other option: a separate check for two LGTM installations; affects AC-246.1, AC-246.6).
- **A3** `cluster-up` keeps starting no LGTM itself. A listed `lgtm` reaches the local cluster through the bootstrap and Argo CD, as the other listed operators do, so the stack has one owner (spec 146) (other option: `cluster-up` starts LGTM when `cluster.yaml` lists it; affects AC-246.2).
- **A4** A missing LGTM is an `ERROR` that fails the check, as the user decided, even for an existing cluster repo whose systems already ask for `ui: lgtm`. The running cluster and the systems are not changed, and the fix is one line in `cluster.yaml` (`lgtm`, or `lgtm` declared external). That is how this spec reads "not breaking" (other option: a `WARNING` in 5.x and an `ERROR` from 6.0; affects AC-246.3).
- **A5** An environment needs `lgtm` only when its own `observability.ui` is `lgtm`, checked against the cluster that runs it, so a system can use LGTM in dev on `local` and `exportTo` in prod on another cluster (other option: a system that asks for LGTM anywhere needs it on every cluster it runs on; affects AC-246.4).
- **A6** An external LGTM's version is compared with the tag of the platform's pinned LGTM image (today 0.35.0), with the patch, minor and major rule of AC-233.2 (other option: no version check for an external LGTM; affects AC-246.5).
- **A7** The listed LGTM is the same plain-manifest, single-replica stack the system render writes, with no persistent volume, so its data does not survive a restart, as today (other option: a chart with storage; affects AC-246.1).
- **A8** This ships in 5.x and is not breaking; existing cluster repos and systems keep working unchanged (affects AC-246.6) (decided in explore).
- **A9** Non-goal: `/system:new` turning LGTM on for a new local cluster; it belongs to the later 6.0 spec in which `/system:new` creates the cluster repo (affects AC-246.2) (decided in explore).
- **A10** Non-goal: issue #268 (runners, gateway and other shared infrastructure in `cluster.yaml`) stays a separate change (affects none) (decided in explore).
- Decided by the user (2026-12-14, stop of spec-246.2): Add depends_on: [t2] to t4 in plan.md so t4 is rebuilt/marked done after t2? Answer: "Add t2 to t4's dependencies in plan.md (t4 depends on t2: its clusters-path doctor test needs the cluster render to accept lgtm). Keep t4's commit 8b098df2, build t2 next, then let t4's verification run against t2. Plan order only; no criterion changes."
- Decided by the user (2026-12-14, stop of spec-246.3): PR #1477: e2e backups, scaling and core (run 49361082221) stayed pending with no runner for 19+ min, so land timed out; every other check is green and the PR is open and unmerged. Rerun that run, then call `cplat component ship land` again. Answer: "Environment only: the e2e run 49361082221 had no runner because other PRs' CI held the runners. I reran it. Call cplat component ship land again and merge on green."

## Notes for the architect

- Today a system repo with `property_operators: install` renders LGTM under its own `operators/`, a cluster repo never installs it, and the cluster repo's `cluster-up` runs with `WITH_LGTM=0`. Issue #265 reports the gap this leaves.
- The cluster repo's check computes needs without LGTM today, while the system render's own list of property operators already adds `lgtm` for `ui: lgtm`. One shared rule for both keeps them from drifting apart.
- The LGTM application today points at the system repo's `operators/lgtm` path. The cluster repo needs the same objects at its own path, built by the same functions (ADR-060 decision 5).
- The bootstrap waits for a CRD per installed operator (AC-201.6), and the external-operator check looks for a CRD (AC-233.4). LGTM has none, so both must skip it.
- A later cluster rendered by an older kept renderer (ADR-114 decision 3) does not know `lgtm`. Listing it there needs a clear error or a promotion first, as for any operator a release adds.
- AC-227.3 already refuses an extra named `operator-<op>` for a rendered operator, so an extra named `operator-lgtm` collides once `lgtm` is listed. An LGTM extra under the names `lgtm`/`observability` would fight the listed stack. The guide must say so (AC-246.7).
- The cluster guide's sentence "`lgtm` is not a cluster-repo operator" and spec 227's non-goal "new platform-managed operators for ... LGTM" describe the state this spec changes. Neither is an active criterion.

## Open questions

- ~~The system render's LGTM includes an HTTPRoute `grafana` for the host `grafana.localhost` on the shared Gateway, and the stack's Grafana takes logins without real credentials. Should the cluster repo, which also runs real clusters, render that route as well? (suggested: yes, the same objects the system render writes, so takeover stays in place and nothing is exposed that a system repo does not already expose; the guide says that anyone who reaches the Gateway with that Host header reaches Grafana, and that LGTM on a shared or public cluster should be declared external instead; affects AC-246.1, AC-246.7)~~ Answered 2026-12-10: yes, the same route; folded into AC-246.1 (the route) and AC-246.7 (the warning and the advice to declare LGTM external).

## Changelog

- 2026-12-10 created
- 2026-12-10 priority P1 proposed: P1: normal bug or feature
- 2026-12-10 amended: open question on the Grafana route answered (same route as a system repo); AC-246.1 and AC-246.7 clarified
- 2026-12-10 approved
- 2026-12-14 building
- 2026-12-14 answer to the stop of spec-246.2 approved by the user: "Add t2 to t4's dependencies in plan.md (t4 depends on t2: its clusters-path doctor test needs the cluster render to accept lgtm). Keep t4's commit 8b098df2, build t2 next, then let t4's verification run against t2. Plan order only; no criterion changes."
- 2026-12-14 done
- 2026-12-14 answer to the stop of spec-246.3 approved by the user: "Environment only: the e2e run 49361082221 had no runner because other PRs' CI held the runners. I reran it. Call cplat component ship land again and merge on green."
- 2026-12-20 approved: amendment of AC-246.6 by the person (cplat dispatch answer, 2026-12-20): the guard no longer promises that a system with `property_operators: install` renders its own LGTM, since spec 247 removes `property_operators` in 6.0
