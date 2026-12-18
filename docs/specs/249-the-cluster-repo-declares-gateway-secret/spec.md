---
spec_id: 249-the-cluster-repo-declares-gateway-secret
title: The cluster repo declares gateway, secret store, pull secret
status: done
priority: P1
shape: platform
explored: true
---

# 249 — The cluster repo declares gateway, secret store, pull secret

## Problem

Every system assumes three things about the cluster it runs on: the Gateway its routes attach to, the secret store its secrets are read from, and a credential to pull its images from the registry. Today each system names the gateway and the secret store in its own `system.yaml` (defaults `kube-system/traefik-gateway` and `platform-secrets`), and nothing compares them with the cluster. A system that names another gateway renders routes that attach nowhere, and the cluster repo's check passes. The pull secret `ghcr-pull` is made by hand in each namespace: only the local `cluster-up` creates it, and on a real cluster a person must remember it for every new environment. With spec 247 the cluster repo becomes mandatory in 6.0, so it is the place to declare these once and check every listed system against them. This covers part of issue #268. The rest of #268 (domain and TLS issuer, Argo CD upgrades, storage class) stays open.

The picture shows the target repo model. The highlighted parts are what this spec adds: `cluster.yaml` declares the gateway, the secret store and the pull secret; a system's `system.yaml` keeps `gateway` and `secretStore`; and the cluster repo's check fails when a listed system names another gateway or secret store than its cluster.

![Target repo model: a cluster repo lists the system repos and holds one Argo CD app per system, the operators and LGTM; highlighted, its cluster.yaml declares the gateway, the secret store and the pull secret, the system repo's system.yaml keeps gateway and secretStore, and the cluster repo's check fails when a listed system names another gateway or secret store; Argo CD on the cluster reads both repos and deploys the system's namespaces](repo-model.svg)

## Stories

- As a cluster owner, I want to declare the cluster's gateway, secret store and pull credential once in `cluster.yaml`, so that every system on the cluster uses the same ones without a hand step per namespace.
- As a cluster owner, I want the check to fail when a listed system names another gateway or secret store, so that routes and secrets that point nowhere show up in CI and not as a broken deployment.
- As a system owner, I want my namespaces to get the pull secret by themselves, so that a new environment pulls its private images on the first try.
- As someone who creates a cluster repo, I want `/cluster:new` to take these values as flags with today's defaults, so that it never stops to ask.

## Acceptance criteria

### Declaring

- **AC-249.1** Given `cluster.yaml` with the keys of spec 125 (`cluster` and `owner` required, `server`, `org`, `operators`, `secretStore`, `systems`), the optional `gateway: {name, namespace}` (default `{name: traefik-gateway, namespace: kube-system}`), the optional `pullSecret: {key, registry, name}` (`key` required, `registry` default `ghcr.io`, `name` default `ghcr-pull`), and an optional list `clusters` of cluster names, each with its own directory in the repo for what is specific to that cluster, when `devbox run render` runs, then each listed cluster gets its own rendered tree for its own Argo CD. Every operator, the secret store, the gateway, the pull secret and every other setting defined once in `cluster.yaml` appears the same in each cluster's tree, unless that cluster's exception file overrides `gateway` or `pullSecret` as it may override the secret store (AC-201.2). These fail with one line naming the problem:
  - any other key, a missing required key, or a value of the wrong type;
  - a `gateway` or `pullSecret` with another sub-key, without `key`, or with a name that is not a lowercase DNS name;
  - a cluster name that is not lowercase DNS-style (at most 40 characters) or is listed twice;
  - a listed cluster without its directory, or a cluster directory whose cluster is not listed.

  `cluster.yaml`, the cluster directories and each cluster's extras directory (in a repo without `clusters`, the repo's one extras directory) are the only files edited by hand. Render never writes, changes or deletes a file in an extras directory, and `devbox run render` with unchanged input changes no file. (replaces AC-227.1)
