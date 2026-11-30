"""Spec 227 acceptance tests, promotion and updates leave extras alone (AC-227.6): `/cluster:promote home` moves the release,
operators and systems only, copies none of `local`'s extras and opens no PR when nothing but extras differs; `/platform:update`
changes no file in any extras directory.

Contract: design.md ("Promotion stages only ..."); the harness is the one of test_201_promote.py and test_201_update.py
(support_227.promote_world, update_world)."""
import yaml

from cluster_fixtures import git, script
from support_227 import (HOME, LOCAL, app, changed, extra, load, lines, pr_creates, promote, promote_world, root_doc, run_update, snap,
                         update_world)

BRANCH = "cluster/promote-home-5.1.0"


def extras_for_both(repo):
    extra(repo, LOCAL, "lgtm.yaml", app("lgtm", metadata={"labels": {"version": "new"}}))
    extra(repo, LOCAL, "runner.yaml", app("runner"))
    extra(repo, HOME, "lgtm.yaml", app("lgtm", metadata={"labels": {"version": "old"}}))
    extra(repo, HOME, "values/runner.yaml", "replicas: 1\n")


def test_ac_227_6_promote_moves_release_operators_and_systems_and_touches_no_extras(shared_renders, tmp_path, monkeypatch, capsys):  # AC-227.6
    repo, s, _ = promote_world(shared_renders, tmp_path, monkeypatch, later={HOME: "4.12.0"}, prepare=extras_for_both)
    home_before = snap(repo, "rendered/home/extras", "clusters/home/extras")
    root_before = snap(repo, "rendered/home/operators/platform-extras.yaml")
    assert home_before and root_before
    code, out, err = promote(repo, capsys, HOME, "--component-dir", f"api={tmp_path}")
    assert code == 0, out + err
    assert len(pr_creates(s)) == 1
    files = changed(repo, BRANCH)
    assert "clusters/home/release.yaml" in files
    assert all(f == "clusters/home/release.yaml" or f.startswith(("rendered/home/", ".platform/releases/4.12.0/")) for f in files), files
    assert not [f for f in files if "extras" in f], "no extras file changes: neither the hand-edited ones nor the rendered copies"
    git(repo, "checkout", "-q", BRANCH)
    assert snap(repo, "rendered/home/extras", "clusters/home/extras") == home_before
    assert snap(repo, "rendered/home/operators/platform-extras.yaml") == root_before
    assert snap(repo, "rendered/home/extras") != snap(repo, "rendered/local/extras"), "local's extras were not copied to home"
    git(repo, "checkout", "-q", "main")


def test_ac_227_6_the_promoted_tree_is_what_a_render_gives_with_the_extras_in_place(shared_renders, tmp_path, monkeypatch, capsys):  # AC-227.6
    repo, _, _ = promote_world(shared_renders, tmp_path, monkeypatch, later={HOME: "4.12.0"}, prepare=extras_for_both)
    assert promote(repo, capsys, HOME, "--component-dir", f"api={tmp_path}")[0] == 0
    git(repo, "checkout", "-q", BRANCH)
    check = script(repo, "render.py", "--check")
    assert check.returncode == 0 and "OK: up to date" in check.stdout, check.stdout + check.stderr
    assert load(repo, "rendered/home/operators/platform-extras.yaml") == root_doc("rendered/home")
    assert yaml.safe_load((repo / "rendered/home/extras/lgtm.yaml").read_text())["metadata"]["labels"] == {"version": "old"}
    git(repo, "checkout", "-q", "main")


def test_ac_227_6_a_cluster_with_extras_only_on_the_cluster_before_is_promoted_without_them(shared_renders, tmp_path, monkeypatch, capsys):  # AC-227.6
    def only_local(repo):
        extra(repo, LOCAL, "lgtm.yaml", app("lgtm"))
    repo, s, _ = promote_world(shared_renders, tmp_path, monkeypatch, later={HOME: "4.12.0"}, prepare=only_local)
    code, out, err = promote(repo, capsys, HOME, "--component-dir", f"api={tmp_path}")
    assert code == 0, out + err
    files = changed(repo, BRANCH)
    assert any(f.startswith("rendered/home/") for f in files), "home's own tree moves"
    assert not [f for f in files if "extras" in f or "platform-extras" in f], files
    git(repo, "checkout", "-q", BRANCH)
    home = {p.relative_to(repo / "rendered/home").as_posix() for p in (repo / "rendered/home").rglob("*") if p.is_file()}
    assert "extras/lgtm.yaml" not in home and "operators/platform-extras.yaml" not in home
    git(repo, "checkout", "-q", "main")


def test_ac_227_6_when_the_clusters_run_the_same_release_no_pr_is_opened_whatever_the_extras_hold(shared_renders, tmp_path, monkeypatch, capsys):  # AC-227.6
    repo, s, calls = promote_world(shared_renders, tmp_path, monkeypatch, prepare=extras_for_both)
    assert (repo / "rendered/home/extras/lgtm.yaml").is_file() and (repo / "rendered/local/extras/runner.yaml").is_file()
    code, out, err = promote(repo, capsys, HOME)
    assert code == 0, out + err
    assert "home already runs what local runs (platform 5.1.0); no pull request" in out
    assert pr_creates(s) == [] and BRANCH not in git(repo, "branch", "--format=%(refname:short)").split() and calls == []


