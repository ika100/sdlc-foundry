"""Spec 235 acceptance tests: `cplat tokens check` (AC-235.1 probe and skip, AC-235.2 to AC-235.6).

The seams `tokens.probe`, `tokens.tracker` and `tokens.now` are replaced (support_235); nothing reaches GitHub."""
import datetime as dt
import http.server
import re
import threading

import pytest

import autoissue
import support_235 as s
from changelog_support import changelog_entry
from support_235 import GITOPS, HOLDER, World, probe_result


@pytest.fixture
def w(tmp_path, monkeypatch, capsys):
    return World(tmp_path, monkeypatch, capsys)


def expiring(w, days=14, secret="GITOPS_TOKEN"):
    w.component_repo()
    w.set_secret(secret)
    w.answers[GITOPS] = probe_result(200, days)


def rejected(w, status=401):
    w.component_repo()
    w.set_secret("GITOPS_TOKEN")
    w.answers[GITOPS] = probe_result(status)


# ---------------- AC-235.1: the request, the skip ----------------

def test_one_request_per_secret_against_the_repo_the_token_must_reach(w):  # AC-235.1
    w.gitops_repo([("zeta", ("acme/z-api",)), ("alpha", ("acme/a-api", "acme/a-web"))])
    w.set_secret("SERVICE_REPOS_READ_TOKEN", "ALERTS_TOKEN")
    w.answers["acme/a-api"] = probe_result(200)
    code, out = w.check("SERVICE_REPOS_READ_TOKEN", "ALERTS_TOKEN")
    assert code == 0, out
    assert w.probes == [(s.VALUES["SERVICE_REPOS_READ_TOKEN"], "acme/a-api"), (s.VALUES["ALERTS_TOKEN"], "acme/a-api")]
    assert "SERVICE_REPOS_READ_TOKEN: accepted by GitHub, no expiry" in out
    assert "ALERTS_TOKEN: accepted by GitHub, no expiry" in out
    assert w.tr.writes() == []


def test_the_gitops_token_is_checked_against_the_first_gitops_app(w):  # AC-235.1
    w.component_repo()
    w.set_secret("GITOPS_TOKEN")
    w.answers[GITOPS] = probe_result(200)
    code, out = w.check("GITOPS_TOKEN")
    assert code == 0 and w.probes == [(s.VALUES["GITOPS_TOKEN"], GITOPS)]


def test_the_systems_token_is_checked_against_the_first_system_by_name(w):  # AC-235.1
    w.cluster_repo({"beta": "https://github.com/acme/beta-gitops.git", "alpha": "acme/alpha-gitops"})
    w.set_secret("SYSTEMS_TOKEN")
    w.answers["acme/alpha-gitops"] = probe_result(200)
    code, out = w.check("SYSTEMS_TOKEN")
    assert code == 0 and w.probes == [(s.VALUES["SYSTEMS_TOKEN"], "acme/alpha-gitops")]


def test_the_retro_token_is_checked_against_the_run_store_itself(w):  # AC-235.1
    w.set_secret("RETRO_GH_TOKEN")
    w.answers["acme/runs"] = probe_result(200, 30)
    code, out = w.check("RETRO_GH_TOKEN", repo="acme/runs")
    assert code == 0 and w.probes == [(s.VALUES["RETRO_GH_TOKEN"], "acme/runs")]
    assert "RETRO_GH_TOKEN: accepted by GitHub, valid until 2027-01-05 (30 days left)" in out


def test_a_secret_that_is_not_set_is_skipped_with_a_notice_and_files_nothing(w):  # AC-235.1
    w.component_repo()
    code, out = w.check("GITOPS_TOKEN")
    assert code == 0
    assert f"::notice::GITOPS_TOKEN is not set in {HOLDER}; skipped (cplat platform doctor reports missing secrets)" in out
    assert w.probes == [] and w.tr.writes() == []


def test_an_empty_secret_counts_as_not_set(w):  # AC-235.1
    w.component_repo()
    w.mp.setenv("GITOPS_TOKEN", "")
    code, out = w.check("GITOPS_TOKEN")
    assert code == 0 and "::notice::GITOPS_TOKEN is not set" in out and w.probes == []


def test_a_secret_without_a_target_is_skipped_with_a_notice(w):  # AC-235.1
    w.set_secret("GITOPS_TOKEN")           # no .platform-app.yml
    code, out = w.check("GITOPS_TOKEN")
    assert code == 0
    assert re.search(r"::notice::GITOPS_TOKEN: no repo to check it against \(.+\); skipped", out)
    assert w.probes == [] and w.tr.writes() == []


