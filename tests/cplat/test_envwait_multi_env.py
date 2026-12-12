"""Unit tests for `systems_wait` (spec 251): several `--env` in one wait, with the spec 143 world (kubectl, git fetch, clock and
`ship.say` replaced)."""
import re

import pytest

import envwait
from test_143_envwait import CTX, World, app, block, kustomization

MULTI_YAML = """system: shop
owner: acme
environments:
  dev: {host: '{component}.localhost'}
  staging: {}
  prod: {}
components:
  todo-api: {type: service, lang: python, repo: acme/todo-api, uses: [postgres], instances: {dev: {}, staging: {}}}
resources:
  postgres: {type: database}
"""
TAG = "sha-4f2a91c" + "0" * 33


@pytest.fixture()
def mw(tmp_path, monkeypatch, capsys):
    w = World(tmp_path, monkeypatch, capsys)
    d = w.repo / "applications" / "shop"
    (d / "system.yaml").write_text(MULTI_YAML)
    (d / "overlays" / "staging" / "todo-api").mkdir(parents=True)
    (d / "overlays" / "staging" / "todo-api" / "kustomization.yaml").write_text(kustomization(TAG))
    w.head = w.commit("sha-" + "4f2a91c" + "0" * 33)
    return w


def both(w, rev=None):
    rev = rev or w.head
    return {"todo-api-dev": app(rev, images=[w.image]), "addon-postgres-dev": app(rev),
            "todo-api-staging": app(rev, images=[w.image]), "addon-postgres-staging": app(rev)}


def test_two_environments_on_one_context_reach_ready(mw):
    mw.argo.polls = [both(mw)]
    rc, out, err, _ = mw.wait("--env", "staging", "--env", "dev")
    assert rc == 0, (out, err)
    assert f"READY: 4 app(s) in staging, dev run {mw.head[:7]}" in out
    assert any(ln.startswith("staging: todo-api-staging:") for ln in out)
    assert mw.fetches == 1


def test_an_environment_without_an_app_gets_a_line(mw):
    mw.argo.polls = [both(mw)]
    rc, out, _, _ = mw.wait("--env", "prod", "--env", "dev")
    assert rc == 0 and "prod: no app runs here" in out
    assert f"READY: 2 app(s) in dev run {mw.head[:7]}" in out


def test_timeout_names_both_environments(mw):
    mw.argo.polls = [{}]
    rc, out, _, argv = mw.wait("--env", "dev", "--env", "staging", "--timeout", "30")
    assert rc == 2
    res = block(out, "TIMEOUT:")
    assert re.match(r"TIMEOUT: 4 of 4 app\(s\) in dev, staging not ready after 30s", res[0])
    assert "  dev: todo-api-dev: missing" in res and "  staging: todo-api-staging: missing" in res


def test_red_names_its_environment(mw):
    poll = both(mw)
    poll["todo-api-staging"] = app(mw.head, images=[mw.image], health="Degraded")
    mw.argo.polls = [poll]
    rc, out, _, _ = mw.wait("--env", "dev", "--env", "staging")
    assert rc == 1
    assert block(out, "RED:")[0].startswith(f"RED: staging: todo-api-staging at {mw.head[:7]}: ")


def test_two_contexts_share_one_deadline(mw, monkeypatch):
    mw.argo.polls = [{}]
    monkeypatch.setattr("envcluster.env_context", lambda repo, m, env, explicit: "ctx-" + env)
    monkeypatch.setattr(envwait, "resolve_context",
                        lambda repo, ctx, known, what, own=None, system=None: (ctx, envwait.list_apps(CTX)))
    rc, out, _, _ = mw.wait("--env", "dev", "--env", "staging", "--timeout", "40", context=False)
    assert rc == 2 and 40 <= mw.t["slept"] < 50
    res = block(out, "TIMEOUT:")
    assert "in dev, staging not ready" in res[0]


def test_a_repeated_environment_is_refused(mw):
    rc, _, err, _ = mw.wait("--env", "dev", "--env", "dev")
    assert rc == 1 and "--env dev given twice" in err


def test_components_with_several_environments_are_refused(mw):
    rc, _, err, _ = mw.wait("--env", "dev", "--env", "staging", "todo-api")
    assert rc == 1 and "name components with one --env" in err


def test_one_env_keeps_todays_lines(mw):
    mw.argo.polls = [both(mw)]
    rc, out, _, _ = mw.wait("--env", "dev")
    assert rc == 0
    assert any(ln.startswith("todo-api-dev: Synced/Healthy") for ln in out)
    assert f"READY: 2 app(s) in dev run {mw.head[:7]}" in out
