"""Spec 243 (t1): the needs registry `secret_needs`: each name's condition true and false on tmp repos. No GitHub call is made."""
import subprocess

import pytest
import yaml

import doctor_packages
import secret_needs as needs
from model_fixtures import system_doc

GITOPS_ANSWERS = "_src_path: gh:ika100/sdlc-foundry/templates/gitops-app\n"


def git_repo(tmp_path, name="repo"):
    r = tmp_path / name
    r.mkdir(parents=True)
    subprocess.run(["git", "init", "-q", "-b", "main", str(r)], check=True)
    return r


def gitops_repo(tmp_path, *, alerts=True, repos=True):
    r = git_repo(tmp_path)
    (r / "applications" / "shop").mkdir(parents=True)
    (r / "applications" / "shop" / "applicationset.yaml").write_text("kind: ApplicationSet\n")
    (r / ".copier-answers.yml").write_text(GITOPS_ANSWERS)
    addons = {"observability": {"ui": "lgtm"}} if alerts else {}
    svcs = [{"name": "shop-api", "repo": "acme/shop-api"}] if repos else [{"name": "shop-api"}]
    (r / "applications" / "shop" / "system.yaml").write_text(
        yaml.safe_dump(system_doc(svcs, {"addons": addons} if addons else {}, "shop"), sort_keys=False))
    return r


def names(found):
    return [n.name for n in found]


def test_the_registry_lists_the_names_in_order_with_their_kinds():
    assert needs.REPO_NEEDS == ("GITOPS_TOKEN", "PACKAGES_READ_TOKEN", "SERVICE_REPOS_READ_TOKEN", "ALERTS_TOKEN", "SYSTEMS_TOKEN",
                                "CI_RUNNER")
    assert needs.RUN_STORE_NEEDS == ("RETRO_GH_TOKEN", "CLAUDE_CODE_OAUTH_TOKEN", "ANTHROPIC_API_KEY")
    assert needs.kind("CI_RUNNER") == "variable"
    assert all(needs.kind(n) == "secret" for n in (*needs.REPO_NEEDS[:-1], *needs.RUN_STORE_NEEDS))


def test_run_store_needs_are_all_three_secrets_in_order():
    assert [(n.name, n.kind) for n in needs.run_store_needs()] == [
        ("RETRO_GH_TOKEN", "secret"), ("CLAUDE_CODE_OAUTH_TOKEN", "secret"), ("ANTHROPIC_API_KEY", "secret")]


def test_a_plain_repo_needs_nothing(tmp_path):
    assert needs.needed(git_repo(tmp_path), "github.com", "acme/x") == []


def test_gitops_token_needs_a_platform_app_file_with_a_gitops_app(tmp_path):
    r = git_repo(tmp_path)
    assert not needs.is_needed("GITOPS_TOKEN", r, "github.com")
    (r / ".platform-app.yml").write_text("gitops: []\n")
    assert not needs.is_needed("GITOPS_TOKEN", r, "github.com")
    (r / ".platform-app.yml").write_text("gitops:\n  - acme/shop-gitops\n")
    assert needs.is_needed("GITOPS_TOKEN", r, "github.com")


def test_packages_read_token_follows_the_private_package_sources(tmp_path, monkeypatch):
    r = git_repo(tmp_path)
    seen = []

    def sources(repo, owner):
        seen.append(owner)
        return ["wheels of acme/lib (private release assets)"]

    monkeypatch.setattr(doctor_packages, "private_package_sources", sources)
    assert needs.is_needed("PACKAGES_READ_TOKEN", r, "github.com", "acme/shop")
    assert seen == ["acme"]
    monkeypatch.setattr(doctor_packages, "private_package_sources", lambda repo, owner: [])
    assert not needs.is_needed("PACKAGES_READ_TOKEN", r, "github.com", "acme/shop")


def test_gitops_app_needs_the_service_repos_token_and_other_shapes_do_not(tmp_path):
    assert needs.is_needed("SERVICE_REPOS_READ_TOKEN", gitops_repo(tmp_path), "github.com")
    assert not needs.is_needed("SERVICE_REPOS_READ_TOKEN", git_repo(tmp_path, "plain"), "github.com")


def test_alerts_token_needs_polled_alerts_and_a_component_repo(tmp_path):
    assert needs.is_needed("ALERTS_TOKEN", gitops_repo(tmp_path / "a"), "github.com")
    assert not needs.is_needed("ALERTS_TOKEN", gitops_repo(tmp_path / "b", alerts=False), "github.com")
    assert not needs.is_needed("ALERTS_TOKEN", gitops_repo(tmp_path / "c", repos=False), "github.com")
    assert not needs.is_needed("ALERTS_TOKEN", git_repo(tmp_path, "plain"), "github.com")


def test_systems_token_is_needed_by_a_cluster_gitops_repo_only(tmp_path, monkeypatch):
    r = git_repo(tmp_path)
    monkeypatch.setattr(needs, "shape", lambda repo: "cluster-gitops")
    assert needs.is_needed("SYSTEMS_TOKEN", r, "github.com")
    monkeypatch.setattr(needs, "shape", lambda repo: "gitops-app")
    assert not needs.is_needed("SYSTEMS_TOKEN", r, "github.com")


@pytest.mark.parametrize("host, workflows, expected", [
    ("github.com", True, False),
    ("www.github.com", True, False),
    ("ghe.example.com", True, True),
    ("ghe.example.com", False, False),
])
def test_ci_runner_is_needed_off_github_com_with_workflows(tmp_path, host, workflows, expected):
    r = git_repo(tmp_path)
    if workflows:
        (r / ".github" / "workflows").mkdir(parents=True)
    assert needs.is_needed("CI_RUNNER", r, host) is expected


def test_needed_returns_the_needs_in_registry_order_with_kinds(tmp_path):
    r = gitops_repo(tmp_path)
    (r / ".github" / "workflows").mkdir(parents=True)
    (r / ".platform-app.yml").write_text("gitops:\n  - acme/shop-gitops\n")
    found = needs.needed(r, "ghe.example.com", "acme/shop-gitops")
    assert [(n.name, n.kind) for n in found] == [("GITOPS_TOKEN", "secret"), ("SERVICE_REPOS_READ_TOKEN", "secret"),
                                                 ("ALERTS_TOKEN", "secret"), ("CI_RUNNER", "variable")]


def test_an_unknown_name_is_not_needed(tmp_path):
    assert not needs.is_needed("NVD_API_KEY", git_repo(tmp_path), "github.com")


def test_shape_prefers_the_declared_shape_then_detect_shape(tmp_path):
    r = gitops_repo(tmp_path)
    assert needs.shape(r) == "gitops-app"
    (r / ".platform-settings.yml").write_text("shape: platform\n")
    assert needs.shape(r) == "platform"
    assert isinstance(needs.shape(git_repo(tmp_path, "plain")), str)


def test_tokens_workflow_shipped_is_true_for_shapes_with_a_template_workflow():
    assert needs.tokens_workflow_shipped("gitops-app") and needs.tokens_workflow_shipped("service-python")
    assert not needs.tokens_workflow_shipped("library-python")
    assert not needs.tokens_workflow_shipped("")
    assert not needs.tokens_workflow_shipped("no-such-shape")