def test_unknown_secret_and_missing_holder_exit_2(w, monkeypatch):  # AC-235.1
    code, out = w.check("NOT_A_PLATFORM_TOKEN")
    assert code == 2 and w.probes == []
    monkeypatch.delenv("GITHUB_REPOSITORY")
    t = s.tokens()
    monkeypatch.setattr(t, "tracker", lambda *a, **k: w.tr)
    w.capsys.readouterr()
    code = t.main(["check", "--secret", "GITOPS_TOKEN", "--repo-dir", str(w.tmp / "no-git-here")])
    assert code == 2


def test_the_holder_defaults_to_github_repository(w):  # AC-235.1
    expiring(w, 3)
    t = s.tokens()
    w.capsys.readouterr()
    code = t.main(["check", "--secret", "GITOPS_TOKEN", "--repo-dir", str(w.repo_dir)])
    assert code == 0 and w.titles(HOLDER)


def test_the_registry_texts_are_the_contract(w):  # AC-235.1
    t = s.tokens()
    holder = HOLDER
    assert t.needs("GITOPS_TOKEN", holder) == "create a fine-grained token with Contents read and write on the gitops-app repo"
    assert t.needs("SERVICE_REPOS_READ_TOKEN", holder) == "create a fine-grained token with Contents: read on every component repo in system.yaml"
    assert t.needs("ALERTS_TOKEN", holder) == "create a fine-grained token with Issues: read and write on every component repo in system.yaml"
    assert t.needs("SYSTEMS_TOKEN", holder) == "create a fine-grained token with Contents: read on every system repo in cluster.yaml"
    retro = t.needs("RETRO_GH_TOKEN", holder)
    assert retro.startswith("create a fine-grained token with Issues: read and write on ") and f"Contents: read and write on {holder}" in retro
    assert set(t.SECRETS) == {"GITOPS_TOKEN", "SERVICE_REPOS_READ_TOKEN", "ALERTS_TOKEN", "SYSTEMS_TOKEN", "RETRO_GH_TOKEN"}
    assert t.fix("GITOPS_TOKEN", holder) == f"{t.needs('GITOPS_TOKEN', holder)}, then: gh secret set GITOPS_TOKEN -R {holder}"


def test_the_changelog_names_the_token_check(w):  # AC-235.1
    assert changelog_entry(re.compile(r"(?s)(?=.*(spec 235|specs/235-))(?=.*platform-token|.*token check|.*expir)"))


# ---------------- the probe itself ----------------

class _Server:
    def __init__(self, status=200, headers=None, redirect=False):
        self.requests = []
        outer = self

        class H(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                outer.requests.append((self.path, self.headers.get("Authorization", ""), self.headers.get("Accept", "")))
                if redirect and self.path.startswith("/repos/"):
                    self.send_response(302)
                    self.send_header("Location", f"http://127.0.0.1:{outer.port}/elsewhere")
                    self.end_headers()
                    return
                body = b"{}"
                self.send_response(status)
                for k, v in (headers or {}).items():
                    self.send_header(k, v)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *a):
                pass

        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.server.shutdown()
        self.server.server_close()


@pytest.mark.parametrize("header, day", [
    ("2026-12-20 10:00:00 UTC", dt.date(2026, 12, 20)),
    ("2026-12-20 23:30:00 -0500", dt.date(2026, 12, 21)),
])
def test_the_probe_reads_the_expiry_header_as_a_utc_date(monkeypatch, header, day):  # AC-235.2
    t = s.tokens()
    with _Server(200, {"GitHub-Authentication-Token-Expiration": header}) as srv:
        monkeypatch.setenv("GITHUB_API_URL", f"http://127.0.0.1:{srv.port}")
        p = t.probe("tok-value-1", "acme/shop-gitops")
    assert p.status == 200 and p.expires == day and not p.rate_limited
    ((path, auth, accept),) = srv.requests
    assert path == "/repos/acme/shop-gitops" and auth == "Bearer tok-value-1" and "json" in accept


def test_no_expiry_header_means_no_expiry(monkeypatch):  # AC-235.2
    t = s.tokens()
    with _Server(200) as srv:
        monkeypatch.setenv("GITHUB_API_URL", f"http://127.0.0.1:{srv.port}")
        p = t.probe("tok-value-1", "acme/shop-gitops")
    assert p.status == 200 and p.expires is None


