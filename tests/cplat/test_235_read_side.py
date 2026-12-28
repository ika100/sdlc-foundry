"""Spec 235 acceptance tests: `cplat platform doctor` and `cplat next` show an open `platform-token` issue first (AC-235.7,
replaces AC-192.3).

The seams `tokens.holder`, `tokens.open_issues` and `tokens.now` are replaced; nothing reaches GitHub."""
import datetime as dt
import re

import pytest

import autoissue
import doctor
import support_192 as s192
import support_235 as s
from support_192 import World, option, question

SLUG = "o/store"
WORKFLOW = "cplat-tokens.yml"
NOW = s192.NOW
STORE_URL = f"https://github.com/{SLUG}/issues"


def token_issue(secret="GITOPS_TOKEN", state="rejected", *, number=7, holder=SLUG, expires=None, status=401, created="2026-11-12T08:00:00Z",
                seen="2026-11-14T05:00:12Z"):
    t = s.tokens()
    return t.TokenIssue(number=number, url=f"https://github.com/{holder}/issues/{number}", secret=secret, holder=holder, state=state,
                        expires=expires, status=status if state == "rejected" else None, seen=seen if state == "rejected" else None,
                        created_at=created)


def expiring_issue(secret="GITOPS_TOKEN", **kw):
    kw.setdefault("expires", dt.date(2026, 11, 20))
    return token_issue(secret, "expiring", **kw)


def serve(monkeypatch, issues, *, workflow=WORKFLOW, slug=SLUG, now=NOW):
    t = s.tokens()
    monkeypatch.setattr(t, "holder", lambda repo_dir=".": (slug, workflow))
    if isinstance(issues, Exception):
        def fail(*a, **k):
            raise issues
        monkeypatch.setattr(t, "open_issues", fail)
    else:
        monkeypatch.setattr(t, "open_issues", lambda slug_, *a, **k: list(issues))
    monkeypatch.setattr(t, "now", lambda: now)


# ---------------- doctor ----------------

def stub_checks(monkeypatch, tmp_path, rows, real=()):
    """run_checks with every producer stubbed except the token rows; `rows` are the OK rows the secret producers give;
    the producers named in `real` are not stubbed."""
    import gates
    import notify_config
    for name in ("check_tools", "check_gh", "check_docker", "check_kube", "check_kube_envs", "check_plugins", "check_platform_source",
                 "check_session", "check_migration", "check_repo", "check_retro_schedule", "check_service_repos_token", "check_alerts_token"):
        monkeypatch.setattr(doctor, name, lambda *a, **k: [])
    monkeypatch.setattr(doctor, "check_run_store", lambda: doctor.check(doctor.OK, "run store", "stub"))
    if "check_gitops_token" not in real:
        monkeypatch.setattr(doctor, "check_gitops_token", lambda repo: list(rows))
    monkeypatch.setattr(gates, "check_gates", lambda repo: [])
    monkeypatch.setattr(notify_config, "doctor_checks", lambda: [])
    import doctor_packages
    monkeypatch.setattr(doctor_packages, "check_packages_token", lambda repo: [])
    return tmp_path


def ok_row(name="secret GITOPS_TOKEN", detail="set (or not readable with this token)"):
    return doctor.check(doctor.OK, name, detail)


def rows_of(tmp_path):
    return {c["name"]: c for c in doctor.run_checks(tmp_path)}, doctor.run_checks(tmp_path)


def test_a_rejected_token_is_a_failing_row_with_the_issue_and_the_fix(tmp_path, monkeypatch):  # AC-235.7
    stub_checks(monkeypatch, tmp_path, [ok_row()])
    serve(monkeypatch, [token_issue(holder="acme/shop-api")], slug="acme/shop-api", workflow="tokens.yml")
    named, rows = rows_of(tmp_path)
    row = named["secret GITOPS_TOKEN"]
    assert row["status"] == doctor.FAIL
    assert "rejected by GitHub (HTTP 401, seen 2026-11-14T05:00:12Z)" in row["detail"]
    assert "issue https://github.com/acme/shop-api/issues/7" in row["detail"]
    assert row["fix"] == s.tokens().fix("GITOPS_TOKEN", "acme/shop-api")
    assert [r["name"] for r in rows].count("secret GITOPS_TOKEN") == 1          # it replaces the existing row


