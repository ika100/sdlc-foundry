"""Unit tests of `doctor_delivery` (spec 243): the four run fixes, the seams over a fake `gh`, and the guard rows."""
import base64
import json
import subprocess

import pytest

import doctor_delivery as dd
from support_243 import FRESH, SECRET, SECRET_ROW, SLUG, Seams, log_of, make_repo, old_row, row_of


@pytest.mark.parametrize("workflow, fix", [
    ("delivered", f"gh workflow run tokens -R {SLUG}"),
    ("old", "/platform:update"),
    ("missing", "/platform:update"),
])
def test_repo_run_fixes(tmp_path, monkeypatch, workflow, fix):
    repo = make_repo(tmp_path, workflow=workflow)
    assert row_of(Seams(monkeypatch, run=None).apply(repo, [old_row()]), SECRET_ROW)["fix"] == fix


@pytest.mark.parametrize("store, fix_part", [
    (None, "cplat runs init acme/sdlc-runs"),
    ("env:\n  DELIVERED_RETRO_GH_TOKEN: x\n", "gh workflow run tokens -R acme/sdlc-runs"),
    ("name: tokens\n", "replace .github/workflows/cplat-tokens.yml in acme/sdlc-runs"),
])
def test_run_store_run_fixes(tmp_path, monkeypatch, store, fix_part):
    repo = make_repo(tmp_path, shape="none")
    w = Seams(monkeypatch, run=None, store=store, listed={"secret": {"RETRO_GH_TOKEN": {"repo"}}})
    monkeypatch.setenv("CPLAT_RUNS_REPO", "acme/sdlc-runs")
    row = row_of(w.apply(repo, []), "secret RETRO_GH_TOKEN")
    assert fix_part in row["fix"]


def test_run_store_rows_read_the_store_run(tmp_path, monkeypatch):
    repo = make_repo(tmp_path, shape="none")
    w = Seams(monkeypatch, run=(FRESH, log_of(("RETRO_GH_TOKEN", "delivered"))),
              listed={"secret": {"RETRO_GH_TOKEN": {"repo"}}})
    monkeypatch.setenv("CPLAT_RUNS_REPO", "acme/sdlc-runs")
    row = row_of(w.apply(repo, []), "secret RETRO_GH_TOKEN")
    assert row["status"] == "ok" and row["delivery"]["repo"] == "acme/sdlc-runs"
    assert ("last_run", "acme/sdlc-runs", "cplat-tokens.yml") in w.calls


def test_no_origin_adds_no_rows(tmp_path, monkeypatch):
    repo = make_repo(tmp_path)
    subprocess.run(["git", "remote", "remove", "origin"], cwd=repo, check=True)
    rows = [old_row()]
    assert Seams(monkeypatch, run=(FRESH, log_of((SECRET, "delivered")))).apply(repo, [dict(r) for r in rows]) == rows


class FakeGh:
    def __init__(self, monkeypatch, answers):
        self.answers, self.calls = answers, []
        monkeypatch.setattr(subprocess, "run", self.run)

    def run(self, cmd, **kw):
        self.calls.append((cmd, kw))
        key = next((k for k in self.answers if k in " ".join(cmd)), None)
        out = self.answers.get(key)
        return subprocess.CompletedProcess(cmd, 0 if out is not None else 1, out or "", "")


def test_listed_reads_repo_organization_and_environment_lists(monkeypatch):
    gh = FakeGh(monkeypatch, {
        "actions/organization-secrets": json.dumps(["ORG", "BOTH"]),
        "environments/prod/secrets": json.dumps(["ENV"]),
        "environments?": json.dumps(["prod"]),
        "actions/secrets": json.dumps(["BOTH", "REPO"]),
    })
    got = dd.listed("ghe.example.com", SLUG, "secret")
    assert got == {"BOTH": {"repo", "organization"}, "REPO": {"repo"}, "ORG": {"organization"}, "ENV": {"environment"}}
    assert all(kw["timeout"] == 10 and kw["env"]["GH_HOST"] == "ghe.example.com" for _, kw in gh.calls)
    assert all("--hostname" in c and "per_page=100" in " ".join(c) for c, _ in gh.calls)


def test_listed_is_none_when_the_repo_list_fails_and_empty_for_failed_extras(monkeypatch):
    FakeGh(monkeypatch, {"actions/secrets": json.dumps(["A"])})
    assert dd.listed(None, SLUG, "secret") == {"A": {"repo"}}
    FakeGh(monkeypatch, {})
    assert dd.listed(None, SLUG, "secret") is None


def test_seams_never_raise(monkeypatch):
    def boom(*a, **k):
        raise subprocess.TimeoutExpired("gh", 10)
    monkeypatch.setattr(subprocess, "run", boom)
    assert dd.last_run(None, SLUG, "tokens.yml") is None and dd.run_log(None, SLUG, 1) is None
    assert dd.listed(None, SLUG, "variable") is None and dd.is_private(None, SLUG) is None
    assert dd.org_plan(None, "acme") is None and dd.store_workflow(SLUG) is None


def test_last_run_private_plan_and_store_workflow_parse_gh_output(monkeypatch):
    FakeGh(monkeypatch, {"run list": json.dumps([{"databaseId": 5, "createdAt": FRESH}]), "orgs/acme": "Free\n",
                         "repos/acme/shop-gitops --jq": "true\n",
                         "contents": base64.b64encode(b"DELIVERED_X").decode() + "\n"})
    assert dd.last_run(None, SLUG, "tokens.yml") == {"id": 5, "created_at": FRESH}
    assert dd.org_plan(None, "acme") == "free"
    assert dd.is_private(None, SLUG) is True
    assert dd.store_workflow(SLUG) == "DELIVERED_X"