def test_the_probe_does_not_follow_redirects_and_reports_a_401(monkeypatch):  # AC-235.3
    t = s.tokens()
    with _Server(redirect=True) as srv:
        monkeypatch.setenv("GITHUB_API_URL", f"http://127.0.0.1:{srv.port}")
        p = t.probe("tok-value-1", "acme/shop-gitops")
        assert p.status == 302 and len(srv.requests) == 1
    with _Server(401) as srv:
        monkeypatch.setenv("GITHUB_API_URL", f"http://127.0.0.1:{srv.port}")
        assert t.probe("tok-value-1", "acme/shop-gitops").status == 401


@pytest.mark.parametrize("headers", [{"x-ratelimit-remaining": "0"}, {"retry-after": "30"}])
def test_the_probe_marks_a_rate_limited_403(monkeypatch, headers):  # AC-235.3
    t = s.tokens()
    with _Server(403, headers) as srv:
        monkeypatch.setenv("GITHUB_API_URL", f"http://127.0.0.1:{srv.port}")
        p = t.probe("tok-value-1", "acme/shop-gitops")
    assert p.status == 403 and p.rate_limited


def test_the_probe_reports_a_network_error_without_raising(monkeypatch):  # AC-235.3
    t = s.tokens()
    monkeypatch.setenv("GITHUB_API_URL", "http://127.0.0.1:9")
    p = t.probe("tok-value-1", "acme/shop-gitops", timeout=2.0)
    assert p.status is None and p.error


# ---------------- AC-235.2: expiring ----------------

def test_a_token_that_expires_in_14_days_gets_one_issue_and_a_green_run(w):  # AC-235.2
    expiring(w, 14)
    code, out = w.check("GITOPS_TOKEN")
    assert code == 0
    assert w.titles() == ["[auto] GITOPS_TOKEN expires on 2026-12-20"]
    issue = w.one()
    assert "::warning::GITOPS_TOKEN expires on 2026-12-20 (14 days left)" in out
    assert f"issue: {issue.url} new" in out


def test_a_token_that_expires_in_15_days_files_nothing(w):  # AC-235.2
    expiring(w, 15)
    code, out = w.check("GITOPS_TOKEN")
    assert code == 0 and w.tr.writes() == []
    assert "GITOPS_TOKEN: accepted by GitHub, valid until 2026-12-21 (15 days left)" in out


def test_a_token_that_expires_today_or_yesterday_is_expiring(w):  # AC-235.2
    expiring(w, 0)
    code, out = w.check("GITOPS_TOKEN")
    assert code == 0 and w.titles() == ["[auto] GITOPS_TOKEN expires on 2026-12-06"]


def test_a_token_whose_expiry_date_is_past_is_expiring(w):  # AC-235.2
    expiring(w, -1)                                         # negative days_left, still accepted (2xx)
    code, out = w.check("GITOPS_TOKEN")
    assert code == 0 and w.titles() == ["[auto] GITOPS_TOKEN expires on 2026-12-05"]
    assert "::warning::GITOPS_TOKEN expires on 2026-12-05" in out


def test_a_near_expiry_with_a_404_is_expiring_not_unknown(w):  # AC-235.2
    w.component_repo()
    w.set_secret("GITOPS_TOKEN")
    w.answers[GITOPS] = probe_result(404, 3)
    code, out = w.check("GITOPS_TOKEN")
    assert code == 0 and w.titles() == ["[auto] GITOPS_TOKEN expires on 2026-12-09"]


def test_a_token_issue_is_filed_in_the_holding_repo_only(w):  # AC-235.2
    expiring(w, 5)
    w.check("GITOPS_TOKEN")
    assert set(w.tr.issues) == {HOLDER}


# ---------------- AC-235.3: rejected ----------------

@pytest.mark.parametrize("status", [401, 403])
def test_a_rejected_token_gets_an_issue_at_once_and_a_red_run(w, status):  # AC-235.3
    rejected(w, status)
    code, out = w.check("GITOPS_TOKEN")
    assert code == 1
    assert w.titles() == [f"[auto] GITOPS_TOKEN was rejected by GitHub (HTTP {status})"]
    assert f"::error::GITOPS_TOKEN was rejected by GitHub (expired or invalid): renew it with gh secret set GITOPS_TOKEN -R {HOLDER}" in out
    assert f"issue: {w.one().url} new" in out


