---
spec_id: 226-the-gitops-render-writes-the-system
title: The gitops render writes the system model into the cluster for the ai-ops engine
status: done
priority: P2
shape: platform
tracks: [240]
---

# 226 — The gitops render writes the system model into the cluster for the ai-ops engine

## Problem

Spec 124 (AC-124.9) lets an engine read the autonomy policy "from `cplat model show --json` (or the same JSON rendered into the cluster)". The ai-ops engine chose the rendered form in its spec 013 (AC-013.1): it reads the `cplat model show --json` document (schema 2) from the ConfigMap `ai-ops-model`, key `model.json`, in its own namespace, so that it needs no new credentials in the cluster and no second parser of `system.yaml`. The gitops render does not write that ConfigMap today: it writes the autonomy policy into the gitops repo only, so ai-ops falls back to its own `AutonomyPolicy` (AC-013.2) and a level set with `/system:autonomy` never reaches it. This spec closes that gap on the platform side: the render puts the model into the cluster, and Argo CD syncs it with the rest of the environment.

## Stories

- As a system owner, I want the autonomy I declare in `system.yaml` to reach the engine in the cluster with the normal Argo CD sync, so that the engine acts on the reviewed policy and not on a second copy in the cluster.
- As a system owner, I want a pause or a lowered level merged into the gitops repo to change what the engine reads in the same commit, so that git stays the one record of the policy.
- As a platform maintainer, I want the rendered model to be checked like every other rendered file, so that a stale or hand-edited copy fails CI instead of steering the engine.

## Acceptance criteria

- **AC-226.1** Given a system whose `environments.<env>.autonomy.engine` is set, when the system is rendered, then that environment's rendered manifests, synced by that environment's Argo CD application, contain exactly one ConfigMap named `ai-ops-model` in the namespace `ai-ops` with exactly one data key `model.json` and the labels `app.kubernetes.io/part-of: <system>` and `app.kubernetes.io/managed-by: gitops-app`.
- **AC-226.2** Given a gitops checkout, when the render writes the ConfigMap, then `model.json` parses to the same JSON value that `cplat model show --json` prints for that checkout (schema 2), including each environment's `autonomy` (declared and effective level, guardrails, `paused`, `promotion`) and each instance's `autonomy`; this holds for a system with defaults only, a declared `improve`, a top-level `autonomy: {paused: true}` and an instance `max`.
- **AC-226.3** Given an environment without `autonomy.engine` (no `autonomy`, or `autonomy` without `engine`), when the system is rendered, then that environment gets no `ai-ops-model` ConfigMap; a render after `engine` is removed removes the ConfigMap from the rendered manifests (so Argo CD prunes it), and a system with no `engine` in any environment renders byte for byte as before this spec.
- **AC-226.4** Given a change that changes the model (an edit to `system.yaml`, a `/system:autonomy set`, `pause` or `resume` pull request, or an image pin by pin-dev or `/instance:promote`), when the change is committed, then the same commit carries the matching change of `model.json`, and the render's check mode passes on that commit.
- **AC-226.5** Given a rendered tree whose `ai-ops-model` ConfigMap differs from what the render would write (hand-edited, stale, or present for an environment without `engine`), when the render's check mode runs, then it exits 1 and names the ConfigMap's environment.
- **AC-226.6** Given a system whose components declare generated and remote secrets and whose environments declare observability secrets, when the ConfigMap is rendered, then `model.json` holds only secret names, keys and store paths, never a secret value, and the ConfigMap is a ConfigMap (never a Secret).
- **AC-226.7** Given a system whose `model.json` would exceed 1,000,000 bytes, when it is rendered, then the render fails with `ai-ops-model: model.json is <n> bytes, at most 1000000 fit into a ConfigMap` and writes no file.
- **AC-226.8** Given two or more environments with `autonomy.engine` that run in the same cluster (no `environments.<env>.cluster`, or the same `cluster` value), when the system is rendered, then the ConfigMap is rendered once, in the first of them in promotion order, so that no two Argo CD applications own the same object; environments in different clusters each get their own.

