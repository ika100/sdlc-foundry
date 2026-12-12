"""Spec 249 acceptance tests, `templates/cluster-gitops/scripts/pull_secret.py`: the manifests of the pull secret (AC-249.5) and the
reconciler that attaches it to the `default` ServiceAccounts, recreates pods that wait for an image and marks hand-made Secrets as
conflicts without ever touching them (AC-249.5, AC-249.6).

Contract: design.md section 3. The reconciler `SCRIPT` is stdlib Python; the tests `exec` it and drive `reconcile(api, name, registry)`
with a fake `api` that offers `list`, `get`, `patch` and `delete` (the contract's four calls). The paths follow the Kubernetes API
(`/api/v1/namespaces/<ns>/serviceaccounts/default`, `.../pods`, `.../pods/<pod>`, `.../secrets/<name>`); no cluster is needed."""
import json
import urllib.error

import pytest

from support_249 import pull_secret_module

PULL = {"key": "ghcr-read", "registry": "ghcr.io", "name": "ghcr-pull"}
IMAGE = "python:3.13-test@sha256:" + "a" * 64
GITOPS = {"app.kubernetes.io/managed-by": "gitops-app"}
MARKER = {"app.kubernetes.io/managed-by": "cluster-gitops", "app.kubernetes.io/component": "pull-secret"}
SECRET_DATA = "c2VjcmV0LWRhdGEtbmV2ZXItcmVhZA=="
REASON = "Secret ghcr-pull in {ns} was not made by the platform; delete it so that the platform's Secret takes its place"


def manifests(**over):
    return pull_secret_module().manifests({**PULL, **over}, "platform-secrets", IMAGE)


def by_kind(docs):
    return {d["kind"]: d for d in docs}


def pod_spec(doc):
    spec = doc["spec"]
    return (spec["jobTemplate"]["spec"] if doc["kind"] == "CronJob" else spec)["template"]["spec"]


# ---------------- AC-249.5: the manifests ----------------

def test_ac_249_5_the_manifests_come_in_order_with_their_sync_waves():  # AC-249.5
    docs = manifests()
    assert [d["kind"] for d in docs] == ["Namespace", "ServiceAccount", "ClusterRole", "ClusterRoleBinding", "ConfigMap", "Job",
                                         "ClusterExternalSecret", "CronJob"]
    assert [d["metadata"]["annotations"]["argocd.argoproj.io/sync-wave"] for d in docs] == ["1", "1", "1", "1", "1", "2", "3", "3"]
    assert docs[0]["metadata"]["name"] == "platform-pull-secret"
    assert {d["metadata"]["name"] for d in docs[1:5]} == {"pull-secret"}


def test_ac_249_5_the_cluster_external_secret_is_the_contracts_document():  # AC-249.5
    ces = by_kind(manifests())["ClusterExternalSecret"]
    assert ces["apiVersion"] == "external-secrets.io/v1" and ces["metadata"]["name"] == "platform-pull-secret"
    assert ces["metadata"]["annotations"]["argocd.argoproj.io/sync-options"] == "SkipDryRunOnMissingResource=true"
    assert ces["spec"] == {
        "externalSecretName": "ghcr-pull", "refreshTime": "1m",
        "namespaceSelectors": [{"matchLabels": GITOPS,
                                "matchExpressions": [{"key": "cluster-gitops/pull-secret", "operator": "DoesNotExist"}]}],
        "externalSecretSpec": {
            "refreshInterval": "1h",
            "secretStoreRef": {"kind": "ClusterSecretStore", "name": "platform-secrets"},
            "target": {"name": "ghcr-pull", "creationPolicy": "Owner", "deletionPolicy": "Delete",
                       "template": {"type": "kubernetes.io/dockerconfigjson", "metadata": {"labels": MARKER},
                                    "data": {".dockerconfigjson": '{"auths":{"ghcr.io":{"auth":"{{ printf "%s:%s" .username .token | b64enc }}"}}}'}}},
            "data": [{"secretKey": "username", "remoteRef": {"key": "ghcr-read", "property": "username"}},
                     {"secretKey": "token", "remoteRef": {"key": "ghcr-read", "property": "token"}}]}}


def test_ac_249_5_the_cluster_role_grants_exactly_what_the_reconciler_needs():  # AC-249.5
    role = by_kind(manifests())["ClusterRole"]
    granted = {(g, res, verb) for r in role["rules"] for g in r["apiGroups"] for res in r["resources"] for verb in r["verbs"]}
    want = {("", "namespaces", v) for v in ("get", "list", "patch")} | {("", "serviceaccounts", v) for v in ("get", "patch")} | \
           {("", "secrets", v) for v in ("get", "list")} | {("", "pods", v) for v in ("list", "delete")}
    assert granted == want


