"""Spec 242 acceptance tests: the daily token check of a holder with the App credentials (AC-242.8).

`ghapp.api` / `ghapp.now` (the fake GitHub of support_242) and `tokens.probe` / `tokens.tracker` / `tokens.now` (the world of
support_235) are replaced; nothing reaches GitHub."""
import json
import re

import pytest

import autoissue
import support_235 as s235
import support_242 as s
from support_235 import GITOPS, HOLDER, World, probe_result

TARGET = GITOPS


@pytest.fixture
def w(tmp_path, monkeypatch, capsys):
    world = World(tmp_path, monkeypatch, capsys)
    world.fake = s.FakeGH(selected={GITOPS, s.OTHER_GITOPS, "acme/shop-api", "acme/shop-web"}, clock=s235.NOW).install(monkeypatch)
    monkeypatch.setenv("PLATFORM_APP_ID", s.APP_ID)
    monkeypatch.setenv("PLATFORM_APP_PRIVATE_KEY", s.rsa_key().pkcs1)
    world.component_repo()
    world.answers[GITOPS] = probe_result(200)
    return world


def open_app_issues(w):
    return [i for i in w.tr.open_ones() if "GitHub App cannot reach" in i.title]


def fail_mint(w, how="repo not selected"):
    if how == "repo not selected":
        w.fake.selected.discard(GITOPS)
    elif how == "App uninstalled":
        w.fake.installed = False
    elif how == "key rejected":
        w.fake.key_ok = False
    elif how == "permission missing":
        w.fake.permission_ok = False


# ---------------- AC-242.8: the check mints and probes ----------------

def test_the_check_mints_a_token_and_makes_one_request_against_a_repo_the_secret_had_to_reach(w):  # AC-242.8
    code, out = w.check("GITOPS_TOKEN")
    assert code == 0, out
    (minted,) = w.fake.minted
    assert w.probes == [(minted["token"], GITOPS)]
    assert f"GitHub App: reaches {GITOPS} (pin-dev)" in out
    assert w.tr.writes() == []


def test_a_gitops_app_probes_one_repo_for_each_purpose(w, tmp_path):  # AC-242.8
    holder = tmp_path / "gitops"
    s.gitops_repo(holder, (("shop", ("acme/shop-api", "acme/shop-web")),))
    w.repo_dir = holder
    w.answers["acme/shop-api"] = probe_result(200)
    w.fake.selected |= {"acme/shop-api"}
    code, out = w.check("SERVICE_REPOS_READ_TOKEN", "ALERTS_TOKEN", repo="acme/shop-gitops")
    assert code == 0, out
    assert [t for _, t in w.probes] == ["acme/shop-api", "acme/shop-api"]
    assert "GitHub App: reaches acme/shop-api (service-repos)" in out and "GitHub App: reaches acme/shop-api (alerts)" in out
    assert [m["permissions"] for m in w.fake.minted] == [{"contents": "read"}, {"issues": "write"}]


def test_a_repo_without_the_app_credentials_checks_as_before(w, monkeypatch):  # AC-242.8
    monkeypatch.delenv("PLATFORM_APP_PRIVATE_KEY")
    code, out = w.check("GITOPS_TOKEN")
    assert code == 0 and w.fake.calls == [] and w.probes == [] and "GitHub App" not in out


# ---------------- AC-242.8: a failure keeps exactly one issue ----------------

@pytest.mark.parametrize("reason", ["repo not selected", "App uninstalled", "key rejected", "permission missing"])
def test_a_failed_mint_fails_the_run_and_opens_one_issue(w, reason):  # AC-242.8
    fail_mint(w, reason)
    code, out = w.check("GITOPS_TOKEN")
    assert code == 1
    assert f"::error::GitHub App cannot reach {TARGET} ({reason})" in out
    issue = w.one()
    assert issue.title == f"[auto] GitHub App cannot reach {TARGET} ({reason})"
    assert "platform-token" in issue.labels
    assert s235.signature_line(issue.body)
    assert f"- reason: {reason}" in issue.body and f"- target: {TARGET}" in issue.body and "- state: app" in issue.body
    assert f"- repo: {HOLDER}" in issue.body and "- purpose: pin-dev (replaces GITOPS_TOKEN)" in issue.body
    assert w.probes == []


def test_a_probe_the_token_does_not_pass_is_a_missing_permission(w):  # AC-242.8
    w.answers[GITOPS] = probe_result(403)
    code, out = w.check("GITOPS_TOKEN")
    assert code == 1 and f"::error::GitHub App cannot reach {TARGET} (permission missing)" in out
    assert w.one().title == f"[auto] GitHub App cannot reach {TARGET} (permission missing)"


def test_the_issue_body_has_the_three_steps_and_the_signature(w):  # AC-242.8
    fail_mint(w)
    w.check("GITOPS_TOKEN")
    body = w.one().body
    assert "The GitHub App of this repo cannot mint a token for a repo it needs." in body
    assert f"1. See the cause: `cplat platform doctor` in {HOLDER}" in body
    assert "2. Fix it: `cplat platform app setup` in " in body
    assert f"3. Check it now: `gh workflow run tokens.yml -R {HOLDER}`" in body
    assert re.search(r"^Signature: token:[0-9a-f]{16}$", body, re.M)


