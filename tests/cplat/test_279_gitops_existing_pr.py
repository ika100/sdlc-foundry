"""Spec 279 acceptance tests: a component ship uses an existing system repo PR for a gitops task.

AC-279.1 `gitops use` records a covering PR; AC-279.2 it refuses one that does not cover the task; AC-279.4 `gitops prepare` finds a
passed-on PR; AC-279.6 `gitops pr` validates, commits and pushes in a checkout outside the git dir; AC-279.7 (guard) an uncovered
task behaves as before. The merge of a recorded PR (AC-279.3, AC-279.5) is in test_279_merge_recorded.py, `--gitops-pr` and the
headless rules in test_279_appship_headless.py.

Seams: the gitops-task fake of spec 076 (`test_ship_checks.Gh`) behind `gitops279_support.Prs`. `gitops_cover` is imported inside
the tests, so that a missing module fails the test that needs it.
"""
import hashlib
import json
from pathlib import Path

import pytest

import core
import ship
from gitops279_support import (FILE, GITOPS, cli, gitops_state, install_prs, link_product, pr_url, record_runs, set_task,
                               system_ship_state, use, xdg)  # noqa: F401  (xdg is a fixture)
from test_ship import git, repo  # noqa: F401  (repo is a fixture)
from test_ship_checks import gh, gitops_plan  # noqa: F401  (gh is a fixture)

URL = pr_url(12)
SYSTEM_PR = pr_url(40)


@pytest.fixture()
def prs(gh, monkeypatch, xdg):  # noqa: F811
    return install_prs(monkeypatch, gh)


@pytest.fixture()
def run(repo, prs):  # noqa: F811
    """A ship run of spec 7 with the gitops task g1 (before-merge, one file)."""
    gitops_plan(repo)
    ship.start(repo, "7", True)
    return repo


def cover(repo, capsys, prs, url=URL, **kw):
    prs.add(url, **kw)
    return use(capsys, repo, url)


# ---------------- AC-279.1: gitops use records a covering PR ----------------

def test_use_records_an_open_covering_pr_and_prints_task_pr_and_state(run, prs, capsys):  # AC-279.1
    prs.add(URL, files=[FILE, "applications/shop/other.yaml"])
    rc, out, err = use(capsys, run, URL)
    assert rc == 0, err
    assert f"gitops task g1 uses {URL} (open)" in out.splitlines()
    info = gitops_state(run)
    assert info["pr"] == URL and info["repo"] == GITOPS and info["order"] == "before-merge"
    assert info["recorded"] is True and info["opened_by"] == "person" and info["with_system"] is False
    assert "branch" not in info and "merged" not in info


def test_use_records_a_merged_covering_pr_as_merged(run, prs, capsys):  # AC-279.1
    rc, out, err = cover(run, capsys, prs, state="MERGED")
    assert rc == 0, err
    assert f"gitops task g1 uses {URL} (merged)" in out.splitlines()
    assert gitops_state(run)["merged"] is True


def test_a_recorded_pr_is_no_longer_a_task_without_a_pr(run, prs, capsys):  # AC-279.1
    assert cover(run, capsys, prs)[0] == 0
    git(run, "checkout", "-qb", "feature/007-price-alerts")
    (run / "body.md").write_text("b")
    ship.open_pr(run, "feat(alerts): price alerts", run / "body.md")     # raised "gitops task(s) without a PR: g1" before
    assert ship.load_state(run)["pr"]


def test_use_compares_the_repo_without_regard_to_case(run, prs, capsys):  # AC-279.1
    url = pr_url(5, "Acme/Shop-Gitops")
    rc, _, err = cover(run, capsys, prs, url)
    assert rc == 0, err
    assert gitops_state(run)["pr"] == url