def test_a_rejection_wins_over_an_expiry_date(w):  # AC-235.3
    w.component_repo()
    w.set_secret("GITOPS_TOKEN")
    w.answers[GITOPS] = probe_result(401, 30)
    code, _ = w.check("GITOPS_TOKEN")
    assert code == 1 and w.titles() == ["[auto] GITOPS_TOKEN was rejected by GitHub (HTTP 401)"]


@pytest.mark.parametrize("answer", [
    dict(status=403, rate_limited=True), dict(status=429, rate_limited=True), dict(status=404), dict(status=500),
    dict(status=502), dict(status=None, error="timed out"),
])
def test_an_unknown_answer_changes_nothing(w, answer):  # AC-235.3
    w.component_repo()
    w.set_secret("GITOPS_TOKEN")
    w.answers[GITOPS] = probe_result(**answer)
    code, out = w.check("GITOPS_TOKEN")
    assert code == 0 and w.tr.writes() == []
    assert f"::warning::GITOPS_TOKEN: GitHub answered " in out and f"for {GITOPS}; no issue changed" in out


def test_an_unknown_answer_leaves_an_open_issue_alone(w):  # AC-235.3
    rejected(w)
    w.check("GITOPS_TOKEN")
    before = list(w.tr.calls)
    w.answers[GITOPS] = probe_result(500)
    code, _ = w.check("GITOPS_TOKEN")
    assert code == 0 and w.tr.writes() == [c for c in before if c[0] in ("create", "comment", "close", "reopen", "edit")]
    assert len(w.tr.open_ones()) == 1


def test_a_failure_to_write_the_issue_is_red(w):  # AC-235.3
    expiring(w, 3)

    def refuse(*a, **k):
        raise autoissue.TrackerError("GitHub refused: HTTP 403: Resource not accessible by integration")

    w.mp.setattr(w.tr, "create", refuse)
    code, out = w.check("GITOPS_TOKEN")
    assert code == 1 and "::error::GITOPS_TOKEN: the token issue could not be written: " in out


# ---------------- AC-235.4: one issue per secret ----------------

def test_the_same_problem_twice_files_one_issue_and_no_comment(w):  # AC-235.4
    expiring(w, 10)
    w.check("GITOPS_TOKEN")
    code, out = w.check("GITOPS_TOKEN")
    assert code == 0 and len(w.tr.issues[HOLDER]) == 1
    assert len(w.tr.created()) == 1 and w.tr.commented() == []
    assert f"issue: {w.one().url} unchanged" in out or f"issue: {w.one().url} updated" in out


def test_the_title_and_body_follow_the_current_state_and_a_changed_state_gets_one_comment(w):  # AC-235.4
    expiring(w, 10)
    w.check("GITOPS_TOKEN")
    w.answers[GITOPS] = probe_result(200, 4)                # another expiry date
    w.check("GITOPS_TOKEN")
    issue = w.one()
    assert issue.title == "[auto] GITOPS_TOKEN expires on 2026-12-10" and "2026-12-10 (4 days left)" in issue.body
    assert w.comments(issue) == ["State changed: GITOPS_TOKEN expires on 2026-12-10"]
    w.answers[GITOPS] = probe_result(401)                   # expiring -> rejected
    code, out = w.check("GITOPS_TOKEN")
    issue = w.one()
    assert code == 1 and issue.title == "[auto] GITOPS_TOKEN was rejected by GitHub (HTTP 401)" and "HTTP 401" in issue.body
    assert w.comments(issue)[-1] == "State changed: GITOPS_TOKEN was rejected by GitHub (HTTP 401)" and len(w.comments(issue)) == 2
    assert len(w.tr.issues[HOLDER]) == 1


def test_rejected_to_expiring_is_a_state_change_with_one_comment(w):  # AC-235.4
    rejected(w)
    w.check("GITOPS_TOKEN")
    w.answers[GITOPS] = probe_result(200, 5)
    code, out = w.check("GITOPS_TOKEN")
    issue = w.one()
    assert code == 0 and issue.title == "[auto] GITOPS_TOKEN expires on 2026-12-11"
    assert w.comments(issue) == ["State changed: GITOPS_TOKEN expires on 2026-12-11"]
    assert len(w.tr.issues[HOLDER]) == 1