- **AC-249.2** Given `/cluster:new <name>` with `--gateway <namespace>/<name>` (default `kube-system/traefik-gateway`), `--secret-store <name>` and `--pull-secret <key>` with an optional `--pull-registry <host>` (default `ghcr.io`), when it runs, then it asks no question and the first commit's `cluster.yaml` holds those values. Without `--pull-secret` it declares no pull secret. A `--gateway` value that is not `<namespace>/<name>` with DNS names, or `--pull-secret` without `external-secrets` in `--operators`, fails before any repo is created, naming the flag and the reason.

### Checking

- **AC-249.3** Given a listed system with an environment that runs on cluster `<c>`, when `devbox run check` runs, then it compares the system's gateway with `<c>`'s for every such environment that exposes a component, and the system's secret store with `<c>`'s for every such environment that needs `external-secrets`. The system's gateway and secret store are its `gateway` and `secretStore` keys, or today's defaults when it omits them. The check exits 1 with one line per difference: `ERROR: <system> (<env>): gateway <ns>/<name>, cluster <c> declares <ns>/<name>; set gateway: {name: <name>, namespace: <ns>} in <repo>`, and the same form for `secretStore`. A system's own namespaced `SecretStore` (kind `SecretStore`) is not compared.
- **AC-249.4** Given a cluster that declares `pullSecret` and neither lists `external-secrets` in its operators nor declares it external, when `devbox run check` runs, then it exits 1 with one line naming the cluster, `pullSecret` and `external-secrets`.

### The pull secret reaches every namespace

- **AC-249.5** Given cluster `<c>` that declares `pullSecret: {key, registry, name}`, when Argo CD has synced, then every namespace of every environment that runs on `<c>`, for every listed system, holds a Secret `<name>` of type `kubernetes.io/dockerconfigjson` for `<registry>`, synced from the secret store entry `<key>`. That covers `<system>-<env>` and the namespace of each external component in that environment (`external.envNamespace`, `external.namespace`). A pod in one of these namespaces whose image is private on `<registry>` starts without any hand step. Removing `pullSecret` deletes only the Secrets the platform made, never a running pod. The person stores the credential, a token that grants only `read:packages`, in the secret store under `<key>`. Render, check, bootstrap and doctor never read, print or store its value.
- **AC-249.6** Given a namespace that already holds a Secret named `<name>` that the platform did not make, such as a hand-made `ghcr-pull`, when the pull secret is synced, then that Secret is neither changed nor deleted. The sync status names the namespace and the conflict, and `/platform:doctor` in the cluster repo lists each such namespace with the step to remove the hand-made Secret so that the platform's one takes its place.
- **AC-249.7** Given a cluster repo, when `devbox run cluster-up [<cluster>]` runs, then it creates (or reuses) the local k3d cluster `<cluster>-local` with Argo CD and the Gateway API, gives Argo CD the user's `gh` token for `org`, runs the bootstrap of AC-201.6 against it and prints each registered system's exposed URLs. It creates no pull secret in any namespace by hand. When the cluster declares `pullSecret` and reads the default local secret store, cluster-up writes the user's token (`PULL_TOKEN`, default `gh auth token`) into the store entry `<key>` with the username `org`, so AC-249.5 provides the Secret. This is the only place the platform writes a pull credential, and it never prints it. Without `pullSecret`, it prints one line that private images need `pullSecret` in `cluster.yaml`. `devbox run cluster-down` removes the cluster. (replaces AC-125.15)

### Unchanged, and documented