def test_use_appends_the_system_ship_note_for_a_joint_run_pr(run, prs, capsys, tmp_path):  # AC-279.1
    system = system_ship_state(tmp_path, joint_pr=SYSTEM_PR)
    link_product(run, system, joint=True)
    rc, out, err = cover(run, capsys, prs, SYSTEM_PR)
    assert rc == 0, err
    assert f"gitops task g1 uses {SYSTEM_PR} (open); it lands with the system ship (spec 144)" in out.splitlines()
    info = gitops_state(run)
    assert info["with_system"] is True and info["opened_by"] == "system-ship"


def test_use_with_the_same_url_again_is_the_same_answer(run, prs, capsys):  # AC-279.1
    first = cover(run, capsys, prs)
    second = use(capsys, run, URL)
    assert first[0] == second[0] == 0 and first[1] == second[1]
    assert gitops_state(run)["pr"] == URL


def test_use_with_another_url_replaces_a_recorded_one_that_is_not_merged(run, prs, capsys):  # AC-279.1
    cover(run, capsys, prs)
    other = pr_url(13)
    assert cover(run, capsys, prs, other)[0] == 0
    assert gitops_state(run)["pr"] == other


def test_use_for_an_unknown_task_names_the_gitops_tasks(run, prs, capsys):  # AC-279.1
    prs.add(URL)
    rc, out, err = use(capsys, run, URL, task="t1")
    assert rc == 1 and "'t1' is not a gitops task of" in out + err and gitops_state(run, "t1") == {}


def test_a_listed_folder_is_covered_by_a_file_below_it(run, prs, capsys):  # AC-279.1
    set_task(run, files=["applications/shop/", "./deploy"])
    rc, _, err = cover(run, capsys, prs, files=["applications/shop/services.yaml", "deploy/values.yaml"])
    assert rc == 0, err


def test_a_folder_name_alone_is_no_prefix_of_a_longer_name(run, prs, capsys):  # AC-279.2
    set_task(run, files=["applications/shop"])
    rc, out, err = cover(run, capsys, prs, files=["applications/shop-extra/x.yaml"])
    assert rc == 1 and "it does not change applications/shop" in out + err


def test_every_page_of_the_file_list_is_read(run, prs, capsys):  # AC-279.1
    filler = [f"applications/other/f{i}.yaml" for i in range(45)]
    rc, _, err = cover(run, capsys, prs, files=[*filler, FILE])               # the path is on the second page
    assert rc == 0, err
    api = next(c for c in prs.calls if c[0] == "api" and any("/pulls/" in a for a in c))
    assert "--paginate" in api and "--hostname" not in api


def test_a_renamed_file_counts_by_its_old_and_its_new_path(run, prs, capsys):  # AC-279.1
    set_task(run, files=["old/services.yaml", "new/services.yaml"])
    rc, _, err = cover(run, capsys, prs, files=[], renamed={"new/services.yaml": "old/services.yaml"})
    assert rc == 0, err


def test_a_host_other_than_github_com_is_passed_to_the_api_call(run, prs, capsys):  # AC-279.1
    url = pr_url(5, host="ghe.example.com")
    rc, _, err = cover(run, capsys, prs, url)
    assert rc == 0, err
    api = next(c for c in prs.calls if c[0] == "api" and any("/pulls/" in a for a in c))
    assert api[api.index("--hostname") + 1] == "ghe.example.com"


# ---------------- AC-279.2: gitops use refuses a PR that does not cover the task ----------------

def refused(run, capsys, prs, reason, **kw):
    rc, out, err = cover(run, capsys, prs, **kw)
    assert rc == 1, out
    assert f"{URL} does not cover gitops task g1: {reason}" in out + err
    assert gitops_state(run) == {}                                          # nothing is recorded
    return out + err


def test_use_refuses_a_pr_of_another_repo_with_that_reason_only(run, prs, capsys):  # AC-279.2
    url = pr_url(12, "acme/other")
    prs.add(url, files=[])
    rc, out, err = use(capsys, run, url)
    assert rc == 1 and gitops_state(run) == {}
    assert f"{url} does not cover gitops task g1: it is in acme/other, not in the task's repo {GITOPS}" in out + err
    assert "does not change" not in out + err


