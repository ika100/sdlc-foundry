# Clusters

This page is for people who run several [systems](GLOSSARY.md#system) on one [cluster](GLOSSARY.md#cluster) and want to share what they have in common. A cluster repo owns the operators, External Secrets with the secret store, and the Kyverno engine, and lists the systems that run there.

See [the domain model](DOMAIN-MODEL.md) and [ADR-060](adr/060-a-cluster-repo-owns-shared-services.md).

## Create a cluster repo

1. Run `/cluster:new <name>`. It creates a private repo from the `cluster-gitops` [shape](GLOSSARY.md#shape). If you already know the cluster's properties, pass them: `--server <url>`, `--operators cloudnative-pg,external-secrets` and `--secret-store <name>`. The first commit then holds `cluster.yaml` with them and the rendered operator applications, and step 2 is only for later changes.
2. Edit `cluster.yaml`.
   - List the operators the cluster installs (`operators: [cloudnative-pg, external-secrets]`).
   - Add `nack` if any system on the cluster runs an in-cluster broker (`type: broker`), since NACK creates its streams and consumers.
   - Add `keda` if any [instance](GLOSSARY.md#instance) scales on a queue (`scale.on.consumes` or `scale.on.cache`).
   - Add `metrics-server` only on a cluster that serves no CPU and memory metrics, where `cpu` or `memory` scaling needs it.
   - Add `secretStore` only if you do not want the default `platform-secrets` store.
   - Run `devbox run render` and commit the result under `rendered/`.
3. Let CI read the systems (only needed when one of them is private): run `cplat platform app setup` ([guide](unattended-delivery.md#one-github-app-instead-of-personal-tokens)), then set the variable `PLATFORM_APP_ID` and the secret `PLATFORM_APP_PRIVATE_KEY` in the repo. Alternative: `gh secret set SYSTEMS_TOKEN -R <org>/<name>`, a fine-grained token with Contents: read on the [system repos](GLOSSARY.md#system-repo).
4. Bootstrap once per cluster: `KUBE_CONTEXT=<ctx> REPO_TOKEN=<read-only token> devbox run bootstrap`. Locally, run `devbox run cluster-up`; it prints the `kubectl` and `k9s` commands to look at Argo CD.

## Install a system

1. Run `/cluster:add <owner>/<system-gitops-repo>` in the cluster repo (`--name` when the repo holds several systems). It adds the system to `cluster.yaml`, renders `rendered/systems/<system>.yaml` and opens a pull request.
2. The system repo installs no operators: from 6.0 the cluster repo is their only owner, External Secrets, Kyverno and LGTM included ([ADR-162](adr/162-cluster-repo-owns-operators.md), [upgrades](UPGRADES.md)).
3. Merge the cluster PR. Argo CD syncs the system's `bootstrap/`. The CI check of the cluster repo names any operator the system still needs and any platform release mismatch.

A later change, such as a first backup, can need a new operator. The command then opens or extends a cluster repo pull request and names it. Merge that first, then run `cplat cluster wait` there.

To take a system away, run `/cluster:remove <system>`. Merging deletes nothing: the namespaces `<system>-dev`, `<system>-staging` and `<system>-prod`, the application `<system>-root` and everything it created, and all data stay until a human deletes them.

## Upgrading operators

An operator exists once per cluster, so its version moves once: a system's `/platform:update` moves it with dev's step, and the other [environments](GLOSSARY.md#environment) on that cluster are checked by the smoke tests. In a cluster repo the operator list in `cluster.yaml` owns that move. Keep the cluster repo and its systems on the same platform release.

A cluster repo can install LGTM, the dev observability stack. List `lgtm` in `operators`, or in the exception file of one cluster (`clusters/<name>/cluster.yaml`). An LGTM you run yourself is declared external with `- lgtm: {external: "<x.y.z>"}` (quote the version; it is compared with the pinned image tag). A registered system needs LGTM on the cluster of every environment with `observability: {ui: lgtm}`, and `devbox run check` fails when that cluster neither lists nor declares it.

Warning: anyone who reaches the cluster's Gateway with the Host header `grafana.localhost` reaches Grafana, which takes logins without real credentials. On a shared or public cluster, declare LGTM external instead of listing it.

## Operators and secret stores provided outside the repo

Some clusters already run an operator or a secret store by other means. Declare it as `external` and the render writes nothing for it.

- Shared list: `- cloudnative-pg: {external: "0.29.1"}`.
- Per cluster, in the exception file `clusters/<name>/cluster.yaml`: `operators.cloudnative-pg: {external: "0.29.1"}`.
- Secret store, shared or per cluster: `secretStore: {name: platform-secrets, external: true}`. Do not set `provider` with it. The store needs external-secrets rendered or external.

Quote the version. The render records the state in `rendered/<name>/external.yaml`.

`devbox run check` compares the stated version with the chart version the platform pins for that cluster's release. Equal is silent, a patch difference warns, a minor or major difference fails. The stated version is your word: nothing reads the running cluster.

Bootstrap checks only that the CRD exists. Bootstrap, promotion and `/platform:update` never install, change or remove an external operator or store.

### Switching an operator or store

- A rendered operator becomes external: Argo CD deletes only `operator-<op>` (the render prints an `UNMANAGED:` line). For velero, remove its `resources-finalizer.argocd.argoproj.io` with `kubectl patch` first.
- An external operator becomes rendered: remove the outside installation first (the render prints a `WARNING:` line).
- A rendered store becomes external: Argo CD deletes the rendered store, so create the outside one first.

### Why not hand a k3s HelmChart over

Deleting a k3s `HelmChart` runs `helm uninstall`. That removes the chart's CRDs, and with them every object of those types: for cloudnative-pg every `Cluster` and its data volumes. Keep the operator external instead. The later handover is manual: use `scripts/operator-handover.sh` and the one-owner-per-operator procedure in the ADR. The decision is in [ADR-140](adr/140-cluster-operators-provided-outside-the-repo.md).

## Gateway, secret store and pull secret

The cluster repo declares what the systems on a cluster share: the Gateway their routes attach to, the secret store, and the credential for pulling private images. Each is a shared key in `cluster.yaml`; a cluster's exception file `clusters/<name>/cluster.yaml` may replace it (never remove it).

| Key | Form | Default |
|---|---|---|
| `gateway` | `gateway: {name: traefik-gateway, namespace: kube-system}` | `kube-system/traefik-gateway` |
| `secretStore` | `secretStore: {name: platform-secrets}` | `platform-secrets` |
| `pullSecret` | `pullSecret: {key: ghcr-read, registry: ghcr.io, name: ghcr-pull}` | none; `key` is required, `registry` defaults to `ghcr.io`, `name` to `ghcr-pull` |

The Gateway is a cluster prerequisite outside the repo: the render deploys nothing for it and only records a declared one in `rendered/<name>/external.yaml`. A repo that declares neither `gateway` nor `pullSecret` renders byte for byte as before.

With `pullSecret`, the cluster tree holds one `ClusterExternalSecret` and a small reconciler. They put a `kubernetes.io/dockerconfigjson` Secret named `ghcr-pull` into every namespace a system deploys to (the namespaces labelled `app.kubernetes.io/managed-by: gitops-app`) and attach it to that namespace's `default` ServiceAccount. `pullSecret` needs `external-secrets` on the cluster. Removing the key removes the Secrets again.

### The credential

Use a token with only `read:packages`: today a classic personal access token, later the GitHub App of #1366. You store it once in the cluster's secret store under `<key>`, with the two properties `username` and `token`. The platform never reads, prints or stores it. Only the local `devbox run cluster-up` writes your own token (`PULL_TOKEN`, default `gh auth token`) into the default local store, as the entry `<key>`; with any other store it prints what to store by hand.

### What `devbox run check` says

For each system environment that runs on cluster `<c>`, `check` compares the system's gateway when it exposes a [component](GLOSSARY.md#component), and its secret store when it needs `external-secrets`. A system that omits the keys is compared with the defaults. A system's own namespaced `SecretStore` is not compared. One line per difference, and the check exits 1:

```text
ERROR: <system> (<env>): gateway <ns>/<name>, cluster <c> declares <ns>/<name>; set gateway: {name: <name>, namespace: <ns>} in <repo>
ERROR: <system> (<env>): secretStore <name>, cluster <c> declares <name>; set secretStore: {name: <name>, kind: ClusterSecretStore} in <repo>
```

A cluster that declares `pullSecret` without `external-secrets` in its operators (or declared external) fails before any system is read:

```text
ERROR: cluster.yaml: pullSecret needs external-secrets on cluster <c>: list it in operators (or as {external: "<x.y.z>"})
```

### Replace a hand-made pull secret

The platform never adopts a Secret it did not make. Take a namespace that already holds a hand-made Secret `ghcr-pull` (or your `name`). The reconciler leaves it untouched and labels the namespace `cluster-gitops/pull-secret=conflict`. `/platform:doctor` shows one WARN row per such namespace, `pull secret <ns>`, with the fix. Replace it like this:

1. Run `/platform:doctor` and note the namespaces.
2. Delete the hand-made Secret: `kubectl -n <ns> delete secret ghcr-pull`. Running pods keep running; they already hold the image.
3. Wait about two minutes. The platform's Secret takes its place and the conflict label goes away; doctor then shows the OK row `pull secret`.

### Runners and cluster-wide services

Runners and cluster-wide services such as ai-ops stay hand-written [extras](#extras); the platform only deploys them.

## Extras

An extra is an Argo CD `Application` you write by hand and the cluster repo syncs to one cluster, for example the Actions Runner Controller or an LGTM stack you run yourself. The render never generates or changes one. The generated tree is `rendered/` and holds no hand-written file.

### Where extras live

| Repo | Hand-edited extras directory | Rendered copy |
|---|---|---|
| without `clusters` | `extras/` | `rendered/extras/<file>` |
| with `clusters` | `clusters/<name>/extras/` | `rendered/<name>/extras/<file>` |

Put one `.yaml` or `.yml` file per application directly in the directory, or several documents in one file. `devbox run render` copies each file byte for byte. It also adds `platform-extras`, a root application that syncs the copies with prune and self-heal and carries no finalizer. A cluster that already runs gets the root from git without a new bootstrap, because `platform-operators` syncs it. Once a cluster has the root, it keeps it, so removing the last extra still prunes that extra.

A subfolder of the extras directory is not copied. An extra that needs manifests or chart values points at their hand-edited path, for example `clusters/<name>/extras/runner-values`. Render only checks that the YAML there is valid.

`devbox run render` and `devbox run check` print `EXTRAS: <cluster>: <name>, <name>` for each cluster (`none` where it has none), and `/platform:doctor` shows each extra's sync and health.

### What fails the render

Every problem is one `ERROR:` line naming the cluster, the file and the reason. Nothing is written until all are fixed. `devbox run check` reports the same lines. These fail:

- a file that is not valid YAML, in the directory or in a subfolder;
- a file directly in the directory that is not `.yaml` or `.yml`, or a document that is not an Argo CD `Application`;
- an Application with no name, in a namespace other than `argocd`, or whose name another extra already uses (a duplicate);
- a name the render writes itself: `platform-operators`, `platform-systems`, `platform-extras`, `operator-<op>` and `system-<s>`;
- a `resources-finalizer.argocd.argoproj.io` finalizer, so that removing an extra deletes no workload;
- a `Secret` with `data` or `stringData`, anywhere in extras. Secrets come only through an `ExternalSecret` from the cluster's secret store;
- a top-level `extras/` in a repo with `clusters`. Each cluster keeps its own.

An extra may take charts and manifests from any source the cluster's Argo CD reaches without new credentials, for example a public Helm or OCI registry. It may use the project `default` or any project that exists. Whoever can merge to the cluster repo already controls the cluster. Give each extra a `syncPolicy.retry`, so that it recovers when a dependency starts later.

Until a 5.x system with `property_operators: install` has [migrated](#moving-an-existing-cluster), it renders its own LGTM, and an LGTM extra on the same cluster, or beside the listed `lgtm` operator, needs other names and other namespaces.

To replace an LGTM extra with the listed operator, know that an extra named `operator-lgtm` is refused once `lgtm` is listed. An extra that uses the names `lgtm` or `grafana`, or the namespace `observability`, fights the listed stack. Remove the extra (its objects stay, and render prints an `UNMANAGED:` line), delete them by hand, then list `lgtm`, render and merge. To adopt the running stack instead, list `lgtm` with the same names.

### Adopt a running application

Do the steps in this order. Remove the finalizer first and let the old owner go second, so that no step can cascade into a delete of the workloads.

1. In the old owner's repo, remove the `resources-finalizer.argocd.argoproj.io*` entry from the Application and add the annotation `argocd.argoproj.io/sync-options: Prune=false`. Merge, wait for the sync, and check that `kubectl -n argocd get application <name> -o jsonpath='{.metadata.finalizers}'` prints nothing. For an Application you applied by hand, run `kubectl patch` to remove the finalizer.
2. Take it out of the old owner's repo: delete the document and merge. The Application stays in the cluster, unmanaged.
3. Put the same document, without the finalizer and without the `Prune=false` annotation, into the cluster's extras with the same name and namespace. Run `devbox run render` and merge.
4. Check with `/platform:doctor`: the extra is `Synced, Healthy` and has no second manager.

With the finalizer gone, deleting the Application object never deletes what it created. With `Prune=false`, the old owner's own sync prunes nothing before it lets go. Pods, claims and namespaces keep running, so nothing is reinstalled or restarted.

### Remove an extra

Merging a PR that removes an extra's document deletes only the `Application` object, as removing a system does. Everything it created stays in the cluster. `devbox run render` prints `UNMANAGED: <cluster> <application>: its resources stay in the cluster; delete them by hand` once. To delete what stays, run `kubectl delete` on the namespaces and objects it created.

### Promotion and extras

`/cluster:promote` does not carry extras. It moves only the platform release, the operators and the systems, and it changes none of a cluster's extras. To upgrade an extra, edit the extras of the first cluster, merge, and prove it there. Then edit the next cluster's extras in its own PR.

### The move to `rendered/`

An earlier release wrote the generated tree to `cluster/`. `/platform:update` moves it from `cluster/` to `rendered/` in its one commit and names the move in one line. After you merge it, run `KUBE_CONTEXT=<ctx> REPO_TOKEN=<read-only token> devbox run bootstrap <name>` once for each bootstrapped cluster. Until then its roots point at the removed path, and Argo CD syncs nothing and prunes nothing. The child applications keep their names, so nothing is reinstalled.

## Moving an existing cluster

A 5.x system repo that installs its own operators ([ADR-058](adr/058-pinned-versions-and-platform-installed-operators.md)) moves to a cluster repo with `/platform:update --migrate` ([ADR-162](adr/162-cluster-repo-owns-operators.md)). Without `--migrate` the update refuses such a repo, and `/platform:fleet update` skips it and opens no PR.

1. Preview with `/platform:update --migrate --dry-run`. It names the cluster repo it uses (the one that lists the system, the only one of the organization, or a new `<org>-cluster`; pass `--cluster <name>` to choose), reads the system's `operators/apps` and shows each step.
2. Run `/platform:update --migrate`. It opens one PR in the cluster repo that lists the operators the system installed, with their versions checked against the pins of the 6.0 release, and stops. Merge it, then bootstrap the cluster repo once (`devbox run bootstrap`). The applications `platform-operators` and `operator-cloudnative-pg` (and any other `operator-<op>`) are taken over under the same names; nothing is reinstalled.
3. Run `/platform:update --migrate` again. It opens the system's PR: the 6.0 update and the removal of `operators/` and of the 5.x keys (`operators: owner`, `property_operators`, `resource_metrics`). A proof runs first: the 6.0 renderer must give the same `applications/` and `bootstrap/` before and after the move. A difference the move causes stops the migration. Files that differ from your 5.x render only because the templates changed since then do not stop it; the system's PR lists them.
4. The same run opens the PR that registers the system in the cluster repo, as `/cluster:add` does. Merge the system's PR, then the cluster's.
5. Check with `/platform:doctor`.

No CloudNativePG cluster restarts and no data is lost: the cluster repo renders the same application, with the same chart, release and namespace, so Argo CD sees no change to apply. None of these applications has a finalizer, so replacing their owner deletes nothing either. A repo that holds several systems must be split first.

## Several clusters

One cluster repo can manage several clusters, for example a local one for dev and staging and a home one for prod. Adding a second cluster, assigning environments, promoting an upgrade and moving an environment are in [Several clusters](several-clusters.md).

## Splitting a repo with several systems

From 6.0 a system repo holds one system ([ADR-160](adr/160-every-component-belongs-to-one-system.md)). A 5.x repo with several `applications/*/system.yaml` files is refused by `devbox run render`, `devbox run check`, every `/system:*`, `/component:*`, `/resource:*` and `/instance:*` command, and `/platform:update` (also `--migrate` and `--dry-run`). Nothing is changed, and `/platform:update` prints these steps with the names filled in, one block per system that moves out.

The system that stays is the one whose name the repo carries (`<system>-gitops`), else the first by name. Each of the others moves to its own repo `<owner>/<system>-gitops`. Do these steps in order for each system that moves:

1. Create `<owner>/<system>-gitops` and copy `applications/<system>/` into it.
2. Run `devbox run render` there and compare its `applications/<system>/` tree with that system's tree in the old repo. The two must match.
3. In the cluster repo, point the entry to the new repo with `/cluster:remove <system>` and then `/cluster:add <owner>/<system>-gitops`. The application names stay the same.
4. Run `/component:add <component> --system <owner>/<system>-gitops` for each component of that system.
5. Only after the cluster's `system-<system>` application is synced from the new repo, remove `applications/<system>/` from the old repo.

Do not do step 5 earlier. While the old repo still serves the application, nothing changes. If you remove the directory before the cluster reads the new repo, Argo CD prunes that system's workloads.
