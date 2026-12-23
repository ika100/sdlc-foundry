"""Spec 243 acceptance tests: the doctor's delivery rows (AC-243.2 to AC-243.5, guard AC-243.7).

The seams of `doctor_delivery` (now, last_run, run_log, listed, is_private, org_plan, store_workflow) are replaced
(support_243); nothing reaches GitHub. `doctor_delivery.apply(rows, repo)` is the contract's entry point."""
from pathlib import Path

import pytest

import support_243 as s
from changelog_support import changelog_entry
from support_243 import FRESH, OLD, SECRET, SECRET_ROW, SLUG, Seams, log_of, make_repo, old_row, row_of

DELIVERY_FIX = (f"set it as a repo secret (gh secret set {SECRET} -R {SLUG}) or an environment secret, or move the "
                "organization to a paid plan when it is an organization secret on a private repo")


# ---------------- AC-243.2: set but not delivered ----------------

def test_a_secret_the_last_run_did_not_deliver_fails_with_the_fix(tmp_path, monkeypatch):  # AC-243.2
    repo = make_repo(tmp_path)
    w = Seams(monkeypatch, run=(FRESH, log_of((SECRET, "not delivered"))))
    row = row_of(w.apply(repo, [old_row()]), SECRET_ROW)
    assert row["status"] == "fail"
    assert row["detail"] == "set but not delivered to workflows (checked 2026-12-10)"
    assert row["fix"] == DELIVERY_FIX
    assert row["delivery"]["state"] == "not_delivered" and row["delivery"]["checked"] == "2026-12-10"


@pytest.mark.parametrize("where", [{"repo"}, {"environment"}, {"organization"}, {"repo", "organization"}])
def test_not_delivered_fails_wherever_the_api_lists_the_secret(tmp_path, monkeypatch, where):  # AC-243.2
    repo = make_repo(tmp_path)
    w = Seams(monkeypatch, run=(FRESH, log_of((SECRET, "not delivered"))), listed={"secret": {SECRET: where}})
    row = row_of(w.apply(repo, [old_row()]), SECRET_ROW)
    assert row["status"] == "fail" and row["detail"].startswith("set but not delivered to workflows")
    assert set(row["delivery"]["set_in"]) == where


def test_a_run_of_exactly_seven_days_still_counts(tmp_path, monkeypatch):  # AC-243.2
    repo = make_repo(tmp_path)
    w = Seams(monkeypatch, run=("2026-12-04T12:00:00Z", log_of((SECRET, "not delivered"))))
    row = row_of(w.apply(repo, [old_row()]), SECRET_ROW)
    assert row["status"] == "fail" and row["detail"].endswith("(checked 2026-12-04)")


def test_the_last_matching_line_of_the_log_wins(tmp_path, monkeypatch):  # AC-243.2
    repo = make_repo(tmp_path)
    log = log_of((SECRET, "delivered"), (SECRET, "not delivered"))
    row = row_of(Seams(monkeypatch, run=(FRESH, log)).apply(repo, [old_row()]), SECRET_ROW)
    assert row["status"] == "fail"


def test_a_variable_the_last_run_did_not_deliver_fails_with_the_variable_fix(tmp_path, monkeypatch):  # AC-243.2
    repo = make_repo(tmp_path, host="ghe.example.com")
    w = Seams(monkeypatch, run=(FRESH, log_of((SECRET, "delivered"), ("CI_RUNNER", "not delivered"))),
              listed={"secret": {SECRET: {"repo"}}, "variable": {"CI_RUNNER": {"organization"}}})
    row = row_of(w.apply(repo, [old_row(), old_row("variable CI_RUNNER")]), "variable CI_RUNNER")
    assert row["status"] == "fail" and row["detail"] == "set but not delivered to workflows (checked 2026-12-10)"
    assert row["fix"] == ("set it as a repo variable (gh variable set CI_RUNNER -R acme/shop-gitops --body <value>) or an "
                          "environment variable, or move the organization to a paid plan when it is an organization "
                          "variable on a private repo")


def test_the_changelog_has_a_fragment_for_the_delivery_check():  # AC-243.2
    fragments = list((Path(__file__).resolve().parents[2] / "docs" / "changelog.d").glob("243-*.added.md"))
    assert fragments or changelog_entry("specs/243-")        # released: the paragraph links the spec


# ---------------- AC-243.3: delivered ----------------