def test_ac_249_5_the_sync_hook_job_and_the_cron_job_share_one_pod_spec():  # AC-249.5
    docs = by_kind(manifests())
    job, cron = docs["Job"], docs["CronJob"]
    assert job["metadata"]["annotations"]["argocd.argoproj.io/hook"] == "Sync"
    assert job["metadata"]["annotations"]["argocd.argoproj.io/hook-delete-policy"] == "BeforeHookCreation,HookSucceeded"
    assert job["spec"]["backoffLimit"] == 1
    assert cron["spec"]["schedule"] == "* * * * *" and cron["spec"]["concurrencyPolicy"] == "Forbid"
    assert cron["spec"]["successfulJobsHistoryLimit"] == 1 and cron["spec"]["failedJobsHistoryLimit"] == 1
    assert pod_spec(job) == pod_spec(cron)
    pod = pod_spec(job)
    assert pod["serviceAccountName"] == "pull-secret" and pod["restartPolicy"] == "Never"
    (container,) = pod["containers"]
    assert container["name"] == "reconcile" and container["image"] == IMAGE and container["command"] == ["python3", "/reconcile/reconcile.py"]
    assert {"cpu": "10m", "memory": "32Mi"} == container["resources"]["requests"] and container["resources"]["limits"] == {"memory": "64Mi"}


def test_ac_249_5_the_pod_runs_non_root_read_only_without_capabilities():  # AC-249.5
    pod = pod_spec(by_kind(manifests())["Job"])
    (container,) = pod["containers"]
    sc, psc = container["securityContext"], pod.get("securityContext", {})
    assert sc.get("runAsNonRoot") or psc.get("runAsNonRoot")
    assert 65534 in (sc.get("runAsUser"), psc.get("runAsUser"))
    assert sc["readOnlyRootFilesystem"] is True and sc["capabilities"] == {"drop": ["ALL"]}
    assert (sc.get("seccompProfile") or psc.get("seccompProfile")) == {"type": "RuntimeDefault"}
    assert pod.get("automountServiceAccountToken") is not False, "the reconciler needs its ServiceAccount token"
    mounts = {m["mountPath"]: m for m in container["volumeMounts"]}
    assert mounts["/reconcile"].get("readOnly") is True


def test_ac_249_5_the_config_map_holds_the_script_the_name_and_the_registry():  # AC-249.5
    module = pull_secret_module()
    data = by_kind(module.manifests({**PULL, "registry": "registry.example.com", "name": "pull"}, "s", IMAGE))["ConfigMap"]["data"]
    assert data == {"reconcile.py": module.SCRIPT, "NAME": "pull", "REGISTRY": "registry.example.com"}


def test_ac_249_5_the_constants_are_the_contracts():  # AC-249.5
    m = pull_secret_module()
    assert m.NAMESPACE == "platform-pull-secret" and m.SELECT == GITOPS and m.MARKER == MARKER
    assert m.CONFLICT_LABEL == "cluster-gitops/pull-secret" and m.CONFLICT_ANNOTATION == "cluster-gitops/pull-secret-conflict"


def test_ac_249_5_the_manifests_dump_and_load_as_yaml_without_a_credential_value():  # AC-249.5
    import yaml
    text = yaml.safe_dump_all(manifests())
    loaded = list(yaml.safe_load_all(text))
    assert len(loaded) == 8
    assert "password" not in json.dumps(by_kind(loaded)["ClusterExternalSecret"])


# ---------------- the reconciler, driven with a fake API ----------------

class Items(list):
    """What `api.list` returns: the items, which also answer `["items"]` as a decoded List document does."""

    def __getitem__(self, key):
        return self if key == "items" else super().__getitem__(key)