def test_an_expiring_token_is_a_warning_row(tmp_path, monkeypatch):  # AC-235.7
    stub_checks(monkeypatch, tmp_path, [ok_row()])
    serve(monkeypatch, [expiring_issue()])
    named, _ = rows_of(tmp_path)
    row = named["secret GITOPS_TOKEN"]
    assert row["status"] == doctor.WARN
    assert "expires on 2026-11-20 (6 days left)" in row["detail"] and f"issue https://github.com/{SLUG}/issues/7" in row["detail"]
    assert f"gh secret set GITOPS_TOKEN -R {SLUG}" in row["fix"]
    assert s.tokens().needs("GITOPS_TOKEN", SLUG) in row["fix"]


def test_token_rows_come_first(tmp_path, monkeypatch):  # AC-235.7
    stub_checks(monkeypatch, tmp_path, [ok_row()])
    serve(monkeypatch, [expiring_issue("ALERTS_TOKEN", number=8), token_issue("SYSTEMS_TOKEN", number=9)])
    _, rows = rows_of(tmp_path)
    names = [r["name"] for r in rows]
    assert set(names[:2]) == {"secret ALERTS_TOKEN", "secret SYSTEMS_TOKEN"}
    assert names.index("secret GITOPS_TOKEN") > 1 and names.index("run store") > 1


def test_a_set_secret_without_an_open_issue_says_so(tmp_path, monkeypatch):  # AC-235.7
    stub_checks(monkeypatch, tmp_path, [ok_row(), ok_row("secret SERVICE_REPOS_READ_TOKEN", "set: gitops CI can read the service repos"),
                                        ok_row("secret PACKAGES_READ_TOKEN", "set")])
    serve(monkeypatch, [])
    named, _ = rows_of(tmp_path)
    assert named["secret GITOPS_TOKEN"]["detail"] == "set; no expiry warning open"
    assert named["secret GITOPS_TOKEN"]["status"] == doctor.OK
    assert named["secret SERVICE_REPOS_READ_TOKEN"]["detail"] == "set; no expiry warning open"
    assert named["secret PACKAGES_READ_TOKEN"]["detail"] == "set"                  # not a platform token of spec 235


def test_every_registry_secret_with_an_ok_row_says_no_expiry_warning_is_open(tmp_path, monkeypatch):  # AC-235.7
    t = s.tokens()
    stub_checks(monkeypatch, tmp_path, [ok_row(f"secret {name}", "set") for name in t.SECRETS])
    serve(monkeypatch, [])
    named, _ = rows_of(tmp_path)
    for name in t.SECRETS:                                    # GITOPS, SERVICE_REPOS_READ, ALERTS, SYSTEMS and RETRO_GH
        assert named[f"secret {name}"]["detail"] == "set; no expiry warning open", name
        assert named[f"secret {name}"]["status"] == doctor.OK
    assert {"GITOPS_TOKEN", "SERVICE_REPOS_READ_TOKEN", "ALERTS_TOKEN", "SYSTEMS_TOKEN", "RETRO_GH_TOKEN"} <= set(t.SECRETS)


def test_the_real_gitops_token_row_gets_the_ok_text_when_the_list_was_read(tmp_path, monkeypatch):  # AC-235.7
    import ship
    stub_checks(monkeypatch, tmp_path, [], real=("check_gitops_token",))     # the producer of the row runs for real
    (tmp_path / ".platform-app.yml").write_text("apps:\n  - acme/shop-gitops\n")
    monkeypatch.setattr(doctor.shutil, "which", lambda name: f"/usr/bin/{name}")
    monkeypatch.setattr(ship, "missing_gitops_token", lambda repo: False)
    serve(monkeypatch, [])
    named, _ = rows_of(tmp_path)
    assert named["secret GITOPS_TOKEN"]["detail"] == "set; no expiry warning open"
    assert named["secret GITOPS_TOKEN"]["status"] == doctor.OK
    serve(monkeypatch, [token_issue()])
    named, _ = rows_of(tmp_path)
    assert named["secret GITOPS_TOKEN"]["status"] == doctor.FAIL


