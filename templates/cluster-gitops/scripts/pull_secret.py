"""The pull secret of a cluster (spec 249): the manifests that give every system namespace one registry Secret, and the stdlib
reconciler that attaches it to the `default` ServiceAccounts. Standalone: no import of `render.py`; the image comes in as a parameter.

The Secret itself is made by one ClusterExternalSecret over the namespaces the system render labels `managed-by=gitops-app`. The
reconciler never reads or prints a Secret's data and never changes or deletes a Secret it did not make: a hand-made Secret of the same
name marks its namespace as a conflict instead."""
import copy
import re

NAMESPACE = "platform-pull-secret"
SELECT = {"app.kubernetes.io/managed-by": "gitops-app"}   # the label of system namespaces
MARKER = {"app.kubernetes.io/managed-by": "cluster-gitops", "app.kubernetes.io/component": "pull-secret"}   # on the platform's Secret
CONFLICT_LABEL = "cluster-gitops/pull-secret"   # value "conflict"
CONFLICT_ANNOTATION = "cluster-gitops/pull-secret-conflict"
NAME = "pull-secret"

SCRIPT = '''"""Attach the platform's pull secret to the default ServiceAccounts (spec 249). Stdlib only; never reads a Secret's data."""
import json
import os
import ssl
import sys
import urllib.error
import urllib.parse
import urllib.request

SELECT = {"app.kubernetes.io/managed-by": "gitops-app"}
MARKER = {"app.kubernetes.io/managed-by": "cluster-gitops", "app.kubernetes.io/component": "pull-secret"}
CONFLICT_LABEL = "cluster-gitops/pull-secret"
CONFLICT_ANNOTATION = "cluster-gitops/pull-secret-conflict"
WAITING = ("ErrImagePull", "ImagePullBackOff")
METADATA_ONLY = "application/json;as=PartialObjectMetadata;g=meta.k8s.io;v=v1"
METADATA_ONLY_LIST = "application/json;as=PartialObjectMetadataList;g=meta.k8s.io;v=v1"
SA_DIR = "/var/run/secrets/kubernetes.io/serviceaccount"


class Api:
    def __init__(self, base, token, context):
        self.base, self.token, self.context = base, token, context

    def call(self, method, path, body=None, selector=None, content_type="application/json", accept="application/json"):
        url = self.base + path + ("?" + urllib.parse.urlencode({"labelSelector": selector}) if selector else "")
        data = json.dumps(body).encode() if body is not None else None
        request = urllib.request.Request(url, data=data, method=method, headers={
            "Authorization": "Bearer " + self.token, "Accept": accept, "Content-Type": content_type})
        with urllib.request.urlopen(request, context=self.context, timeout=30) as response:
            return json.loads(response.read() or b"{}")

    def accept(self, path, single):
        if "/secrets" not in path:
            return "application/json"
        return METADATA_ONLY if single else METADATA_ONLY_LIST

    def list(self, path, selector=None):
        return self.call("GET", path, selector=selector, accept=self.accept(path, False))

    def get(self, path):
        try:
            return self.call("GET", path, accept=self.accept(path, True))
        except urllib.error.HTTPError as error:
            if error.code == 404:
                return None
            raise

    def patch(self, path, body, merge=True):
        kind = "strategic-merge-patch+json" if merge else "merge-patch+json"
        return self.call("PATCH", path, body, content_type="application/" + kind)

    def delete(self, path):
        return self.call("DELETE", path)


def labels_of(doc):
    return (doc.get("metadata") or {}).get("labels") or {}


def waits_for_image(pod, name, registry):
    if any(s.get("name") == name for s in (pod.get("spec") or {}).get("imagePullSecrets") or []):
        return False
    if not any(o.get("controller") for o in (pod.get("metadata") or {}).get("ownerReferences") or []):
        return False
    images = {c.get("name"): c.get("image") or "" for c in (pod.get("spec") or {}).get("containers") or []}
    for status in (pod.get("status") or {}).get("containerStatuses") or []:
        reason = ((status.get("state") or {}).get("waiting") or {}).get("reason")
        image = images.get(status.get("name")) or status.get("image") or ""
        if reason in WAITING and image.startswith(registry + "/"):
            return True
    return False


def handle(api, ns, name, registry, lines):
    base = "/api/v1/namespaces/" + ns
    ns_doc = api.get(base) or {}
    present = api.get(base + "/secrets/" + name)
    ours = present is not None and all(labels_of(present).get(k) == v for k, v in MARKER.items())
    ns_labels = labels_of(ns_doc)
    ns_notes = (ns_doc.get("metadata") or {}).get("annotations") or {}
    if present is not None and not ours:
        reason = "Secret %s in %s was not made by the platform; delete it so that the platform's Secret takes its place" % (name, ns)
        if ns_labels.get(CONFLICT_LABEL) != "conflict" or ns_notes.get(CONFLICT_ANNOTATION) != reason:
            api.patch(base, {"metadata": {"labels": {CONFLICT_LABEL: "conflict"}, "annotations": {CONFLICT_ANNOTATION: reason}}})
            lines.append("CONFLICT: %s: %s" % (ns, reason))
        return
    if present is None:
        if CONFLICT_LABEL in ns_labels:
            api.patch(base, {"metadata": {"labels": {CONFLICT_LABEL: None}, "annotations": {CONFLICT_ANNOTATION: None}}})
            lines.append("CLEARED: " + ns)
        return
    account = api.get(base + "/serviceaccounts/default") or {}
    attached = list(account.get("imagePullSecrets") or [])
    if not any(s.get("name") == name for s in attached):
        api.patch(base + "/serviceaccounts/default", {"imagePullSecrets": attached + [{"name": name}]})
        lines.append("ATTACHED: " + ns)
    for pod in api.list(base + "/pods")["items"]:
        if waits_for_image(pod, name, registry):
            pod_name = pod["metadata"]["name"]
            api.delete(base + "/pods/" + pod_name)
            lines.append("RECREATED: %s/%s" % (ns, pod_name))


def reconcile(api, name, registry):
    lines = []
    selector = ",".join("%s=%s" % kv for kv in SELECT.items())
    spaces = [n for n in api.list("/api/v1/namespaces", selector)["items"]
              if all(labels_of(n).get(k) == v for k, v in SELECT.items())]
    for space in sorted(spaces, key=lambda n: n["metadata"]["name"]):
        ns = space["metadata"]["name"]
        try:
            handle(api, ns, name, registry, lines)
        except urllib.error.HTTPError as error:
            lines.append("ERROR: %s: %s %s" % (ns, error.code, error.reason))
        except (urllib.error.URLError, OSError, ValueError) as error:
            lines.append("ERROR: %s: %s" % (ns, error))
    return lines


def main():
    with open(SA_DIR + "/token") as handle_:
        token = handle_.read().strip()
    context = ssl.create_default_context(cafile=SA_DIR + "/ca.crt")
    base = "https://%s:%s" % (os.environ.get("KUBERNETES_SERVICE_HOST", "kubernetes.default.svc"),
                              os.environ.get("KUBERNETES_SERVICE_PORT", "443"))
    lines = reconcile(Api(base, token, context), os.environ["NAME"], os.environ["REGISTRY"])
    for line in lines:
        print(line, flush=True)
    return 1 if any(line.startswith("ERROR:") for line in lines) else 0


if __name__ == "__main__":
    sys.exit(main())
'''


