"""Unit tests of the pull-secret reconciler script (spec 249, AC-249.5, AC-249.6): it keeps the other pull secrets of a ServiceAccount,
asks the API for one Secret's metadata only and reports an API failure as an error line without stopping."""
import json
import urllib.error

from support_249 import pull_secret_module

GITOPS = {"app.kubernetes.io/managed-by": "gitops-app"}
MARKER = {"app.kubernetes.io/managed-by": "cluster-gitops", "app.kubernetes.io/component": "pull-secret"}


class Api:
    def __init__(self, accounts, fail_secret=False):
        self.accounts, self.fail_secret = accounts, fail_secret
        self.patches, self.paths = [], []

    def list(self, path, selector=None):
        self.paths.append(path)
        if path.endswith("/namespaces"):
            return {"items": [{"metadata": {"name": "a", "labels": GITOPS}}]}
        return {"items": []}

    def get(self, path):
        self.paths.append(path)
        if "/secrets/" in path:
            if self.fail_secret:
                raise urllib.error.HTTPError(path, 403, "Forbidden", {}, None)
            return {"metadata": {"labels": MARKER}}
        if "/serviceaccounts/" in path:
            return {"imagePullSecrets": self.accounts}
        return {"metadata": {"name": "a", "labels": GITOPS, "annotations": {}}}

    def patch(self, path, body, merge=True):
        self.patches.append((path, body))

    def delete(self, path):
        raise AssertionError(path)


def run(api):
    scope: dict = {}
    exec(pull_secret_module().SCRIPT, scope)
    return scope["reconcile"](api, "ghcr-pull", "ghcr.io")


def test_attaching_keeps_the_other_pull_secrets_of_the_account():  # AC-249.5
    api = Api([{"name": "mine"}])
    assert run(api) == ["ATTACHED: a"]
    assert api.patches[0][1] == {"imagePullSecrets": [{"name": "mine"}, {"name": "ghcr-pull"}]}


def test_secret_requests_name_the_secret_and_nothing_asks_for_data():  # AC-249.5
    api = Api([])
    run(api)
    assert [p for p in api.paths if "/secrets" in p] == ["/api/v1/namespaces/a/secrets/ghcr-pull"]
    assert "data" not in json.dumps(api.patches)


def test_an_api_failure_is_one_error_line():  # AC-249.5
    assert run(Api([], fail_secret=True)) == ["ERROR: a: 403 Forbidden"]