## Non-goals

- The engine side: how ai-ops reads the ConfigMap, maps levels and falls back (ai-ops spec 013, AC-013.1 to AC-013.4).
- Modelling clusters or the engine as a part of the system (#265, #268); the namespace is fixed here (A1).
- Replacing or removing the autonomy policy that spec 124 renders into the gitops repo: it stays, for engines that read the repo.
- A new `system.yaml` key (such as an engine namespace or ConfigMap name); AC-124.1's key list stays as it is.
- Making Argo CD sync faster than it does today; the 5 minutes of AC-124.9 rely on the existing sync.
- The 4.x renderer.

## Assumptions

- **A1** The ConfigMap goes into the fixed namespace `ai-ops`, ai-ops' default, under the fixed name `ai-ops-model` and key `model.json` (other option: derive the namespace from the engine component's `external.namespace`, or a new key; affects AC-226.1). Confirmed by you on 2026-11-29: the system's Argo CD applications may write this ConfigMap into `ai-ops`, outside `<system>-<env>`; a configurable namespace belongs to #265/#268.
- **A8** The whole model, references only and never a secret value, may be readable in the cluster by anyone allowed to read ConfigMaps in `ai-ops` (decided by you on 2026-11-29; other option: only the autonomy part, which breaks ai-ops' AC-013.1; affects AC-226.2, AC-226.6).
- **A2** No ConfigMap without `engine`, even with a level set, because ai-ops then falls back to its `AutonomyPolicy` (AC-013.2) (other option: render it whenever `autonomy` is declared; affects AC-226.3).
- **A3** The whole schema 2 document is written, the same for every environment, not one slice per environment (other option: only that environment's part; affects AC-226.2).
- **A4** `model.json` is compared as parsed JSON, not byte for byte, with the output of `cplat model show --json` (other option: byte equality with sorted keys; affects AC-226.2).
- **A5** The size limit is 1,000,000 bytes of `model.json`, below the 1 MiB object limit of Kubernetes, and the render fails instead of truncating (other option: split into several keys; affects AC-226.7).
- **A6** Environments that share a cluster get one ConfigMap, owned by the first of them in promotion order (other option: one per environment with a name suffix such as `ai-ops-model-<env>`, which ai-ops' default name would not find; affects AC-226.8).
- **A7** Image pins change `model.json` (the model reports each instance's tag), so every pin commit carries a ConfigMap change (other option: leave tags out, breaking equality with `cplat model show --json`; affects AC-226.4).

## Notes for the architect

- The render runs as a standalone script in the gitops repo, while `cplat model show --json` is built by `cplat`; the equality of AC-226.2 needs one of the two to produce the document the other prints, tested like the existing equality test of the rendered autonomy policy (AC-124.9).
- The ConfigMap's namespace differs from the environment's Argo CD destination (`<system>-<env>`); the sync has to be allowed to write into `ai-ops`.

## Open questions

- ~~Is the fixed namespace `ai-ops` right, and may the system's Argo CD applications write into a namespace outside `<system>-<env>`?~~ Answered 2026-11-29: yes, `ai-ops` is fixed now and the Argo CD applications may write there; making it configurable belongs to #265/#268. See A1, AC-226.1, AC-226.8.
- ~~The whole model becomes readable in the cluster to anyone who may read ConfigMaps in `ai-ops`. Is that exposure acceptable?~~ Answered 2026-11-29: yes, it holds references only and no secret values. See A8, AC-226.2, AC-226.6.

## Changelog

- 2026-11-29 created
- 2026-11-29 priority P2 given by you
- 2026-11-29 amended: both open questions answered (namespace `ai-ops` fixed, Argo CD may write outside `<system>-<env>`; the whole model may be readable in the cluster), folded into A1 and A8
- 2026-11-29 approved
- 2026-11-29 building
- 2026-11-29 done