def test_a_delivered_secret_is_ok(tmp_path, monkeypatch):  # AC-243.3
    repo = make_repo(tmp_path)
    w = Seams(monkeypatch, run=(FRESH, log_of((SECRET, "delivered"))))
    row = row_of(w.apply(repo, [old_row()]), SECRET_ROW)
    assert row["status"] == "ok" and row["fix"] is None
    assert row["detail"] == "delivered to workflows (checked 2026-12-10)"
    assert row["delivery"] == {"kind": "secret", "name": SECRET, "repo": SLUG, "state": "delivered",
                               "checked": "2026-12-10", "set_in": ["repo"]}


def test_a_delivered_variable_says_variable(tmp_path, monkeypatch):  # AC-243.3
    repo = make_repo(tmp_path, host="ghe.example.com")
    w = Seams(monkeypatch, run=(FRESH, log_of((SECRET, "delivered"), ("CI_RUNNER", "delivered"))),
              listed={"secret": {SECRET: {"repo"}}, "variable": {"CI_RUNNER": {"organization"}}})
    rows = w.apply(repo, [old_row(), old_row("variable CI_RUNNER")])
    row = row_of(rows, "variable CI_RUNNER")
    assert row["status"] == "ok" and row["detail"] == "delivered to workflows (checked 2026-12-10)"
    assert row["delivery"]["kind"] == "variable"


def test_an_organization_secret_the_run_saw_is_ok_even_on_a_free_private_repo(tmp_path, monkeypatch):  # AC-243.3
    repo = make_repo(tmp_path)
    w = Seams(monkeypatch, run=(FRESH, log_of((SECRET, "delivered"))), listed={"secret": {SECRET: {"organization"}}})
    assert row_of(w.apply(repo, [old_row()]), SECRET_ROW)["status"] == "ok"


def test_a_name_without_a_row_so_far_gets_one_appended(tmp_path, monkeypatch):  # AC-243.3
    repo = make_repo(tmp_path)
    w = Seams(monkeypatch, run=(FRESH, log_of((SECRET, "delivered"))))
    rows = w.apply(repo, [{"status": "ok", "name": "tool git", "detail": "ok", "fix": None}])
    assert [r["name"] for r in rows] == ["tool git", SECRET_ROW]


# ---------------- AC-243.4: organization secret on a private free repo ----------------

def test_an_organization_secret_on_a_free_private_repo_fails_without_a_run(tmp_path, monkeypatch):  # AC-243.4
    repo = make_repo(tmp_path)
    w = Seams(monkeypatch, run=None, listed={"secret": {SECRET: {"organization"}}}, private=True, plan="free")
    row = row_of(w.apply(repo, [old_row()]), SECRET_ROW)
    assert row["status"] == "fail"
    assert row["detail"] == "organization secret on a private repo; GitHub Free does not deliver it"
    assert row["fix"] == DELIVERY_FIX
    assert row["delivery"]["state"] == "org_dropped"


def test_an_old_run_result_does_not_stop_the_free_plan_verdict(tmp_path, monkeypatch):  # AC-243.4
    repo = make_repo(tmp_path)
    w = Seams(monkeypatch, run=(OLD, log_of((SECRET, "delivered"))), listed={"secret": {SECRET: {"organization"}}})
    row = row_of(w.apply(repo, [old_row()]), SECRET_ROW)
    assert row["status"] == "fail" and "GitHub Free does not deliver it" in row["detail"]


@pytest.mark.parametrize("private, plan, also_repo", [
    (False, "free", False),          # a public repo receives it
    (True, "team", False),           # a paid plan receives it
    (True, "free", True),            # it is also a repo secret
])
def test_the_free_plan_verdict_needs_all_of_its_conditions(tmp_path, monkeypatch, private, plan, also_repo):  # AC-243.4
    repo = make_repo(tmp_path)
    where = {"organization", "repo"} if also_repo else {"organization"}
    w = Seams(monkeypatch, run=None, listed={"secret": {SECRET: where}}, private=private, plan=plan)
    row = row_of(w.apply(repo, [old_row()]), SECRET_ROW)
    assert row["status"] == "warn" and "GitHub Free" not in row["detail"]


# ---------------- AC-243.5: set, delivery unknown ----------------

def unchecked(row, since):
    assert row["status"] == "warn"
    assert row["detail"] == f"set; delivery not checked since {since}"
    assert row["delivery"]["state"] == "unchecked"


def test_never_run_warns_with_the_workflow_run_command(tmp_path, monkeypatch):  # AC-243.5
    repo = make_repo(tmp_path)
    row = row_of(Seams(monkeypatch, run=None).apply(repo, [old_row()]), SECRET_ROW)
    unchecked(row, "never")
    assert row["fix"] == f"gh workflow run tokens -R {SLUG}"
    assert row["delivery"]["checked"] is None