- **AC-249.8** Given a cluster repo whose `cluster.yaml` declares neither `gateway` nor `pullSecret`, when it takes this release and runs `devbox run render`, then no rendered file changes. A listed system that uses today's default gateway and secret store passes AC-249.3 against the defaults. (guard)
- **AC-249.9** Given the 6.0 release, when it is published, then:
  - the cluster guide describes `gateway` and `pullSecret` with their defaults, the credential (a token with only `read:packages`: today a classic personal access token, later the GitHub App of #1366) and that the person stores it in the cluster's secret store under `<key>` with `username` and `token`, the check lines of AC-249.3 and AC-249.4, and how to replace hand-made pull secrets (AC-249.6);
  - the guide says that runners and cluster-wide services such as ai-ops stay hand-written extras;
  - `docs/CHANGELOG.md` lists the change in the section marked BREAKING.

## Non-goals

- The domain and TLS issuer, Argo CD upgrades and the storage class: issue #268 stays open for them.
- Runners and cluster-wide services such as ai-ops as platform-managed parts: they stay hand-written extras that the platform only deploys.
- Removing `gateway` or `secretStore` from `system.yaml`: they stay, with today's defaults.
- Several pull credentials per cluster, one per registry (A3).
- Deleting or changing a pull secret a person made by hand.
- Changing the allowed-registries policy that `registries` in `system.yaml` feeds.

## Assumptions

- **A1** The keys are `gateway: {name, namespace}` and `pullSecret: {key, registry, name}`, next to the existing `secretStore`. Per cluster they are overridden in the exception file like `secretStore` (other option: one `defaults:` block; affects AC-249.1).
- **A2** A cluster repo without the new keys behaves as if it declared today's defaults (`kube-system/traefik-gateway`, `platform-secrets`, no pull secret) (other option: require the keys in 6.0; affects AC-249.1, AC-249.8).
- **A3** One pull credential per cluster, for one registry, default `ghcr.io` (other option: a list, one per registry; affects AC-249.1, AC-249.5).
- **A4** The store entry `<key>` holds the properties `username` and `token`, from which the `dockerconfigjson` is built (other option: a ready `dockerconfigjson` in the store; affects AC-249.5, AC-249.7).
- **A5** The gateway is compared only for environments that expose a component, and the secret store only for environments that need `external-secrets`, so a system is not failed for a value it never uses (other option: compare every environment; affects AC-249.3).
- **A6** A system that omits `gateway` or `secretStore` is compared with today's defaults. When the cluster declares something else, the error names the key to set in the system repo (other option: an omitted key means "whatever the cluster declares"; affects AC-249.3).
- **A7** A pull secret a person made by hand is never changed, adopted or deleted. The platform reports it and the person removes it (other option: adopt it; affects AC-249.6).
- **A8** `/cluster:new` declares a pull secret only with `--pull-secret`, because it needs `external-secrets` and a store entry (other option: declare `ghcr-pull` by default; affects AC-249.2, AC-249.7).
- **A9** The local `cluster-up` writes the same token it uses today into the local store, so no new credential is introduced locally (other option: require a separate read-only token; affects AC-249.7).
- **A10** A mismatch is a check error, not a warning (affects AC-249.3, AC-249.4) (decided in explore).
- **A11** `cluster.yaml` declares the gateway, the secret store and an optional pull credential. The domain and TLS issuer, Argo CD upgrades and the storage class are not part of this change, and #268 stays open for them (affects AC-249.1) (decided in explore).
- **A12** Runners and cluster-wide services such as ai-ops stay hand-written extras; the platform only deploys them (affects AC-249.9) (decided in explore).
- **A13** This ships with 6.0, together with spec 247 (affects AC-249.9) (decided in explore).
- Decided by the user (2026-12-12, stop of spec-249.1): Correct the two acceptance tests to expect api only where it runs (dev), or change tiny() to run api in all environments? Answer: "Fix the test setup, not the renderer: change the tiny() fixture used by tests/cplat/test_249_namespace_label.py so component api also runs in staging and prod, and keep every assertion of lines 59 and 76 unchanged. Record it as a deferred test approval (cplat spec test-diff --defer tests/cplat/test_249_namespace_label.py --task t2 --reason ...) so the user can confirm or revert it later with 'cplat spec deferred 249'; list it in the PR. Then mark t2 done and continue the build."
- Decided by the user (2026-12-15, stop of spec-249.2): CodeQL red with 3 clear-text-logging alerts on PR 1485 that cplat land cannot see ("no open alert on the PR"); needs the alerts settled by the person or the reader fixed
The platform checkout /Users/eike/Dev/sdlc-foundry-dispatch-main is at 5005061d, 1 commits behind origin/main: fixes merged since are not in this run. Answer: "The alerts are real on the PR (gh api 'repos/ika100/sdlc-foundry/code-scanning/alerts?pr=1485'): #58 py/clear-text-logging-sensitive-data at templates/cluster-gitops/scripts/render.py:987 (the --pull-secret print of pull['key'] etc.) and #57 at scripts/cplat/core.py:253 (the network-retry message printing cmd[:3], reached by a new flow from this PR). #41 at render.py:999 is the same alert that is already open on main (render.py:908), not new. Never dismiss an alert or add a suppression. Restructure the code so no value CodeQL sees as sensitive reaches print: e.g. for --pull-secret print only the fields the caller needs, built from non-sensitive names, or have the caller read them another way; for core.py find which new call passes a secret-named value as one of the first three cmd arguments and stop passing it that way (or print only cmd[0] there). Push, then call cplat component ship land again."
- Decided by the user (2026-12-16, stop of spec-249.3): CodeQL check red on PR #1485 (3 high alerts per check run: render.py 987/999, core.py 253) but cplat land reports "no open alert on the PR" and cannot dismiss or fix; needs a person or a platform fix Answer: "The platform fix #1493 (PR #1496) is now in the dispatcher's checkout: cplat land now lists the PR's CodeQL alerts. Restructure the code for the two new alerts (#58 render.py --pull-secret print, #57 core.py:253 network-retry message reached by a new flow); #41 is already open on main. Never dismiss or suppress. Push and land again."
- Decided by the user (2026-12-17, stop of spec-249.4): CodeQL gate red on PR #1485 (3 alerts: render.py 987/999, core.py 253) while cplat land reports no open alert; land also waited out 10 min instead of stopping at first red check; needs a person to review the alerts or a platform fix Answer: "The 3 CodeQL alerts on PR #1485 are real (py/clear-text-logging-sensitive-data at render.py:987, render.py:999 and core.py:253; #41 at render.py:999 is also open on main). Restructure the code so those values are not logged in clear text (log a redacted or non-sensitive identifier instead); never dismiss an alert or add a suppression. Then run land again; the earlier 'no open alert' reading was a GitHub listing lag."
- Decided by the user (2026-12-18, stop of spec-249.5): Change the --pull-secret output to one JSON line (cluster-up.sh then parses it with sed) so CodeQL stops flagging it, which changes the format AC-249.5 pins? Answer: "Decided by the user on 2026-12-18 (never dismiss or suppress the CodeQL alert): remove the render.py --pull-secret flag; templates/cluster-gitops scripts/cluster-up.sh reads the existing --effective JSON with jq instead (.clusters[] | select(.name==$c) | .pull.entry / .pull.name and .store.provider). AC-249.5's text stays unchanged; amend design.md (lines ~92 and ~177) accordingly. Approved: replace the three AC-249.5-tagged --pull-secret tests in tests/cplat/test_249_render.py (lines ~244-265) with a test that cluster-up.sh gets the entry, Secret name and store provider from --effective. If CodeQL then flags the --effective output, stop and escalate (the fallback, renaming the pullSecret keys, amends AC-249.x and needs the user)."
- Decided by the user (2026-12-18, stop of spec-249.5): Or accept the alert as a false positive (the value is a store entry name, not a credential) and dismiss it in GitHub yourself? Answer: "No. Never dismiss or suppress a code-scanning alert (standing rule of the user); restructure the code as answered in question 1."

## Notes for the architect

- Systems in other namespaces (external components with `envNamespace`) also need the pull secret. The architect decides how the namespaces are selected.
- The cluster repo's render does not read the system repos today; only its check does. AC-249.5 needs the namespaces of every listed system, including external components' namespaces, so the selection must work without reading system repos at render time, for example by a label the system render sets on its namespaces.
- Spec 247 (approved, not built): the cluster repo that `/system:new` creates (AC-247.5) should pass `--pull-secret` with `external-secrets`, or a new local system cannot pull its private images once AC-249.7 stops making the secret by hand. The migration (AC-247.8) should say how hand-made pull secrets are handled (AC-249.6). Neither criterion is edited here.
- AC-023.1 (done) describes the old system-repo local cluster creating a GHCR pull secret. Spec 247 makes the system repo's `cluster-up` a pointer (AC-247.3), so AC-023.1 stops applying in 6.0 through spec 247. It is not superseded here.
- AC-125.4's default secret store (the Kubernetes provider over the local store namespace) is where AC-249.7 writes the local token.
- AC-201.2's "shared settings" now include `gateway` and `pullSecret`.

## Open questions

- ~~Which access may the pull credential grant, and who stores it? (suggested: a token with only `read:packages`, today a classic personal access token or later the GitHub App of #1366; the person stores it in the cluster's secret store under `<key>` with `username` and `token`; the platform never reads, prints or stores the value, except the local `cluster-up` writing the user's own token into the local store as it does today; affects AC-249.5, AC-249.7, AC-249.9)~~ Answered 2026-12-11: read packages only, the person stores it; folded into AC-249.5, AC-249.7 and AC-249.9.

## Changelog

- 2026-12-11 created
- 2026-12-11 priority P1 proposed: P1: normal bug or feature
- 2026-12-11 amended: open question answered (pull credential grants only `read:packages`, the person stores it, the platform never reads, prints or stores it except the local cluster-up); folded into AC-249.5, AC-249.7, AC-249.9
- 2026-12-11 approved
- 2026-12-12 building
- 2026-12-12 answer to the stop of spec-249.1 approved by the user: "Fix the test setup, not the renderer: change the tiny() fixture used by tests/cplat/test_249_namespace_label.py so component api also runs in staging and prod, and keep every assertion of lines 59 and 76 unchanged. Record it as a deferred test approval (cplat spec test-diff --defer tests/cplat/test_249_namespace_label.py --task t2 --reason ...) so the user can confirm or revert it later with 'cplat spec deferred 249'; list it in the PR. Then mark t2 done and continue the build."
- 2026-12-15 done
- 2026-12-15 answer to the stop of spec-249.2 approved by the user: "The alerts are real on the PR (gh api 'repos/ika100/sdlc-foundry/code-scanning/alerts?pr=1485'): #58 py/clear-text-logging-sensitive-data at templates/cluster-gitops/scripts/render.py:987 (the --pull-secret print of pull['key'] etc.) and #57 at scripts/cplat/core.py:253 (the network-retry message printing cmd[:3], reached by a new flow from this PR). #41 at render.py:999 is the same alert that is already open on main (render.py:908), not new. Never dismiss an alert or add a suppression. Restructure the code so no value CodeQL sees as sensitive reaches print: e.g. for --pull-secret print only the fields the caller needs, built from non-sensitive names, or have the caller read them another way; for core.py find which new call passes a secret-named value as one of the first three cmd arguments and stop passing it that way (or print only cmd[0] there). Push, then call cplat component ship land again."
- 2026-12-16 answer to the stop of spec-249.3 approved by the user: "The platform fix #1493 (PR #1496) is now in the dispatcher's checkout: cplat land now lists the PR's CodeQL alerts. Restructure the code for the two new alerts (#58 render.py --pull-secret print, #57 core.py:253 network-retry message reached by a new flow); #41 is already open on main. Never dismiss or suppress. Push and land again."
- 2026-12-17 answer to the stop of spec-249.4 approved by the user: "The 3 CodeQL alerts on PR #1485 are real (py/clear-text-logging-sensitive-data at render.py:987, render.py:999 and core.py:253; #41 at render.py:999 is also open on main). Restructure the code so those values are not logged in clear text (log a redacted or non-sensitive identifier instead); never dismiss an alert or add a suppression. Then run land again; the earlier 'no open alert' reading was a GitHub listing lag."
- 2026-12-18 answer to the stop of spec-249.5 approved by the user: "Decided by the user on 2026-12-18 (never dismiss or suppress the CodeQL alert): remove the render.py --pull-secret flag; templates/cluster-gitops scripts/cluster-up.sh reads the existing --effective JSON with jq instead (.clusters[] | select(.name==$c) | .pull.entry / .pull.name and .store.provider). AC-249.5's text stays unchanged; amend design.md (lines ~92 and ~177) accordingly. Approved: replace the three AC-249.5-tagged --pull-secret tests in tests/cplat/test_249_render.py (lines ~244-265) with a test that cluster-up.sh gets the entry, Secret name and store provider from --effective. If CodeQL then flags the --effective output, stop and escalate (the fallback, renaming the pullSecret keys, amends AC-249.x and needs the user)."
- 2026-12-18 answer to the stop of spec-249.5 approved by the user: "No. Never dismiss or suppress a code-scanning alert (standing rule of the user); restructure the code as answered in question 1."
