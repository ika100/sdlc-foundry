"""Spec 226 acceptance tests, AC-226.4: every writer that changes the model carries the matching `model.json` in the same commit, and
the render's check mode passes on it: pin.py (pin-dev, pin-staging, system ship), `cplat instance promote` (forward and the dev
rollback), `/system:autonomy` set, pause and resume, and an edit of system.yaml. Also the joint dev PR's refresh (appship_joint).

Contract: design.md "Writers". Real renderer in hand-built checkouts, `gh` and the registry faked, as in specs 114 and 124."""
import os
import shutil
import subprocess
import sys

import pytest
import yaml

import appship_joint
import evidence
import gitops
import promote
import registry
from autonomy_support import APP, component, engines  # noqa: F401  (engines is a fixture)
from core import PlatformError
from support_226 import check, cm_path, engined, model_doc, ok, show
from system_fixtures import PIN5, git, init_git, render, write_system
from test_124_command import cmd, sysdoc, world  # noqa: F401  (world is a fixture)
from test_commands_114 import run
from test_144_joint_pr import JointWorld
from test_appship_097 import SPEC
from test_166_joint_pr_refresh import push_main
from test_runs import clock, mem, store, stored  # noqa: F401  (fixtures)

SHA1 = "sha-" + "1" * 40
PREV = "sha-" + "a" * 40
NEW = "sha-" + "b" * 40
D1 = "sha256:" + "1" * 64


def two_envs() -> dict:
    doc = engined(dev="act")
    component(doc, "api")["instances"] = {"dev": {}, "staging": {}}
    return doc


def tag_of(root, comp, env) -> str:
    return next(i["tag"] for i in model_doc(root, "dev")["instances"] if i["component"] == comp and i["environment"] == env)


def consistent(root, capsys):
    """The committed ConfigMap equals the model of the checkout and the render's check passes."""
    c = check(root)
    assert c.returncode == 0, c.stderr
    assert model_doc(root, "dev") == show(root, capsys)


# ---------------- pin.py (pin-dev, pin-staging, system ship) ----------------

def pin(root, env, comp, tag):
    shutil.copy(PIN5, root / "scripts" / "pin.py")
    return subprocess.run([sys.executable, "scripts/pin.py", env, comp, tag], cwd=root, capture_output=True, text=True,
                          env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})


def test_pin_dev_carries_the_new_tag_in_model_json_ac_226_4(tmp_path, capsys):  # AC-226.4
    ok(tmp_path, two_envs())
    assert tag_of(tmp_path, "api", "dev") != SHA1
    p = pin(tmp_path, "dev", "api", SHA1)
    assert p.returncode == 0, p.stderr
    assert tag_of(tmp_path, "api", "dev") == SHA1
    consistent(tmp_path, capsys)


def test_pin_staging_carries_the_new_tag_in_model_json_ac_226_4(tmp_path, capsys):  # AC-226.4
    ok(tmp_path, two_envs())
    assert cm_path(tmp_path, "dev").is_file()
    p = pin(tmp_path, "staging", "api", "1.2.0")
    assert p.returncode == 0, p.stderr
    assert tag_of(tmp_path, "api", "staging") == "1.2.0"
    consistent(tmp_path, capsys)


def test_pin_changes_no_file_outside_the_overlay_and_the_engine_directory_ac_226_4(tmp_path):  # AC-226.4
    ok(tmp_path, two_envs())
    assert cm_path(tmp_path, "dev").is_file()
    shutil.copy(PIN5, tmp_path / "scripts" / "pin.py")
    init_git(tmp_path)
    assert pin(tmp_path, "dev", "api", SHA1).returncode == 0
    changed = sorted(ln[3:] for ln in git(tmp_path, "status", "--porcelain").splitlines())
    assert f"{APP}/engine/dev/configmap.yaml" in changed
    assert all(f.startswith((f"{APP}/overlays/dev/api/", f"{APP}/engine/dev/")) for f in changed), changed