def test_an_issue_of_one_secret_leaves_the_other_ok_rows_ok(tmp_path, monkeypatch):  # AC-235.7
    stub_checks(monkeypatch, tmp_path, [ok_row(), ok_row("secret SERVICE_REPOS_READ_TOKEN", "set: x")])
    serve(monkeypatch, [token_issue("SERVICE_REPOS_READ_TOKEN")])
    named, _ = rows_of(tmp_path)
    assert named["secret SERVICE_REPOS_READ_TOKEN"]["status"] == doctor.FAIL
    assert named["secret GITOPS_TOKEN"]["detail"] == "set; no expiry warning open"


def test_an_unreadable_issue_list_changes_no_row(tmp_path, monkeypatch):  # AC-235.7
    stub_checks(monkeypatch, tmp_path, [ok_row()])
    serve(monkeypatch, autoissue.TrackerError("GitHub refused: HTTP 502"))
    named, rows = rows_of(tmp_path)
    assert named["secret GITOPS_TOKEN"]["detail"] == "set (or not readable with this token)"
    assert not any(r["status"] == doctor.FAIL for r in rows)


def test_a_rejected_token_makes_doctor_exit_1_and_an_expiring_one_does_not(tmp_path, monkeypatch, capsys):  # AC-235.7
    stub_checks(monkeypatch, tmp_path, [ok_row()])
    serve(monkeypatch, [token_issue()])
    assert doctor.main(["--repo", str(tmp_path)]) == 1
    out = capsys.readouterr().out
    assert "secret GITOPS_TOKEN" in out and f"gh secret set GITOPS_TOKEN -R {SLUG}" in out
    serve(monkeypatch, [expiring_issue()])
    assert doctor.main(["--repo", str(tmp_path)]) == 0


def test_the_fix_text_keeps_todays_wording(tmp_path):  # AC-235.7
    t = s.tokens()
    assert t.fix("SERVICE_REPOS_READ_TOKEN", SLUG) == ("create a fine-grained token with Contents: read on every component repo in "
                                                       f"system.yaml, then: gh secret set SERVICE_REPOS_READ_TOKEN -R {SLUG}")
    assert t.fix("ALERTS_TOKEN", SLUG) == ("create a fine-grained token with Issues: read and write on every component repo in "
                                           f"system.yaml, then: gh secret set ALERTS_TOKEN -R {SLUG}")


# ---------------- cplat next ----------------

@pytest.fixture
def world(tmp_path, monkeypatch):
    return World(tmp_path, monkeypatch)


def drafts(world):
    world.add_draft("189-web-image", "A web image without the finding", issue=682, pr=690, created="2026-11-10")
    world.add_draft("190-second", "Second change", issue=683, pr=691, created="2026-11-11", assumptions=("A", "B", "C"))


def test_an_expiring_token_is_shown_in_the_first_group_with_its_fix(world, monkeypatch, capsys):  # AC-235.7
    serve(monkeypatch, [expiring_issue()])
    doc = world.doc(capsys)
    assert doc["waiting"]["group"] == "stopped" and doc["waiting"]["items"] == [f"token:{SLUG}:GITOPS_TOKEN"]
    screen = doc["screen"]
    joined = re.sub(r"\s*\n\s*", " ", screen)  # the screen wraps at 80 columns (AC-192.9)
    assert re.search(r"1 platform tokens? must be renewed\.", screen)
    assert "! GITOPS_TOKEN expires on 2026-11-20 (6 days left)" in screen
    assert f"Fix: {s.tokens().needs('GITOPS_TOKEN', SLUG)}, then: gh secret set GITOPS_TOKEN -R {SLUG}" in joined
    assert f"Issue: https://github.com/{SLUG}/issues/7" in screen
    assert "run stopped" not in screen and "runs stopped" not in screen
    assert "Your part: renew the token (a new fine-grained token, then gh secret set), or put it off." in joined