def test_use_refuses_a_pr_for_another_target_branch(run, prs, capsys):  # AC-279.2
    refused(run, capsys, prs, "it targets develop, not main", base="develop")


def test_use_asks_for_the_default_branch_of_the_repo(run, prs, capsys):  # AC-279.2
    prs.default_branch = "trunk"
    refused(run, capsys, prs, "it targets main, not trunk")


def test_use_refuses_a_pr_closed_without_merging(run, prs, capsys):  # AC-279.2
    refused(run, capsys, prs, "it was closed without merging", state="CLOSED")


def test_use_names_each_path_the_pr_does_not_change(run, prs, capsys):  # AC-279.2
    set_task(run, files=["a.yaml", "./b.yaml", "c/"])
    refused(run, capsys, prs, "it does not change b.yaml; it does not change c", files=["a.yaml"])


def test_use_names_every_reason_in_the_order_of_the_checks(run, prs, capsys):  # AC-279.2
    refused(run, capsys, prs, f"it targets develop, not main; it was closed without merging; it does not change {FILE}",
            base="develop", state="CLOSED", files=["README.md"])


def test_use_refuses_when_the_ship_opened_its_own_pr_for_the_task(run, prs, capsys):  # AC-279.2
    own = pr_url(3)
    st = ship.load_state(run)
    st["gitops"] = {"g1": {"repo": GITOPS, "order": "before-merge", "branch": "spec/x-g1", "pr": own}}
    ship.save_state(run, st)
    prs.add(URL)
    rc, out, err = use(capsys, run, URL)
    assert rc == 1 and f"gitops task g1 already has its own PR {own}" in out + err
    assert gitops_state(run)["pr"] == own and "recorded" not in gitops_state(run)


@pytest.mark.parametrize("arg", ["not-a-url", "https://github.com/acme/shop-gitops/issues/4", "https://github.com/acme/pull/4"])
def test_use_refuses_an_argument_that_is_no_pr_url(run, prs, capsys, arg):  # AC-279.2
    rc, out, err = use(capsys, run, arg)
    assert rc == 1 and f"{arg} is not a pull request URL (https://<host>/<owner>/<repo>/pull/<number>)" in out + err
    assert gitops_state(run) == {}


# ---------------- AC-279.4: prepare uses a PR the system ship passed on ----------------

def checkout_of(repo) -> Path:
    return ship.gitops_checkout(repo, GITOPS)


def passed_on_run(run, tmp_path, *, joint_pr=None, entry_pr=None, gitops_prs=None, joint=False):
    repos = {"shop-gitops": {"shape": "system", "state": "passed", **({"pr": entry_pr} if entry_pr else {})},
             "shop-api": {"shape": "service-go", "state": "running", **({"gitops_prs": gitops_prs} if gitops_prs else {})}}
    system = system_ship_state(tmp_path, joint_pr=joint_pr, repos=repos)
    link_product(run, system, joint=joint)
    return system


def test_prepare_with_a_recorded_pr_says_it_is_covered_and_makes_no_checkout(run, prs, capsys, monkeypatch):  # AC-279.4
    cover(run, capsys, prs)
    seen = record_runs(monkeypatch)
    rc, out, err = cli(capsys, run, "gitops", "prepare", "g1")
    assert rc == 0, err
    assert f"gitops task g1 is covered by {URL} (open); nothing to commit" in out.splitlines()
    assert not checkout_of(run).exists()
    assert not [c for c, _ in seen if c[:3] == ["gh", "repo", "clone"]]


def test_prepare_records_the_entry_pr_the_system_ship_opened(run, prs, capsys, tmp_path, monkeypatch):  # AC-279.4
    passed_on_run(run, tmp_path, entry_pr=SYSTEM_PR)
    prs.add(SYSTEM_PR)
    seen = record_runs(monkeypatch)
    rc, out, err = cli(capsys, run, "gitops", "prepare", "g1")
    assert rc == 0, err
    assert f"gitops task g1 is covered by {SYSTEM_PR} (open); nothing to commit" in out.splitlines()
    info = gitops_state(run)
    assert info["pr"] == SYSTEM_PR and info["recorded"] is True and info["opened_by"] == "system-ship" and "branch" not in info
    assert not checkout_of(run).exists()
    assert not [c for c, _ in seen if c[:3] == ["gh", "repo", "clone"] or c[:2] == ["git", "switch"]]