def test_a_pin_whose_render_fails_restores_the_overlay_and_exits_1_ac_226_4(tmp_path):  # AC-226.4
    ok(tmp_path, two_envs())
    assert cm_path(tmp_path, "dev").is_file()
    overlay = tmp_path / APP / "overlays" / "dev" / "api" / "kustomization.yaml"
    before = overlay.read_text()
    write_system(tmp_path, engined(dev="turbo"))           # an invalid level: the render of the pin fails
    p = pin(tmp_path, "dev", "api", SHA1)
    assert p.returncode == 1
    assert p.stderr.startswith("ERROR: ") and "environments.dev.autonomy.level" in p.stderr
    assert overlay.read_text() == before


# ---------------- cplat instance promote ----------------

def offline(monkeypatch):
    monkeypatch.setattr(promote, "gh", lambda args: (_ for _ in ()).throw(AssertionError(f"unexpected gh call {args}")))
    monkeypatch.setattr(promote, "image_tags", lambda image: {"1.3.0"})
    monkeypatch.setattr(evidence, "summary", lambda svc, version, tag: evidence.Evidence(service=svc["name"], version=version, staging_tag=tag))
    monkeypatch.setattr(registry, "digests", lambda image, tags: {t: D1 for t in tags})


@pytest.fixture()
def promoting(tmp_path, monkeypatch):
    ok(tmp_path, two_envs(), pins={("dev", "api"): PREV, ("staging", "api"): PREV})
    offline(monkeypatch)
    return tmp_path


def commit_pin(root, tag, msg):
    k = root / APP / "overlays" / "dev" / "api" / "kustomization.yaml"
    k.write_text(yaml.safe_dump({"resources": ["deployment.yaml"], "images": [{"name": "ghcr.io/acme/api", "newTag": tag}]}, sort_keys=False))
    assert render(root).returncode == 0
    git(root, "add", "-A")
    git(root, "commit", "-qm", msg)


def test_the_dev_rollback_carries_the_older_tag_in_model_json_ac_226_4(promoting, capsys):  # AC-226.4
    init_git(promoting)
    commit_pin(promoting, NEW, "pin dev b")
    assert tag_of(promoting, "api", "dev") == NEW
    rc, out, err = run("instance", "promote", "api", "--to", "dev", "--version", PREV, "--repo-dir", promoting, capsys=capsys)
    assert rc == 0, err
    assert tag_of(promoting, "api", "dev") == PREV
    consistent(promoting, capsys)


def test_a_failed_render_of_the_dev_rollback_leaves_no_edit_behind_ac_226_4(promoting, monkeypatch, capsys):  # AC-226.4
    init_git(promoting)
    commit_pin(promoting, NEW, "pin dev b")
    seen = []

    def failing(repo):
        seen.append(repo)
        raise PlatformError("render failed")
    monkeypatch.setattr(gitops, "render", failing)
    rc, out, err = run("instance", "promote", "api", "--to", "dev", "--version", PREV, "--repo-dir", promoting, capsys=capsys)
    assert seen, "the rollback renders after its pin"
    assert rc == 1 and "render failed" in err
    assert git(promoting, "status", "--porcelain") == "", "the pin is discarded"


def test_a_forward_promotion_carries_the_new_instance_in_model_json_ac_226_4(tmp_path, monkeypatch, capsys):  # AC-226.4
    ok(tmp_path, engined(dev="act"), pins={("dev", "api"): "latest"})
    init_git(tmp_path)
    offline(monkeypatch)
    rc, out, err = run("instance", "promote", "api", "--to", "staging", "--sha", "d" * 40, "--no-verify", "--repo-dir", tmp_path, capsys=capsys)
    assert rc == 0, err
    assert tag_of(tmp_path, "api", "staging") == "sha-" + "d" * 40
    consistent(tmp_path, capsys)


# ---------------- /system:autonomy and system.yaml edits ----------------

def engine_file(w) -> str:
    return f"{APP}/engine/dev/configmap.yaml"      # dev owns the one ConfigMap of the world (one cluster)