def test_a_401_turning_into_a_403_is_a_state_change_with_one_comment(w):  # AC-235.4
    rejected(w, 401)
    w.check("GITOPS_TOKEN")
    w.answers[GITOPS] = probe_result(403)
    code, out = w.check("GITOPS_TOKEN")
    issue = w.one()
    assert code == 1 and issue.title == "[auto] GITOPS_TOKEN was rejected by GitHub (HTTP 403)"
    assert w.comments(issue) == ["State changed: GITOPS_TOKEN was rejected by GitHub (HTTP 403)"]


def test_an_unchanged_state_updates_the_seen_time_but_adds_no_comment(w):  # AC-235.4
    rejected(w)
    w.check("GITOPS_TOKEN")
    later = s.NOW + dt.timedelta(days=1)
    t = s.tokens()
    w.mp.setattr(t, "now", lambda: later)
    w.check("GITOPS_TOKEN")
    issue = w.one()
    assert w.comments(issue) == [] and "2026-12-07T05:00:12Z" in issue.body


def test_each_issue_carries_the_signature_of_repo_and_secret_and_the_label(w):  # AC-235.4
    w.component_repo()
    w.set_secret("GITOPS_TOKEN")
    w.answers[GITOPS] = probe_result(200, 3)
    w.check("GITOPS_TOKEN")
    issue = w.one()
    assert s.signature_line(issue.body) == autoissue.raw_signature("token", HOLDER, "GITOPS_TOKEN")
    assert "platform-token" in issue.labels and "triage" not in issue.labels
    assert issue.body.rstrip().splitlines()[-1].startswith("Signature: token:")


def test_two_secrets_get_two_issues_with_different_signatures(w):  # AC-235.4
    w.gitops_repo([("shop", ("acme/shop-api",))])
    w.set_secret("SERVICE_REPOS_READ_TOKEN", "ALERTS_TOKEN")
    w.answers["acme/shop-api"] = lambda token: probe_result(401) if token == s.VALUES["ALERTS_TOKEN"] else probe_result(200, 2)
    code, out = w.check("SERVICE_REPOS_READ_TOKEN", "ALERTS_TOKEN")
    assert code == 1
    assert sorted(w.titles()) == ["[auto] ALERTS_TOKEN was rejected by GitHub (HTTP 401)", "[auto] SERVICE_REPOS_READ_TOKEN expires on 2026-12-08"]
    assert len({s.signature_line(i.body) for i in w.tr.issues[HOLDER]}) == 2


def test_the_signature_differs_by_repo(w):  # AC-235.4
    assert autoissue.raw_signature("token", "acme/a", "GITOPS_TOKEN") != autoissue.raw_signature("token", "acme/b", "GITOPS_TOKEN")
    assert re.fullmatch(r"token:[0-9a-f]{16}", autoissue.raw_signature("token", "acme/a", "GITOPS_TOKEN"))


def test_several_open_issues_keep_the_oldest_and_close_the_others(w):  # AC-235.4
    expiring(w, 10)
    w.check("GITOPS_TOKEN")
    first = w.one()
    dup = w.tr.add(HOLDER, title=first.title, body=first.body, labels=list(first.labels))
    code, _ = w.check("GITOPS_TOKEN")
    assert code == 0
    assert [i.number for i in w.tr.open_ones()] == [first.number]
    assert w.comments(dup) == [f"Duplicate of #{first.number}."] and dup.state == "closed"


# ---------------- AC-235.5: renewed ----------------

@pytest.mark.parametrize("answer, comment", [
    (dict(days=None), "Renewed: GITOPS_TOKEN has no expiry"),
    (dict(days=30), "Renewed: GITOPS_TOKEN is valid until 2027-01-05"),
    (dict(days=15), "Renewed: GITOPS_TOKEN is valid until 2026-12-21"),
])
def test_a_renewed_token_comments_once_and_closes_the_issue(w, answer, comment):  # AC-235.5
    rejected(w)
    w.check("GITOPS_TOKEN")
    issue = w.one()
    w.answers[GITOPS] = probe_result(200, answer["days"])
    code, out = w.check("GITOPS_TOKEN")
    assert code == 0
    assert w.comments(issue) == [comment] and issue.state == "closed" and w.tr.open_ones() == []
    assert f"GITOPS_TOKEN: renewed; closed {issue.url}" in out


def test_an_expiring_token_issue_is_closed_by_a_renewal_too(w):  # AC-235.5
    expiring(w, 5)
    w.check("GITOPS_TOKEN")
    w.answers[GITOPS] = probe_result(200, 365)
    code, _ = w.check("GITOPS_TOKEN")
    assert code == 0 and w.tr.open_ones() == []