def test_prepare_records_the_joint_pr_of_the_system_ship(run, prs, capsys, tmp_path):  # AC-279.4
    passed_on_run(run, tmp_path, joint_pr=SYSTEM_PR, joint=True)
    prs.add(SYSTEM_PR)
    rc, out, err = cli(capsys, run, "gitops", "prepare", "g1")
    assert rc == 0, err
    assert f"gitops task g1 is covered by {SYSTEM_PR} (open); nothing to commit" in out.splitlines()
    assert gitops_state(run)["with_system"] is True and gitops_state(run)["opened_by"] == "system-ship"


def test_prepare_records_a_pr_given_with_gitops_pr_as_a_persons(run, prs, capsys, tmp_path):  # AC-279.4
    passed_on_run(run, tmp_path, gitops_prs=[URL])
    prs.add(URL)
    rc, out, err = cli(capsys, run, "gitops", "prepare", "g1")
    assert rc == 0, err
    assert f"gitops task g1 is covered by {URL} (open); nothing to commit" in out.splitlines()
    assert gitops_state(run)["opened_by"] == "person"


def test_prepare_takes_the_first_passed_on_pr_that_covers_the_task(run, prs, capsys, tmp_path):  # AC-279.4
    passed_on_run(run, tmp_path, joint_pr=SYSTEM_PR, entry_pr=pr_url(41), gitops_prs=[URL], joint=True)
    prs.add(SYSTEM_PR, files=["README.md"])
    prs.add(pr_url(41))
    prs.add(URL)
    rc, out, err = cli(capsys, run, "gitops", "prepare", "g1")
    assert rc == 0, err
    assert gitops_state(run).get("pr") == pr_url(41)                          # the joint PR is first but does not cover
    assert f"note: {SYSTEM_PR} does not cover gitops task g1: it does not change {FILE}; the task gets its own branch" in out


def test_a_passed_on_pr_that_does_not_cover_leaves_the_task_its_own_branch(run, prs, capsys, tmp_path, xdg):  # AC-279.4
    passed_on_run(run, tmp_path, entry_pr=SYSTEM_PR)
    prs.add(SYSTEM_PR, files=["README.md"])
    rc, out, err = cli(capsys, run, "gitops", "prepare", "g1")
    assert rc == 0, err
    d = checkout_of(run)
    lines = out.splitlines()
    assert f"note: {SYSTEM_PR} does not cover gitops task g1: it does not change {FILE}; the task gets its own branch" in lines
    assert f"gitops checkout for g1: {d}" in lines
    assert ("edit the task's files there; then cplat component ship gitops pr g1 --title <title> --body-file <file> "
            "validates, commits and opens the draft PR") in lines
    assert git(d, "symbolic-ref", "--short", "HEAD") == f"spec/{ship.load_state(run)['spec']}-g1"
    assert "pr" not in gitops_state(run)


def test_a_passed_on_pr_is_not_looked_at_when_the_ship_has_its_own_pr(run, prs, capsys, tmp_path):  # AC-279.4
    passed_on_run(run, tmp_path, entry_pr=SYSTEM_PR)
    prs.add(SYSTEM_PR)
    st = ship.load_state(run)
    own = pr_url(3)
    st["gitops"] = {"g1": {"repo": GITOPS, "order": "before-merge", "branch": "spec/x-g1", "pr": own}}
    ship.save_state(run, st)
    import gitops_cover
    assert gitops_cover.passed_on(run, ship.load_state(run)) == [(SYSTEM_PR, "system-ship")]
    cli(capsys, run, "gitops", "prepare", "g1")
    assert gitops_state(run)["pr"] == own and "recorded" not in gitops_state(run)
    assert not prs.named("pr", "view", SYSTEM_PR)                             # the passed-on PR is not even read