def test_autonomy_set_changes_model_json_in_the_same_pull_request_ac_226_4(world, capsys):  # AC-226.4
    assert cmd(world, "set", "staging", "act", "--pr") == 0
    [pr] = world.prs
    assert engine_file(world) in pr["changed"]
    staging = next(e for e in model_doc(world.repo, "dev")["environments"] if e["name"] == "staging")
    assert (staging["autonomy"]["declared"], staging["autonomy"]["effective"]) == ("act", "act")
    consistent(world.repo, capsys)


def test_autonomy_pause_changes_model_json_in_the_same_pull_request_ac_226_4(world, capsys):  # AC-226.4
    assert cmd(world, "pause", "--pr") == 0
    [pr] = world.prs
    assert engine_file(world) in pr["changed"]
    doc = model_doc(world.repo, "dev")
    assert doc["autonomy"]["paused"] is True and all(e["autonomy"]["effective"] == "observe" for e in doc["environments"])
    consistent(world.repo, capsys)


def test_autonomy_resume_changes_model_json_in_the_same_pull_request_ac_226_4(world, capsys):  # AC-226.4
    d = {"autonomy": {"paused": True}, **sysdoc(world)}
    (world.repo / APP / "system.yaml").write_text(yaml.safe_dump(d, sort_keys=False))
    assert render(world.repo).returncode == 0
    assert model_doc(world.repo, "dev")["autonomy"]["paused"] is True
    git(world.repo, "add", "-A")
    git(world.repo, "commit", "-qm", "paused")
    assert cmd(world, "resume", "--pr") == 0
    [pr] = world.prs
    assert engine_file(world) in pr["changed"]
    assert model_doc(world.repo, "dev")["autonomy"]["paused"] is False
    consistent(world.repo, capsys)


def test_a_system_yaml_edit_and_a_render_carry_the_matching_model_json_ac_226_4(tmp_path, capsys):  # AC-226.4
    ok(tmp_path, two_envs())
    doc = two_envs()
    doc["environments"]["staging"]["autonomy"] = {"level": "advise"}
    doc["owner"] = "acme-two"
    write_system(tmp_path, doc)
    assert render(tmp_path).returncode == 0
    got = model_doc(tmp_path, "dev")
    assert got["system"]["owner"] == "acme-two"
    assert next(e for e in got["environments"] if e["name"] == "staging")["autonomy"]["declared"] == "advise"
    consistent(tmp_path, capsys)


# ---------------- the joint dev PR's refresh (appship_joint) ----------------

def test_the_refresh_treats_the_engine_directory_as_rendered_ac_226_4():  # AC-226.4
    assert appship_joint._GENERATED_RE.match("applications/shop/engine/dev/configmap.yaml")
    assert appship_joint._GENERATED_RE.match("applications/shop/engine/staging/kustomization.yaml")
    assert not appship_joint._GENERATED_RE.match("applications/shop/system.yaml")


@pytest.fixture()
def j(tmp_path, monkeypatch, capsys):
    return JointWorld(tmp_path, monkeypatch, capsys)


def test_a_conflict_in_the_engine_directory_takes_main_and_renders_again_ac_226_4(j):  # AC-226.4
    j.to_land()
    rel = "applications/shop/engine/dev/configmap.yaml"
    wt = j.common / "cplat-app-ship" / f"{SPEC}-entry"
    (wt / rel).parent.mkdir(parents=True, exist_ok=True)
    (wt / rel).write_text("data: {model.json: ours}\n")
    git(wt, "add", "-A")
    git(wt, "commit", "-qm", "chore(dev): model")
    git(wt, "push", "-q", "origin", f"HEAD:compose/{SPEC}")
    push_main(j, rel, "data: {model.json: main}\n", "chore(dev): pin on main")
    r = j.app("land")
    assert r.rc == 0, r.out
    assert "took main's rendered files in 1 conflict(s)" in r.out
    assert "conflicts with main" not in (j.state().get("escalated") or "")