def test_an_accepted_token_without_an_issue_writes_nothing(w):  # AC-235.5
    w.component_repo()
    w.set_secret("GITOPS_TOKEN")
    w.answers[GITOPS] = probe_result(200, 90)
    code, _ = w.check("GITOPS_TOKEN")
    assert code == 0 and w.tr.writes() == []


def test_a_still_expiring_token_is_not_closed(w):  # AC-235.5
    expiring(w, 14)
    w.check("GITOPS_TOKEN")
    w.check("GITOPS_TOKEN")
    assert len(w.tr.open_ones()) == 1 and w.tr.of("close") == []


# ---------------- AC-235.6: what the issue says, and never a value ----------------

def test_the_issue_names_the_secret_repo_state_needs_and_the_command(w):  # AC-235.6
    expiring(w, 14)
    w.check("GITOPS_TOKEN")
    body = w.one().body
    t = s.tokens()
    assert "GITOPS_TOKEN" in body and HOLDER in body
    assert "2026-12-20" in body and "14 days left" in body
    assert t.needs("GITOPS_TOKEN", HOLDER) in body
    assert f"gh secret set GITOPS_TOKEN -R {HOLDER}" in body
    assert GITOPS in body                                            # what it was checked against


def test_a_rejected_issue_names_the_status_and_when_it_was_seen(w):  # AC-235.6
    rejected(w)
    w.check("GITOPS_TOKEN")
    body = w.one().body
    assert "HTTP 401" in body and "2026-12-06T05:00:12Z" in body
    assert f"gh secret set GITOPS_TOKEN -R {HOLDER}" in body and "GITOPS_TOKEN" in body


@pytest.mark.parametrize("secret, setup, target, holder", [
    ("GITOPS_TOKEN", "component", GITOPS, HOLDER),
    ("SYSTEMS_TOKEN", "cluster", "acme/alpha-gitops", "acme/home"),
    ("RETRO_GH_TOKEN", None, "acme/runs", "acme/runs"),
])
def test_every_secrets_issue_has_its_own_needs_and_command(w, secret, setup, target, holder):  # AC-235.6
    if setup == "component":
        w.component_repo()
    elif setup == "cluster":
        w.cluster_repo({"alpha": "acme/alpha-gitops"})
    w.set_secret(secret)
    w.answers[target] = probe_result(200, 2)
    w.check(secret, repo=holder)
    body = w.one(holder).body
    assert s.tokens().needs(secret, holder) in body and f"gh secret set {secret} -R {holder}" in body


def test_no_token_value_or_part_of_one_is_written_anywhere(w):  # AC-235.6
    w.gitops_repo([("shop", ("acme/shop-api",))])
    w.set_secret("SERVICE_REPOS_READ_TOKEN", "ALERTS_TOKEN")
    w.answers["acme/shop-api"] = lambda token: probe_result(401) if token == s.VALUES["ALERTS_TOKEN"] else probe_result(200, 2)
    code, out = w.check("SERVICE_REPOS_READ_TOKEN", "ALERTS_TOKEN")
    w.answers["acme/shop-api"] = probe_result(200, 1)       # a state change: comments and edits
    _, out2 = w.check("SERVICE_REPOS_READ_TOKEN", "ALERTS_TOKEN")
    w.answers["acme/shop-api"] = probe_result(200)           # a renewal: comment and close
    _, out3 = w.check("SERVICE_REPOS_READ_TOKEN", "ALERTS_TOKEN")
    assert w.tr.of("comment") and w.tr.of("edit")
    w.no_value_anywhere(out + out2 + out3)


def test_a_probe_error_text_never_leaks_the_token(w):  # AC-235.6
    w.component_repo()
    w.set_secret("GITOPS_TOKEN")
    leak = f"connection reset while sending Bearer {s.VALUES['GITOPS_TOKEN']}"
    w.answers[GITOPS] = probe_result(None, error=leak)
    code, out = w.check("GITOPS_TOKEN")
    w.no_value_anywhere(out)
    # states that write an issue (rejected, then expiring: create, edit, comment) with the error text on the probe
    w.answers[GITOPS] = probe_result(401, error=leak)
    code, out2 = w.check("GITOPS_TOKEN")
    assert code == 1 and w.one()
    w.answers[GITOPS] = probe_result(200, 3, error=leak)
    _, out3 = w.check("GITOPS_TOKEN")
    assert w.tr.of("create") and w.tr.of("edit") and w.tr.of("comment")
    w.no_value_anywhere(out + out2 + out3)