class Api:
    def __init__(self, namespaces, secrets=None, accounts=None, pods=None, fail=None):
        self.namespaces = {n["metadata"]["name"]: n for n in namespaces}
        self.secrets = secrets or {}          # ns -> {"labels": {...}} (metadata only, the data is never offered)
        self.accounts = accounts or {}        # ns -> list of imagePullSecrets entries
        self.pods = pods or {}                # ns -> list of pod documents
        self.fail = fail or {}                # ns -> status
        self.patches: list[tuple] = []
        self.deleted: list[str] = []
        self.paths: list[str] = []

    def ns_of(self, path):
        parts = path.strip("/").split("/")
        return parts[parts.index("namespaces") + 1] if "namespaces" in parts and parts.index("namespaces") + 1 < len(parts) else None

    def check(self, path):
        self.paths.append(path)
        ns = self.ns_of(path)
        if ns in self.fail:
            raise urllib.error.HTTPError(path, self.fail[ns], "Internal Server Error", {}, None)

    def list(self, path, selector=None):
        self.check(path)
        parts = path.strip("/").split("/")
        if parts[-1] == "namespaces":
            return Items(self.namespaces[n] for n in sorted(self.namespaces, reverse=True))
        if parts[-1] == "pods":
            return Items(self.pods.get(self.ns_of(path), []))
        return Items()

    def get(self, path):
        self.check(path)
        parts = path.strip("/").split("/")
        ns = self.ns_of(path)
        if parts[-2] == "secrets":
            found = self.secrets.get(ns)
            if found is None:
                return None
            return {"metadata": {"name": parts[-1], "namespace": ns, "labels": found.get("labels", {})}, "data": {".dockerconfigjson": SECRET_DATA}}
        if parts[-2] == "serviceaccounts":
            return {"metadata": {"name": "default", "namespace": ns}, "imagePullSecrets": list(self.accounts.get(ns, []))}
        return self.namespaces.get(parts[-1])

    def patch(self, path, body, merge=True):
        self.check(path)
        self.patches.append((path, body, merge))

    def delete(self, path):
        self.check(path)
        self.deleted.append(path)


def namespace(name, labels=None, annotations=None):
    return {"metadata": {"name": name, "labels": {**GITOPS, **(labels or {})}, "annotations": annotations or {}}}


def plain_namespace(name):
    return {"metadata": {"name": name, "labels": {}, "annotations": {}}}


def waiting(name, reason="ImagePullBackOff", image="ghcr.io/acme/api:1", pull_secrets=(), owner=True):
    return {"metadata": {"name": name, "ownerReferences": [{"kind": "ReplicaSet", "name": "rs", "controller": True}] if owner else []},
            "spec": {"containers": [{"name": "api", "image": image}], "imagePullSecrets": [{"name": n} for n in pull_secrets]},
            "status": {"containerStatuses": [{"name": "api", "image": image, "state": {"waiting": {"reason": reason}}}]}}


def drive(api, name="ghcr-pull", registry="ghcr.io"):
    scope: dict = {}
    exec(pull_secret_module().SCRIPT, scope)
    return scope["reconcile"](api, name, registry)


def touches(api, ns):
    return [p for p in api.patches if f"/namespaces/{ns}" in p[0]] + [d for d in api.deleted if f"/namespaces/{ns}/" in d]


def test_ac_249_6_a_hand_made_secret_is_marked_as_a_conflict_and_never_changed():  # AC-249.6
    api = Api([namespace("todo-staging")], secrets={"todo-staging": {"labels": {}}})
    lines = drive(api)
    assert lines == ["CONFLICT: todo-staging: " + REASON.format(ns="todo-staging")]
    (path, body, _), = api.patches
    assert path.rstrip("/").endswith("/namespaces/todo-staging")
    assert body["metadata"]["labels"] == {"cluster-gitops/pull-secret": "conflict"}
    assert body["metadata"]["annotations"] == {"cluster-gitops/pull-secret-conflict": REASON.format(ns="todo-staging")}
    assert not api.deleted and all("/secrets/" not in p[0] for p in api.patches), "the hand-made Secret is never changed or deleted"


def test_ac_249_6_a_marked_namespace_is_not_attached_nor_has_a_pod_deleted():  # AC-249.6
    api = Api([namespace("todo-staging")], secrets={"todo-staging": {"labels": {}}}, pods={"todo-staging": [waiting("api-1")]})
    drive(api)
    assert not api.deleted
    assert all("serviceaccounts" not in p[0] for p in api.patches)


def test_ac_249_6_a_namespace_that_is_already_marked_is_not_patched_again():  # AC-249.6
    marked = namespace("todo-staging", {"cluster-gitops/pull-secret": "conflict"},
                       {"cluster-gitops/pull-secret-conflict": REASON.format(ns="todo-staging")})
    api = Api([marked], secrets={"todo-staging": {"labels": {}}})
    drive(api)
    assert not api.patches


def test_ac_249_6_the_mark_is_removed_when_the_hand_made_secret_is_gone():  # AC-249.6
    marked = namespace("todo-staging", {"cluster-gitops/pull-secret": "conflict"}, {"cluster-gitops/pull-secret-conflict": "x"})
    api = Api([marked])
    assert drive(api) == ["CLEARED: todo-staging"]
    (path, body, _), = api.patches
    assert path.rstrip("/").endswith("/namespaces/todo-staging")
    assert body["metadata"]["labels"] == {"cluster-gitops/pull-secret": None}
    assert body["metadata"]["annotations"] == {"cluster-gitops/pull-secret-conflict": None}