def test_ac_227_6_the_dry_run_names_the_tree_and_no_extras_file(shared_renders, tmp_path, monkeypatch, capsys):  # AC-227.6
    repo, s, _ = promote_world(shared_renders, tmp_path, monkeypatch, later={HOME: "4.12.0"}, prepare=extras_for_both)
    assert (repo / "clusters/local/extras/lgtm.yaml").is_file() and (repo / "clusters/home/extras/lgtm.yaml").is_file()
    code, out, err = promote(repo, capsys, HOME, "--dry-run", "--component-dir", f"api={tmp_path}")
    assert code == 0, out + err
    assert "rendered/home" in out, "the plan names the generated tree it would change"
    assert not [w for w in ("lgtm.yaml", "runner.yaml", "platform-extras", "extras/") if w in out], "the plan names no extras file"
    assert pr_creates(s) == [] and git(repo, "status", "--porcelain").strip() == ""


# ---------------- no PR and the order of the clusters (AC-121.20 gates, as AC-201.8) ----------------

def branches(repo):
    return [b.strip().lstrip("* ") for b in git(repo, "branch", "--format=%(refname:short)").splitlines()]


def test_ac_227_6_unhealthy_operators_on_the_cluster_before_open_no_pr_and_name_what_is_missing(shared_renders, tmp_path, monkeypatch, capsys):  # AC-227.6
    repo, s, _ = promote_world(shared_renders, tmp_path, monkeypatch, later={HOME: "4.12.0"}, prepare=extras_for_both,
                               apps={"operator-cloudnative-pg": "OutOfSync Degraded"})
    assert snap(repo, "rendered/local/extras"), "the render wrote local's extras"
    code, out, err = promote(repo, capsys, HOME, "--component-dir", f"api={tmp_path}")
    assert code == 1
    assert "NOT PROMOTED: local is not ready:" in out and "  operator-cloudnative-pg: OutOfSync, Degraded" in out
    assert BRANCH not in branches(repo) and pr_creates(s) == []


def test_ac_227_6_red_smoke_tests_on_the_cluster_before_open_no_pr_and_name_the_component(shared_renders, tmp_path, monkeypatch, capsys):  # AC-227.6
    repo, s, _ = promote_world(shared_renders, tmp_path, monkeypatch, later={HOME: "4.12.0"}, prepare=extras_for_both,
                               smoke=(False, "1 failed: GET /health"))
    assert snap(repo, "rendered/local/extras"), "the render wrote local's extras"
    code, out, err = promote(repo, capsys, HOME, "--component-dir", f"api={tmp_path}")
    assert code == 1 and "NOT PROMOTED: local is not ready:" in out
    assert "  smoke api (dev): 1 failed: GET /health" in out and "  smoke api (staging): 1 failed: GET /health" in out
    assert BRANCH not in branches(repo) and pr_creates(s) == []


def test_ac_227_6_a_cluster_is_promoted_only_to_what_the_cluster_listed_before_it_runs(shared_renders, tmp_path, monkeypatch, capsys):  # AC-227.6
    def three(repo):
        extra(repo, "edge", "runner.yaml", app("runner"))
        extra(repo, HOME, "lgtm.yaml", app("lgtm"))
    repo, s, calls = promote_world(shared_renders, tmp_path, monkeypatch, clusters=(LOCAL, HOME, "edge"),
                                   later={HOME: "4.12.0", "edge": "4.0.0"}, prepare=three)
    assert snap(repo, "rendered/edge/extras"), "the render wrote edge's extras"
    code, out, err = promote(repo, capsys, "edge", "--component-dir", f"api={tmp_path}")
    assert code == 0, out + err
    files = changed(repo, "cluster/promote-edge-4.12.0")
    assert "clusters/edge/release.yaml" in files and any(f.startswith("rendered/edge/") for f in files)
    assert not [f for f in files if "extras" in f], "no extras file changes"
    assert sorted({e for _, e in calls}) == ["prod"], "the gates read home (prod), not local"
    code, out, err = promote(repo, capsys, LOCAL)
    assert code != 0 and len(pr_creates(s)) == 1, "the first cluster is not promoted"


# ---------------- /platform:update ----------------

def hand_extras(repo):
    extra(repo, LOCAL, "lgtm.yaml", app("lgtm"))
    extra(repo, HOME, "runner.yaml", app("runner"))
    extra(repo, HOME, "values/runner.yaml", "replicas: 2\n")


def test_ac_227_6_a_platform_update_changes_no_file_in_any_extras_directory(shared_renders, tmp_path, monkeypatch):  # AC-227.6
    repo = update_world(shared_renders, tmp_path, monkeypatch, prepare=hand_extras)
    before = snap(repo, "clusters/local/extras", "clusters/home/extras")
    assert len(before) == 3
    run_update(repo)
    assert snap(repo, "clusters/local/extras", "clusters/home/extras") == before
    assert (repo / "rendered/local/extras/lgtm.yaml").is_file() and (repo / "rendered/home/extras/runner.yaml").is_file()
    assert not (repo / "cluster").exists()


def test_ac_227_6_a_platform_update_of_a_one_cluster_repo_changes_no_file_in_extras(shared_renders, tmp_path, monkeypatch):  # AC-227.6
    def one_extras(repo):
        extra(repo, None, "runner.yaml", app("runner"))
        extra(repo, None, "values/runner.yaml", "replicas: 2\n")
    repo = update_world(shared_renders, tmp_path, monkeypatch, clusters=None, prepare=one_extras)
    before = snap(repo, "extras")
    assert len(before) == 2
    run_update(repo)
    assert snap(repo, "extras") == before
    assert (repo / "rendered/extras/runner.yaml").is_file()
    assert lines(script(repo, "render.py", "--check").stdout) == ["OK: up to date"]