def test_a_rejected_token_is_shown_with_its_status(world, monkeypatch, capsys):  # AC-235.7
    serve(monkeypatch, [token_issue()])
    screen = world.screen(capsys)
    assert "! GITOPS_TOKEN was rejected by GitHub (HTTP 401)" in screen


def test_a_token_comes_before_specs_issues_and_a_release(world, monkeypatch, capsys):  # AC-235.7
    drafts(world)
    world.add_issue(700, "An issue")
    serve(monkeypatch, [token_issue()])
    doc = world.doc(capsys)
    assert doc["waiting"]["group"] == "stopped"
    assert doc["waiting"]["items"] == [f"token:{SLUG}:GITOPS_TOKEN"]
    assert doc["waiting"]["also"] == {"approve": 2, "triage": 1}
    last = doc["screen"].split("\n\n")[1].splitlines()[-1]
    assert last.startswith("Also waiting:") and "2 specs to approve" in last


def test_a_token_and_a_stopped_run_share_the_first_group_oldest_first(world, monkeypatch, capsys):  # AC-235.7
    world.stuck(500, since="2026-11-13T08:00:00Z")
    serve(monkeypatch, [token_issue(created="2026-11-12T08:00:00Z")])
    doc = world.doc(capsys)
    assert doc["waiting"]["group"] == "stopped"
    assert doc["waiting"]["items"] == [f"token:{SLUG}:GITOPS_TOKEN", f"stuck:{world.slug}:500"]
    screen = doc["screen"]
    assert re.search(r"1 runs? stopped and wait for you\.", screen) and re.search(r"1 platform tokens? must be renewed\.", screen)
    assert "Your part: renew the token" not in screen
    serve(monkeypatch, [token_issue(created="2026-11-13T20:00:00Z")])
    assert world.doc(capsys)["waiting"]["items"] == [f"stuck:{world.slug}:500", f"token:{SLUG}:GITOPS_TOKEN"]


def test_a_token_and_a_reached_budget_share_the_first_group(world, monkeypatch, capsys):  # AC-235.7
    drafts(world)
    world.budget()
    serve(monkeypatch, [token_issue()])
    doc = world.doc(capsys)
    assert doc["waiting"]["group"] == "stopped" and len(doc["waiting"]["items"]) == 2
    assert f"token:{SLUG}:GITOPS_TOKEN" in doc["waiting"]["items"] and doc["waiting"]["also"] == {"approve": 2}


def test_two_tokens_are_listed_oldest_first_with_a_plural_head(world, monkeypatch, capsys):  # AC-235.7
    serve(monkeypatch, [token_issue("ALERTS_TOKEN", number=9, created="2026-11-13T08:00:00Z"),
                        expiring_issue("GITOPS_TOKEN", number=8, created="2026-11-11T08:00:00Z")])
    doc = world.doc(capsys)
    assert doc["waiting"]["items"] == [f"token:{SLUG}:GITOPS_TOKEN", f"token:{SLUG}:ALERTS_TOKEN"]
    assert re.search(r"2 platform tokens must be renewed\.", doc["screen"])


def test_a_notified_token_shows_its_age(world, monkeypatch, capsys):  # AC-235.7
    serve(monkeypatch, [token_issue()])
    world.notified(f"token:{SLUG}:GITOPS_TOKEN", 42)
    assert "waiting 42 min" in world.screen(capsys)


def test_no_token_issue_changes_nothing_on_the_screen(world, monkeypatch, capsys):  # AC-235.7
    drafts(world)
    serve(monkeypatch, [])
    doc = world.doc(capsys)
    assert doc["waiting"]["group"] == "specs" and "platform token" not in doc["screen"]