def test_ac_249_5_the_platforms_secret_is_attached_to_the_default_service_account():  # AC-249.5
    api = Api([namespace("todo-dev")], secrets={"todo-dev": {"labels": MARKER}})
    assert drive(api) == ["ATTACHED: todo-dev"]
    (path, body, _), = api.patches
    assert path.rstrip("/").endswith("/namespaces/todo-dev/serviceaccounts/default")
    assert {"name": "ghcr-pull"} in body["imagePullSecrets"]


def test_ac_249_5_an_attached_secret_is_left_alone_on_the_next_run():  # AC-249.5
    api = Api([namespace("todo-dev")], secrets={"todo-dev": {"labels": MARKER}}, accounts={"todo-dev": [{"name": "ghcr-pull"}]})
    assert drive(api) == [] and not api.patches


def test_ac_249_5_a_namespace_without_the_secret_yet_is_left_alone():  # AC-249.5
    api = Api([namespace("todo-dev")], pods={"todo-dev": [waiting("api-1")]})
    assert drive(api) == [] and not api.patches and not api.deleted


def test_ac_249_5_only_system_namespaces_are_touched():  # AC-249.5
    api = Api([plain_namespace("kube-system"), namespace("todo-dev")], secrets={"kube-system": {"labels": {}}, "todo-dev": {"labels": MARKER}})
    assert drive(api) == ["ATTACHED: todo-dev"]
    assert not touches(api, "kube-system")


def test_ac_249_5_a_pod_waiting_for_a_private_image_without_the_secret_is_deleted_for_its_controller_to_recreate():  # AC-249.5
    for reason in ("ErrImagePull", "ImagePullBackOff"):
        api = Api([namespace("todo-dev")], secrets={"todo-dev": {"labels": MARKER}}, accounts={"todo-dev": [{"name": "ghcr-pull"}]},
                  pods={"todo-dev": [waiting("api-1", reason)]})
        assert drive(api) == ["RECREATED: todo-dev/api-1"], reason
        assert [d.rstrip("/").rsplit("/namespaces/", 1)[1] for d in api.deleted] == ["todo-dev/pods/api-1"]


@pytest.mark.parametrize("pod", [
    waiting("a", "CrashLoopBackOff"),
    waiting("b", image="docker.io/library/nginx:1"),
    waiting("c", pull_secrets=("ghcr-pull",)),
    waiting("d", owner=False),
], ids=["other-reason", "other-registry", "has-the-secret", "no-controller"])
def test_ac_249_5_other_pods_are_never_deleted(pod):  # AC-249.5
    api = Api([namespace("todo-dev")], secrets={"todo-dev": {"labels": MARKER}}, accounts={"todo-dev": [{"name": "ghcr-pull"}]},
              pods={"todo-dev": [pod]})
    assert drive(api) == [] and not api.deleted


def test_ac_249_5_the_namespaces_are_handled_in_name_order():  # AC-249.5
    api = Api([namespace("b-ns"), namespace("a-ns")], secrets={"a-ns": {"labels": MARKER}, "b-ns": {"labels": MARKER}})
    assert drive(api) == ["ATTACHED: a-ns", "ATTACHED: b-ns"]


def test_ac_249_5_an_api_error_in_one_namespace_is_one_line_and_the_run_goes_on():  # AC-249.5
    api = Api([namespace("a-ns"), namespace("b-ns")], secrets={"a-ns": {"labels": MARKER}, "b-ns": {"labels": MARKER}}, fail={"a-ns": 500})
    lines = drive(api)
    assert lines == ["ERROR: a-ns: 500 Internal Server Error", "ATTACHED: b-ns"]


def test_ac_249_5_secrets_are_requested_as_metadata_only():  # AC-249.5
    script = pull_secret_module().SCRIPT
    assert "application/json;as=PartialObjectMetadataList;g=meta.k8s.io;v=v1" in script, "the Accept header of a metadata-only read"
    api = Api([namespace("todo-dev")], secrets={"todo-dev": {"labels": MARKER}})
    drive(api)
    secret_paths = [p for p in api.paths if "/secrets" in p]
    assert secret_paths and all(p.rstrip("/").endswith(("/secrets/ghcr-pull", "/secrets")) for p in secret_paths)


def test_ac_249_5_the_script_prints_and_patches_no_secret_data():  # AC-249.5
    api = Api([namespace("todo-staging"), namespace("todo-dev")],
              secrets={"todo-staging": {"labels": {}}, "todo-dev": {"labels": MARKER}}, pods={"todo-dev": [waiting("api-1")]})
    lines = drive(api)
    everything = json.dumps([lines, api.patches, api.deleted])
    assert SECRET_DATA not in everything and "dockerconfigjson" not in everything