KEY_LINE = re.compile(r"^(\s*(?:- )?(?:externalSecretName|secretKey): \S+)$", re.MULTILINE)


def allowlisted(text: str) -> str:
    """The rendered text with the scan's allow comment on the lines whose key name alone looks like a credential to detect-secrets."""
    return KEY_LINE.sub(r"\1  # pragma: allowlist secret", text)


def manifests(pull: dict, store: str, image: str) -> list[dict]:
    """The documents of one cluster's pull secret, in apply order. `pull` = {key, registry, name}; `store` = the ClusterSecretStore name."""
    name, registry, key = pull["name"], pull["registry"], pull["key"]

    def wave(n: int, extra: dict | None = None) -> dict:
        return {"annotations": {"argocd.argoproj.io/sync-wave": str(n), **(extra or {})}}

    def meta(n: int, wave_no: int, namespaced: bool = True, extra: dict | None = None) -> dict:
        return {"name": n, **({"namespace": NAMESPACE} if namespaced else {}), **wave(wave_no, extra)}

    pod_spec = {
        "serviceAccountName": NAME, "restartPolicy": "Never",
        "securityContext": {"runAsNonRoot": True, "runAsUser": 65534, "runAsGroup": 65534, "seccompProfile": {"type": "RuntimeDefault"}},
        "containers": [{
            "name": "reconcile", "image": image, "command": ["python3", "/reconcile/reconcile.py"],
            "env": [{"name": k, "valueFrom": {"configMapKeyRef": {"name": NAME, "key": k}}} for k in ("NAME", "REGISTRY")],
            "securityContext": {"runAsNonRoot": True, "runAsUser": 65534, "allowPrivilegeEscalation": False,
                                "readOnlyRootFilesystem": True, "capabilities": {"drop": ["ALL"]},
                                "seccompProfile": {"type": "RuntimeDefault"}},
            "resources": {"requests": {"cpu": "10m", "memory": "32Mi"}, "limits": {"memory": "64Mi"}},
            "volumeMounts": [{"name": "script", "mountPath": "/reconcile", "readOnly": True}]}],
        "volumes": [{"name": "script", "configMap": {"name": NAME}}]}
    template = {"spec": dict(pod_spec)}
    hook = {"argocd.argoproj.io/hook": "Sync", "argocd.argoproj.io/hook-delete-policy": "BeforeHookCreation,HookSucceeded"}
    return [
        {"apiVersion": "v1", "kind": "Namespace", "metadata": {"name": NAMESPACE, **wave(1)}},
        {"apiVersion": "v1", "kind": "ServiceAccount", "metadata": meta(NAME, 1)},
        {"apiVersion": "rbac.authorization.k8s.io/v1", "kind": "ClusterRole", "metadata": meta(NAME, 1, False), "rules": [
            {"apiGroups": [""], "resources": ["namespaces"], "verbs": ["get", "list", "patch"]},
            {"apiGroups": [""], "resources": ["serviceaccounts"], "verbs": ["get", "patch"]},
            {"apiGroups": [""], "resources": ["secrets"], "verbs": ["get", "list"]},
            {"apiGroups": [""], "resources": ["pods"], "verbs": ["list", "delete"]}]},
        {"apiVersion": "rbac.authorization.k8s.io/v1", "kind": "ClusterRoleBinding", "metadata": meta(NAME, 1, False),
         "roleRef": {"apiGroup": "rbac.authorization.k8s.io", "kind": "ClusterRole", "name": NAME},
         "subjects": [{"kind": "ServiceAccount", "name": NAME, "namespace": NAMESPACE}]},
        {"apiVersion": "v1", "kind": "ConfigMap", "metadata": meta(NAME, 1),
         "data": {"reconcile.py": SCRIPT, "NAME": name, "REGISTRY": registry}},
        {"apiVersion": "batch/v1", "kind": "Job", "metadata": meta("pull-secret-sync", 2, extra=hook),
         "spec": {"backoffLimit": 1, "template": copy.deepcopy(template)}},
        {"apiVersion": "external-secrets.io/v1", "kind": "ClusterExternalSecret",
         "metadata": {"name": NAMESPACE, **wave(3, {"argocd.argoproj.io/sync-options": "SkipDryRunOnMissingResource=true"})},
         "spec": {
             "externalSecretName": name, "refreshTime": "1m",
             "namespaceSelectors": [{"matchLabels": dict(SELECT),
                                     "matchExpressions": [{"key": CONFLICT_LABEL, "operator": "DoesNotExist"}]}],
             "externalSecretSpec": {
                 "refreshInterval": "1h",
                 "secretStoreRef": {"kind": "ClusterSecretStore", "name": store},
                 "target": {"name": name, "creationPolicy": "Owner", "deletionPolicy": "Delete",
                            "template": {"type": "kubernetes.io/dockerconfigjson", "metadata": {"labels": dict(MARKER)},
                                         "data": {".dockerconfigjson": '{"auths":{"%s":{"auth":"{{ printf "%%s:%%s" .username .token | b64enc }}"}}}'
                                                  % registry}}},
                 "data": [{"secretKey": "username", "remoteRef": {"key": key, "property": "username"}},  # pragma: allowlist secret
                          {"secretKey": "token", "remoteRef": {"key": key, "property": "token"}}]}}},  # pragma: allowlist secret
        {"apiVersion": "batch/v1", "kind": "CronJob", "metadata": meta(NAME, 3),
         "spec": {"schedule": "* * * * *", "concurrencyPolicy": "Forbid", "successfulJobsHistoryLimit": 1, "failedJobsHistoryLimit": 1,
                  "jobTemplate": {"spec": {"backoffLimit": 1, "template": copy.deepcopy(template)}}}},
    ]