def test_a_failing_token_source_is_listed_as_unavailable_and_the_rest_still_shows(world, monkeypatch, capsys):  # AC-235.7
    drafts(world)
    serve(monkeypatch, autoissue.TrackerError("GitHub refused: HTTP 502"))
    doc = world.doc(capsys)
    assert doc["waiting"]["group"] == "specs"
    failed = [u for u in doc["unavailable"] if "token" in u.get("kinds", [])]
    assert len(failed) == 1 and failed[0]["source"] == "github"


def test_the_also_waiting_line_names_platform_tokens_to_renew(world, monkeypatch, capsys):  # AC-235.7
    """Tokens are in the first group, so they only land under `Also waiting:` when a hand-built state files them elsewhere."""
    import nextscreen
    import nextstate
    world.stuck(500)
    serve(monkeypatch, [token_issue(number=7), expiring_issue("ALERTS_TOKEN", number=8)])
    state = nextstate.collect(world.repo)
    tokens = [i for i in state["items"] if i["kind"] == "token"]
    assert len(tokens) == 2 and {i["group"] for i in tokens} == {"stopped"}
    tokens[0]["group"] = tokens[1]["group"] = "release"          # shown group stays "stopped" (the stuck run)
    line = [ln for ln in nextscreen.render(state)["screen"].splitlines() if ln.startswith("Also waiting:")]
    assert line and "2 platform tokens to renew" in line[0]
    state["items"] = [i for i in state["items"] if i is not tokens[1]]
    line = [ln for ln in nextscreen.render(state)["screen"].splitlines() if ln.startswith("Also waiting:")]
    assert line and "1 platform token to renew" in line[0]


def test_next_with_a_token_changes_nothing(world, monkeypatch, capsys):  # AC-235.7
    serve(monkeypatch, [token_issue()])
    before = world.snapshot()
    world.screen(capsys)
    world.doc(capsys)
    assert world.snapshot() == before and world.writes() == []


def test_a_token_question_offers_check_again_and_later(world, monkeypatch, capsys):  # AC-235.7
    serve(monkeypatch, [token_issue()])
    doc = world.doc(capsys)
    q = question(doc, f"token:{SLUG}:GITOPS_TOKEN")
    assert q["header"] == "Token"
    assert f"GITOPS_TOKEN was rejected by GitHub (HTTP 401) in {SLUG}." in q["question"]
    assert f"gh secret set GITOPS_TOKEN -R {SLUG}" in q["question"] and q["question"].endswith("Check it again?")
    assert [o["label"] for o in q["options"]] == ["Check again", "Later"]
    assert option(q, q["options"][0]["id"])["steps"] == [f"gh workflow run {WORKFLOW} -R {SLUG}"]


def test_a_token_item_has_the_contract_shape_and_no_actions(world, monkeypatch, capsys):  # AC-235.7
    import nextquestions
    t = s.tokens()
    monkeypatch.setattr(t, "holder", lambda repo_dir=".": (SLUG, WORKFLOW))
    monkeypatch.setattr(t, "open_issues", lambda slug_, *a, **k: [expiring_issue()])
    monkeypatch.setattr(t, "now", lambda: NOW)
    items = t.waiting_items(SLUG, WORKFLOW)
    (item,) = items
    assert item["id"] == f"token:{SLUG}:GITOPS_TOKEN" and item["kind"] == "token" and item["group"] == "stopped"
    assert item["object"]["secret"] == "GITOPS_TOKEN" and item["object"]["state"] == "expiring" and item["object"]["expires"] == "2026-11-20"
    assert item["object"]["workflow"] == WORKFLOW and item["since"] == "2026-11-12T08:00:00Z"
    assert item["reason"] == "GITOPS_TOKEN expires on 2026-11-20" and item["command"] == f"gh secret set GITOPS_TOKEN -R {SLUG}"
    assert nextquestions.actions(item) == []


# ---------------- the real holder, open_issues and parse (nothing stubbed but `gh`) ----------------