def test_an_older_run_names_its_date(tmp_path, monkeypatch):  # AC-243.5
    repo = make_repo(tmp_path)
    row = row_of(Seams(monkeypatch, run=(OLD, log_of((SECRET, "not delivered")))).apply(repo, [old_row()]), SECRET_ROW)
    unchecked(row, "2026-11-20")
    assert row["fix"] == f"gh workflow run tokens -R {SLUG}"


def test_an_unreadable_log_counts_as_no_result(tmp_path, monkeypatch):  # AC-243.5
    repo = make_repo(tmp_path)
    w = Seams(monkeypatch, run=(FRESH, "unused"), run_log_none=True)
    unchecked(row_of(w.apply(repo, [old_row()]), SECRET_ROW), "never")


def test_a_log_that_does_not_name_the_secret_counts_as_no_result(tmp_path, monkeypatch):  # AC-243.5
    repo = make_repo(tmp_path)
    w = Seams(monkeypatch, run=(FRESH, log_of(("ALERTS_TOKEN", "delivered"))))
    unchecked(row_of(w.apply(repo, [old_row()]), SECRET_ROW), "never")


def test_an_unknown_plan_is_not_assumed_free(tmp_path, monkeypatch):  # AC-243.5
    repo = make_repo(tmp_path)
    w = Seams(monkeypatch, run=None, listed={"secret": {SECRET: {"organization"}}}, plan=None)
    unchecked(row_of(w.apply(repo, [old_row()]), SECRET_ROW), "never")


@pytest.mark.parametrize("workflow", ["missing", "old"])
def test_a_repo_without_the_delivery_workflow_is_told_to_update(tmp_path, monkeypatch, workflow):  # AC-243.5
    repo = make_repo(tmp_path, workflow=workflow)
    row = row_of(Seams(monkeypatch, run=None).apply(repo, [old_row()]), SECRET_ROW)
    unchecked(row, "never")
    assert row["fix"] == "/platform:update"


def test_the_run_store_fix_replaces_the_asset_when_its_workflow_has_no_delivery_line(tmp_path, monkeypatch):  # AC-243.5
    repo = make_repo(tmp_path, shape="none")
    w = Seams(monkeypatch, run=None, store="name: tokens\njobs: {}\n",
              listed={"secret": {"RETRO_GH_TOKEN": {"repo"}}})
    monkeypatch.setenv("CPLAT_RUNS_REPO", "acme/sdlc-runs")  # after Seams, which clears it
    row = row_of(w.apply(repo, []), "secret RETRO_GH_TOKEN")
    assert row["status"] == "warn" and row["detail"] == "set; delivery not checked since never"
    assert "scripts/cplat/assets/workflows/cplat-tokens.yml" in row["fix"] and "acme/sdlc-runs" in row["fix"]


def test_a_variable_with_no_fresh_verdict_warns(tmp_path, monkeypatch):  # AC-243.5
    repo = make_repo(tmp_path, host="ghe.example.com")
    w = Seams(monkeypatch, run=(OLD, log_of(("CI_RUNNER", "delivered"))),
              listed={"secret": {}, "variable": {"CI_RUNNER": {"repo"}}})
    row = row_of(w.apply(repo, [old_row("variable CI_RUNNER")]), "variable CI_RUNNER")
    unchecked(row, "2026-11-20")
    assert row["fix"] == f"gh workflow run tokens -R {SLUG}" and row["delivery"]["kind"] == "variable"


def test_the_doctor_reads_one_run_and_one_log_per_holder_and_starts_nothing(tmp_path, monkeypatch):  # AC-243.5
    import subprocess
    repo = make_repo(tmp_path, host="ghe.example.com")
    w = Seams(monkeypatch, run=(FRESH, log_of((SECRET, "delivered"), ("CI_RUNNER", "delivered"))),
              listed={"secret": {SECRET: {"repo"}}, "variable": {"CI_RUNNER": {"repo"}}})
    real_run, real_popen = subprocess.run, subprocess.Popen

    def no_gh(real):
        def guarded(cmd, *a, **k):
            argv = cmd if isinstance(cmd, (list, tuple)) else [cmd]
            if str(argv[0]).split("/")[-1] == "gh":
                pytest.fail(f"the doctor called gh: {argv}")
            return real(cmd, *a, **k)
        return guarded
    monkeypatch.setattr(subprocess, "run", no_gh(real_run))
    monkeypatch.setattr(subprocess, "Popen", no_gh(real_popen))
    w.apply(repo, [old_row(), old_row("variable CI_RUNNER")])
    assert w.count("last_run") == 1 and w.count("run_log") == 1
    assert {c[1] for c in w.calls if c[0] == "last_run"} == {SLUG}