def test_a_ship_without_a_system_ship_passes_on_nothing(run, prs, capsys):  # AC-279.4
    import gitops_cover
    assert gitops_cover.passed_on(run, ship.load_state(run)) == []


def test_passed_on_lists_joint_entry_and_given_prs_in_that_order_without_duplicates(run, tmp_path):  # AC-279.4
    import gitops_cover
    given = pr_url(50)
    passed_on_run(run, tmp_path, joint_pr=SYSTEM_PR, entry_pr=SYSTEM_PR, gitops_prs=[given, given], joint=True)
    got = gitops_cover.passed_on(run, ship.load_state(run))
    assert got == [(SYSTEM_PR, "system-ship"), (given, "person")]


def test_passed_on_reads_only_the_prs_given_for_its_own_repo(run, tmp_path):  # AC-279.4
    import gitops_cover
    system = passed_on_run(run, tmp_path, gitops_prs=[URL])
    f = system / ".git" / "cplat-app-ship.json"
    data = json.loads(f.read_text())
    data["repos"]["shop-web"] = {"shape": "web-nextjs", "gitops_prs": [pr_url(77)]}
    f.write_text(json.dumps(data))
    assert gitops_cover.passed_on(run, ship.load_state(run)) == [(URL, "person")]


# ---------------- AC-279.6: gitops pr validates, commits, pushes ----------------

def prepared(run, capsys, name="x.yaml", text="a: 1\n"):
    assert cli(capsys, run, "gitops", "prepare", "g1")[0] == 0
    d = checkout_of(run)
    (d / name).write_text(text)
    (run / "body.md").write_text("what and why\n")
    return d


def gitops_pr_cli(capsys, run, title="feat(shop): component"):
    return cli(capsys, run, "gitops", "pr", "g1", "--title", title, "--body-file", str(run / "body.md"))


def test_the_checkout_lies_outside_the_git_dir_below_the_state_home(run, xdg):  # AC-279.6
    import gitops_cover
    root = gitops_cover.gitops_root(run)
    git_dir = core.git_dir(run)
    key = hashlib.sha1(str(git_dir).encode()).hexdigest()[:10]
    assert root == xdg / "sdlc-foundry" / "gitops" / f"{run.resolve().name}-{key}"
    assert not root.exists()                                                  # gitops_root creates nothing
    assert ship.gitops_checkout(run, GITOPS) == root / "acme__shop-gitops"
    assert git_dir not in ship.gitops_checkout(run, GITOPS).parents


def test_gitops_root_is_the_home_state_dir_without_xdg_state_home(run, monkeypatch, tmp_path):  # AC-279.6
    import gitops_cover
    monkeypatch.delenv("XDG_STATE_HOME", raising=False)
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    assert gitops_cover.gitops_root(run).parent == Path.home() / ".local" / "state" / "sdlc-foundry" / "gitops"


def test_gitops_pr_validates_commits_signed_off_pushes_and_opens_the_draft_pr(run, prs, capsys, gh, monkeypatch):  # AC-279.6
    d = prepared(run, capsys)
    seen = record_runs(monkeypatch)
    rc, out, err = gitops_pr_cli(capsys, run)
    assert rc == 0, err
    assert [cwd for c, cwd in seen if c[:3] == ["devbox", "run", "validate"]] == [d]
    assert git(d, "log", "-1", "--format=%s") == "feat(shop): component"
    assert "Signed-off-by:" in git(d, "log", "-1", "--format=%B")
    assert git(d, "status", "--porcelain") == ""
    assert gh.pushes == [d]
    create = next(c for c in gh.calls if c[:2] == ["pr", "create"] and "-R" in c)
    assert "--draft" in create
    assert f"gitops PR (before-merge): {gitops_state(run)['pr']}" in out.splitlines()


