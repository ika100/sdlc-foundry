"""#1695: a command that acts on a system's cluster (`resource restore|backup|query`, `system restore`) refuses a current
kube context that runs another system, before it reads or writes anything."""
import types

import pytest

import envcluster
import envwait
import model
from backup_fixtures import bdoc, make_repo
from core import PlatformError


def load(repo):
    return model.load_dir(repo / "applications" / "shop")


def current(monkeypatch, name, apps):
    monkeypatch.setattr(envwait, "system_context", lambda *a, **k: None)
    monkeypatch.setattr(envwait, "kubectl", lambda args, ctx=None, **k: types.SimpleNamespace(returncode=0, stdout=name + "\n", stderr=""))
    monkeypatch.setattr(envwait, "list_apps", lambda ctx: {a: {} for a in apps})


def test_a_current_context_of_another_systems_cluster_is_refused_and_named(tmp_path, monkeypatch):
    repo = make_repo(tmp_path, bdoc())
    current(monkeypatch, "k3d-castline-local", ["castline-root"])
    with pytest.raises(PlatformError) as e:
        envcluster.acting_context(repo, load(repo), "prod", None)
    assert "k3d-castline-local" in str(e.value) and "shop-root" in str(e.value)


def test_a_context_that_runs_the_system_is_used_and_an_explicit_one_is_not_checked(tmp_path, monkeypatch):
    repo = make_repo(tmp_path, bdoc())
    current(monkeypatch, "mine", ["shop-root"])
    assert envcluster.acting_context(repo, load(repo), "prod", None) == "mine"
    monkeypatch.setattr(envwait, "list_apps", lambda ctx: pytest.fail("an explicit --context is not probed"))
    assert envcluster.acting_context(repo, load(repo), "prod", "other") == "other"