def test_free_plan_lookups_run_only_when_the_verdict_is_possible(tmp_path, monkeypatch):  # AC-243.5
    repo = make_repo(tmp_path)
    w = Seams(monkeypatch, run=(FRESH, log_of((SECRET, "delivered"))))
    w.apply(repo, [old_row()])
    assert w.count("is_private") == 0 and w.count("org_plan") == 0


# ---------------- AC-243.7 (guard): not set, or not needed, keeps the old row ----------------
# The guard runs the existing checks, which pass today. The tests below it pin the same rule on the new `apply`
# (they are red until it exists), so they are tagged AC-243.5.

def test_the_existing_checks_keep_their_rows_for_a_repo_that_does_not_need_the_secret(tmp_path):  # AC-243.7 guard
    import doctor
    repo = make_repo(tmp_path, shape="none")
    assert doctor.check_ci_runner(repo) == []                      # github.com: no CI_RUNNER row
    assert doctor.check_service_repos_token(repo) == []            # not a system repo: no row
    assert doctor.check_alerts_token(repo) == []                   # no polled alerts: no row
    gitops = make_repo(tmp_path / "g")                              # a system repo without polled alerts
    assert doctor.check_alerts_token(gitops) == []
    cluster = make_repo(tmp_path / "c", shape="none")
    (cluster / "cluster.yaml").write_text("org: acme\nsystems: {}\n")
    (cluster / "rendered").mkdir()
    (cluster / "rendered" / "operators-root.yaml").write_text("kind: Application\n")
    for check in (doctor.check_ci_runner, doctor.check_service_repos_token, doctor.check_alerts_token):
        assert [r for r in check(cluster) if "SYSTEMS_TOKEN" in r["name"]] == []   # no SYSTEMS_TOKEN row today


def test_a_name_no_list_holds_keeps_its_old_row(tmp_path, monkeypatch):  # AC-243.5 (delivery rows only for set names)
    repo = make_repo(tmp_path)
    rows = [old_row()]
    w = Seams(monkeypatch, run=(FRESH, log_of((SECRET, "delivered"))), listed={"secret": {}})
    assert w.apply(repo, [dict(r) for r in rows]) == rows


def test_an_unreadable_list_adds_no_row(tmp_path, monkeypatch):  # AC-243.5 (delivery rows only for set names)
    repo = make_repo(tmp_path)
    rows = [old_row()]
    w = Seams(monkeypatch, run=(FRESH, log_of((SECRET, "delivered"))))
    monkeypatch.setattr(w.dd, "listed", lambda host, slug, kind: None)
    assert w.apply(repo, [dict(r) for r in rows]) == rows


def test_a_secret_the_repo_does_not_need_gets_no_delivery_row(tmp_path, monkeypatch):  # AC-243.5 (only needed names)
    repo = make_repo(tmp_path, shape="none")      # no system repo: SERVICE_REPOS_READ_TOKEN, ALERTS_TOKEN not needed
    listing = {"secret": {"ALERTS_TOKEN": {"repo"}, SECRET: {"repo"}}, "variable": {"CI_RUNNER": {"repo"}}}
    rows = [{"status": "ok", "name": "tool git", "detail": "ok", "fix": None}]
    w = Seams(monkeypatch, run=(FRESH, log_of(("ALERTS_TOKEN", "not delivered"), ("CI_RUNNER", "not delivered"))),
              listed=listing)
    assert w.apply(repo, [dict(r) for r in rows]) == rows          # CI_RUNNER on github.com: no row


def test_a_library_without_a_tokens_workflow_keeps_its_row(tmp_path, monkeypatch):  # AC-243.5 (only holders with a tokens workflow)
    repo = make_repo(tmp_path, workflow="missing")
    (repo / "applications").rename(repo / "apps-x")                  # no system repo marker
    (repo / "pyproject.toml").write_text("[project]\nname='lib'\nversion='0'\n")
    rows = [old_row("secret PACKAGES_READ_TOKEN", "ok")]
    w = Seams(monkeypatch, run=None, listed={"secret": {"PACKAGES_READ_TOKEN": {"repo"}}})
    assert w.apply(repo, [dict(r) for r in rows]) == rows
