"""Spec 249 acceptance tests, `/cluster:new` (`cplat cluster new`): `--gateway`, `--pull-secret` and `--pull-registry` (AC-249.2).

Contract: design.md section 6. The Copier run is the real template; `gh` is a PATH stub, so no repository is created anywhere."""
import pytest
import yaml

import cplat
import newsvc
from cluster_fixtures import ORG, git, stubs

ESO = ["--operators", "external-secrets"]


def run(*argv, capsys):
    try:
        rc = cplat.main(["cluster", *map(str, argv)])
    except SystemExit as e:
        rc = e.code if isinstance(e.code, int) else 1
    cap = capsys.readouterr()
    return rc, cap.out, cap.err


COPIER_CALLS: list[list[str]] = []


def new(tmp_path, monkeypatch, capsys, *args):
    s = stubs(tmp_path, monkeypatch)
    (tmp_path / "out").mkdir(exist_ok=True)
    COPIER_CALLS.clear()
    real = newsvc.render  # copier runs through newsvc.render, which times its steps (#1507)

    def spy(cmd, *a, **k):
        if "copy" in cmd:
            COPIER_CALLS.append(list(cmd))
        return real(cmd, *a, **k)
    monkeypatch.setattr(newsvc, "render", spy)
    rc, out, err = run("new", "demo", "--org", ORG, "--dir", tmp_path / "out", "--skip-tasks", *args, capsys=capsys)
    return s, rc, out, err


def cluster_yaml(tmp_path) -> dict:
    """cluster.yaml as the repo's first commit holds it."""
    repo = tmp_path / "out" / "demo"
    first = git(repo, "rev-list", "--max-parents=0", "HEAD").split()[0]
    return yaml.safe_load(git(repo, "show", f"{first}:cluster.yaml"))


def test_ac_249_2_the_flags_land_in_the_first_commits_cluster_yaml_and_nothing_is_asked(tmp_path, monkeypatch, capsys):  # AC-249.2
    _, rc, out, err = new(tmp_path, monkeypatch, capsys, *ESO, "--gateway", "infra/edge-gw", "--secret-store", "vault-store",
                          "--pull-secret", "ghcr-read", "--pull-registry", "registry.example.com")
    assert rc == 0, out + err
    assert len(COPIER_CALLS) == 1 and "--defaults" in COPIER_CALLS[0], "copier runs without questions"
    answers = [a for a in COPIER_CALLS[0] if "=" in a]
    assert any(a.endswith("gateway=infra/edge-gw") for a in answers) and any(a.endswith("pull_secret=ghcr-read") for a in answers)
    doc = cluster_yaml(tmp_path)
    assert doc.get("gateway") == {"name": "edge-gw", "namespace": "infra"}
    assert doc.get("secretStore") == {"name": "vault-store"}
    assert doc.get("pullSecret") == {"key": "ghcr-read", "registry": "registry.example.com"}


def test_ac_249_2_the_registry_defaults_to_ghcr_and_the_secret_name_is_left_to_its_default(tmp_path, monkeypatch, capsys):  # AC-249.2
    _, rc, out, err = new(tmp_path, monkeypatch, capsys, *ESO, "--pull-secret", "ghcr-read")
    assert rc == 0, out + err
    pull = cluster_yaml(tmp_path).get("pullSecret")
    assert pull == {"key": "ghcr-read", "registry": "ghcr.io"}, "no name key: the default ghcr-pull applies"


def test_ac_249_2_without_flags_the_gateway_is_todays_default_and_no_pull_secret_is_declared(tmp_path, monkeypatch, capsys):  # AC-249.2
    _, rc, out, err = new(tmp_path, monkeypatch, capsys)
    assert rc == 0, out + err
    doc = cluster_yaml(tmp_path)
    assert doc.get("gateway") == {"name": "traefik-gateway", "namespace": "kube-system"}
    assert "pullSecret" not in doc


@pytest.mark.parametrize("args, message", [
    (["--gateway", "edge-gw"], "--gateway 'edge-gw' must be <namespace>/<name> with lowercase DNS names"),
    (["--gateway", "Infra/edge-gw"], "--gateway 'Infra/edge-gw' must be <namespace>/<name> with lowercase DNS names"),
    (["--gateway", "a/b/c"], "--gateway 'a/b/c' must be <namespace>/<name> with lowercase DNS names"),
    (["--pull-secret", "ghcr-read"], "--pull-secret needs external-secrets in --operators"),
    ([*ESO, "--pull-secret", " "], "--pull-secret ' ' must be a non-empty store entry name"),
    ([*ESO, "--pull-secret", "ghcr-read", "--pull-registry", "Bad_Host"], "--pull-registry 'Bad_Host' must be a registry host, e.g. ghcr.io"),
    ([*ESO, "--pull-registry", "ghcr.io"], "--pull-registry needs --pull-secret"),
], ids=["gateway-no-slash", "gateway-uppercase", "gateway-three-parts", "pull-without-eso", "pull-empty", "registry", "registry-alone"])
def test_ac_249_2_a_bad_flag_fails_naming_it_before_any_repo_is_created(tmp_path, monkeypatch, capsys, args, message):  # AC-249.2
    s = stubs(tmp_path, monkeypatch)
    rc, out, err = run("new", "demo", "--org", ORG, "--dir", tmp_path / "out", "--skip-tasks", *args, capsys=capsys)
    assert rc == 1 and message in err, out + err
    assert not (tmp_path / "out").exists()
    assert not any(c.startswith("repo create") for c in s["gh_log"].read_text().splitlines())