def test_the_holder_of_a_platform_repo_is_the_run_store_and_cplat_tokens_yml(tmp_path, monkeypatch):  # AC-235.7
    w = World(tmp_path, monkeypatch, shape="platform")
    monkeypatch.setenv("CPLAT_RUNS_REPO", "acme/runs")
    assert s.tokens().holder(w.repo) == ("acme/runs", "cplat-tokens.yml")


def test_the_holder_of_another_shape_is_the_origin_and_tokens_yml(tmp_path, monkeypatch):  # AC-235.7
    w = World(tmp_path, monkeypatch, shape="service-python")
    monkeypatch.setenv("CPLAT_RUNS_REPO", "acme/runs")             # the run store plays no part outside the platform repo
    assert s.tokens().holder(w.repo) == (w.slug, "tokens.yml")


def fake_gh(monkeypatch, answer):
    calls = []

    def gh(args, **kw):
        calls.append(list(args))
        return answer

    monkeypatch.setattr(autoissue, "gh", gh)
    return calls


def gh_issue(number, body, *, created="2026-11-12T08:00:00Z"):
    return {"number": number, "title": f"[auto] t{number}", "url": f"https://github.com/{SLUG}/issues/{number}", "body": body,
            "createdAt": created}


def test_open_issues_lists_the_open_platform_token_issues_of_the_holder(monkeypatch):  # AC-235.7
    import json
    calls = fake_gh(monkeypatch, (0, json.dumps([]), ""))
    assert s.tokens().open_issues(SLUG) == []
    (args,) = calls
    assert args[:2] == ["issue", "list"] and args[args.index("-R") + 1] == SLUG
    assert args[args.index("--label") + 1] == "platform-token" and args[args.index("--state") + 1] == "open"
    assert set(args[args.index("--json") + 1].split(",")) >= {"number", "title", "url", "body", "createdAt"}


def test_open_issues_raises_a_tracker_error_when_the_list_cannot_be_read(monkeypatch):  # AC-235.7
    fake_gh(monkeypatch, (1, "", "HTTP 502"))
    with pytest.raises(autoissue.TrackerError):
        s.tokens().open_issues(SLUG)


def test_an_issue_without_a_secret_and_state_line_is_ignored(monkeypatch):  # AC-235.7
    import json
    good = "- secret: ALERTS_TOKEN\n- repo: o/store\n- state: rejected\n- rejected: HTTP 401, seen 2026-11-14T05:00:12Z\n"
    fake_gh(monkeypatch, (0, json.dumps([gh_issue(1, "no lines at all"), gh_issue(2, "- secret: ALERTS_TOKEN\n"),
                                         gh_issue(3, "- state: rejected\n"), gh_issue(4, good), gh_issue(5, "")]), ""))
    found = s.tokens().open_issues(SLUG)
    assert [i.number for i in found] == [4]
    assert found[0].secret == "ALERTS_TOKEN" and found[0].state == "rejected" and found[0].status == 401


@pytest.mark.parametrize("probe_args, state, expires, status", [
    ((200, 10), "expiring", dt.date(2026, 12, 16), None),
    ((401,), "rejected", None, 401),
])
def test_a_body_written_by_tokens_check_parses_back(tmp_path, monkeypatch, capsys, probe_args, state, expires, status):  # AC-235.7
    import json
    w = s.World(tmp_path, monkeypatch, capsys)
    w.component_repo()
    w.set_secret("GITOPS_TOKEN")
    w.answers[s.GITOPS] = s.probe_result(*probe_args)
    w.check("GITOPS_TOKEN")
    issue = w.one()
    fake_gh(monkeypatch, (0, json.dumps([{"number": issue.number, "title": issue.title, "url": issue.url, "body": issue.body,
                                          "createdAt": "2026-12-06T05:00:12Z"}]), ""))
    (back,) = s.tokens().open_issues(s.HOLDER)
    assert (back.secret, back.state, back.expires, back.status) == ("GITOPS_TOKEN", state, expires, status)
    assert back.holder == s.HOLDER and back.number == issue.number and back.created_at == "2026-12-06T05:00:12Z"
    if state == "rejected":
        assert back.seen == "2026-12-06T05:00:12Z"