def test_a_second_failing_run_keeps_the_one_issue(w):  # AC-242.8
    fail_mint(w)
    w.check("GITOPS_TOKEN")
    first = w.one()
    code, out = w.check("GITOPS_TOKEN")
    assert code == 1
    assert [i.number for i in w.tr.open_ones()] == [first.number] and len(w.tr.issues[HOLDER]) == 1


def test_a_changed_reason_edits_the_issue_in_place_with_a_comment(w):  # AC-242.8
    fail_mint(w)
    w.check("GITOPS_TOKEN")
    first = w.one()
    w.fake.selected.add(GITOPS)
    fail_mint(w, "permission missing")
    code, _ = w.check("GITOPS_TOKEN")
    assert code == 1
    issue = w.one()
    assert issue.number == first.number and issue.title == f"[auto] GitHub App cannot reach {TARGET} (permission missing)"
    assert "- reason: permission missing" in issue.body
    assert any(c.startswith("State changed:") for c in w.comments(issue))


def test_duplicates_are_closed_and_one_stays_open(w):  # AC-242.8
    fail_mint(w)
    w.check("GITOPS_TOKEN")
    first = w.one()
    w.tr.add(HOLDER, title=first.title, body=first.body, labels=["platform-token"])
    code, _ = w.check("GITOPS_TOKEN")
    assert code == 1 and len(w.tr.open_ones()) == 1


def test_the_issue_is_closed_with_a_comment_once_minting_works_again(w):  # AC-242.8
    fail_mint(w)
    w.check("GITOPS_TOKEN")
    issue = w.one()
    w.fake.selected.add(GITOPS)
    code, out = w.check("GITOPS_TOKEN")
    assert code == 0, out
    assert w.tr.open_ones() == [] and issue.state == "closed"
    assert f"Reached: the GitHub App mints a token for {TARGET} again." in w.comments(issue)


def test_a_failure_that_says_nothing_about_the_app_changes_no_issue(w):  # AC-242.8
    fail_mint(w)
    w.check("GITOPS_TOKEN")
    before = (w.one().title, w.one().body)
    w.fake.selected.add(GITOPS)
    w.fake.token_status = 503
    code, out = w.check("GITOPS_TOKEN")
    assert code == 0
    assert f"::warning::GitHub App: GitHub answered HTTP 503 for {TARGET}; no issue changed" in out
    assert (w.one().title, w.one().body) == before


def test_no_token_and_no_key_value_reaches_the_log_or_an_issue(w):  # AC-242.8
    fail_mint(w, "permission missing")
    code, out = w.check("GITOPS_TOKEN")
    w.fake.permission_ok = True
    w.fake.selected.add(GITOPS)
    code2, out2 = w.check("GITOPS_TOKEN")
    text = out + out2 + w.tr.all_text() + json.dumps(w.tr.calls, default=str)
    body = "".join(s.rsa_key().pkcs1.splitlines()[1:-1])
    assert w.fake.minted and not any(m["token"] in text for m in w.fake.minted)
    assert body[:30] not in text and "PRIVATE KEY" not in text


def test_the_app_issues_of_a_repo_can_be_read(w, monkeypatch):  # AC-242.8
    tokens = s235.tokens()
    fail_mint(w)
    w.check("GITOPS_TOKEN")
    issue = w.one()
    listing = [{"number": issue.number, "title": issue.title, "url": issue.url, "body": issue.body, "createdAt": issue.created_at}]
    monkeypatch.setattr(autoissue, "gh", lambda args, timeout=20.0, **kw: (0, json.dumps(listing), ""))
    (found,) = tokens.open_app_issues(HOLDER)
    assert (found.number, found.url, found.holder, found.target, found.purpose, found.reason) == (
        issue.number, issue.url, HOLDER, TARGET, "pin-dev", "repo not selected")
    assert tokens.parse_issue(issue.number, issue.url, issue.title, issue.body, issue.created_at) is None


# ---------------- the delivery of the App's names (design: "Spec 243 needs") ----------------

def test_the_app_credentials_are_needs_of_the_delivery_check(tmp_path):  # design: Spec 243 needs
    needs = s.mod("secret_needs")
    assert needs.APP_NEEDS == ("PLATFORM_APP_ID", "PLATFORM_APP_PRIVATE_KEY")
    assert needs.kind("PLATFORM_APP_ID") == "variable" and needs.kind("PLATFORM_APP_PRIVATE_KEY") == "secret"
    repo = s.component_repo(tmp_path / "svc")
    names = lambda **kw: [n.name for n in needs.needed(repo, "github.com", HOLDER, **kw)]  # noqa: E731
    assert "PLATFORM_APP_ID" not in names() and "PLATFORM_APP_ID" not in names(app=False)
    assert {"PLATFORM_APP_ID", "PLATFORM_APP_PRIVATE_KEY"} <= set(names(app=True))
    assert tuple(n for n in needs.REPO_NEEDS if n.startswith("PLATFORM_APP")) == ()