def test_a_red_validation_exits_1_with_the_end_of_its_output_and_commits_nothing(run, prs, capsys, gh):  # AC-279.6
    d = prepared(run, capsys)
    head = git(d, "rev-parse", "HEAD")
    gh.ci_rc = 1
    rc, out, err = gitops_pr_cli(capsys, run)
    assert rc == 1
    assert f"`devbox run validate` is red in {d}: " in out + err and "security: Potential secret in a.py:3" in out + err
    assert git(d, "rev-parse", "HEAD") == head and "x.yaml" in git(d, "status", "--porcelain")
    assert git(d, "diff", "--cached", "--name-only") == ""
    assert gh.pushes == [] and not [c for c in gh.calls if c[:2] == ["pr", "create"]]


def test_gitops_pr_refuses_a_task_with_a_recorded_pr(run, prs, capsys):  # AC-279.1
    cover(run, capsys, prs)
    (run / "body.md").write_text("b")
    rc, out, err = gitops_pr_cli(capsys, run)
    assert rc == 1 and f"gitops task g1 is covered by {URL}: nothing to push" in out + err


# ---------------- AC-279.7 (guard): an uncovered task behaves as before ----------------

def test_prepare_without_a_pr_gives_the_task_branch_checkout(run, prs, capsys, tmp_path):  # AC-279.7
    rc, out, err = cli(capsys, run, "gitops", "prepare", "g1")
    assert rc == 0, err
    d = checkout_of(run)
    assert f"gitops checkout for g1: {d}" in out
    assert git(d, "symbolic-ref", "--short", "HEAD") == f"spec/{ship.load_state(run)['spec']}-g1"
    assert "is covered by" not in out and "recorded" not in gitops_state(run) and "pr" not in gitops_state(run)


def test_gitops_pr_with_commits_already_made_pushes_and_opens_the_draft_pr(run, prs, capsys, gh, monkeypatch):  # AC-279.7
    cli(capsys, run, "gitops", "prepare", "g1")
    d = checkout_of(run)
    (d / "x.yaml").write_text("a: 1\n")
    git(d, "add", "-A")
    git(d, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "already committed")
    (run / "body.md").write_text("b")
    seen = record_runs(monkeypatch)
    rc, out, err = gitops_pr_cli(capsys, run)
    assert rc == 0, err
    assert f"gitops PR (before-merge): {gitops_state(run)['pr']}" in out.splitlines()
    assert not [c for c, _ in seen if c[:2] == ["devbox", "run"]]                # a clean tree is not validated
    assert git(d, "log", "-1", "--format=%s") == "already committed"
    assert next(c for c in gh.calls if c[:2] == ["pr", "create"] and "-R" in c).count("--draft") == 1


def test_gitops_pr_without_a_change_or_commit_still_refuses(run, prs, capsys):  # AC-279.7
    cli(capsys, run, "gitops", "prepare", "g1")
    (run / "body.md").write_text("b")
    rc, out, err = gitops_pr_cli(capsys, run)
    assert rc == 1 and "has no commit on spec/" in out + err


def test_ship_pr_still_names_the_gitops_task_without_a_pr(run, prs, gh):  # AC-279.7
    git(run, "checkout", "-qb", "feature/007-price-alerts")
    (run / "body.md").write_text("b")
    with pytest.raises(core.PlatformError, match="gitops task\\(s\\) without a PR: g1"):
        ship.open_pr(run, "feat(alerts): price alerts", run / "body.md")
    assert gh.pushes == []


def test_a_task_that_a_passed_on_pr_does_not_cover_is_still_refused_by_ship_pr(run, prs, capsys, tmp_path, gh):  # AC-279.7
    passed_on_run(run, tmp_path, entry_pr=SYSTEM_PR)
    prs.add(SYSTEM_PR, files=["README.md"])
    assert cli(capsys, run, "gitops", "prepare", "g1")[0] == 0
    git(run, "checkout", "-qb", "feature/007-price-alerts")
    (run / "body.md").write_text("b")
    with pytest.raises(core.PlatformError, match="without a PR: g1"):
        ship.open_pr(run, "feat(alerts): price alerts", run / "body.md")
