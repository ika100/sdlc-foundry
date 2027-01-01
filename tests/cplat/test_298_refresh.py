"""Spec 298: `cplat platform gate-samples refresh|leftovers` through the library of scripts/cplat/gate_refresh.py (`refresh()`, `check()`,
the `capture()` seam, `Outcome`) and the CLI. The capture seam and the preflight are replaced: no GitHub access. The decisions
(nothing, restamp, capture), the exit 3 line, `--check`, the order of the leftovers' removal and the detached wait are checked here."""
import datetime as dt
import json
import re
from datetime import timedelta

import pytest
import yaml

import cplat
import waitdetach
from support_298 import (BASE_TEXT, MANIFEST, NEXT_STEP, OWNER, RUNNER, WORKFLOW, FakeGh, capture_settings, change_workflow, git, module,
                         platform_repo, reachable, settings_file)

CAPTURED = f"captured 14 gate samples; the repository {OWNER}/gate-capture-20261231t120000z-abc123 is removed"
NOW = dt.datetime.now(dt.timezone.utc)


@pytest.fixture()
def repo(tmp_path):
    return platform_repo(tmp_path / "platform")


@pytest.fixture()
def seams(monkeypatch, tmp_path):
    """Records the calls of the capture seam, of the preflight and of the leftovers' removal; none reaches GitHub."""
    gr, gh = module("gate_refresh"), module("gate_capture_gh")
    calls: list[tuple] = []
    state = {"real_preflight": gh.preflight, "preflight": None, "capture": gr.Outcome(0, [CAPTURED])}
    settings_file(tmp_path, monkeypatch, capture_settings())

    def capture(repo, cfg):
        calls.append(("capture", cfg["owner"], cfg["runner"]))
        return state["capture"]

    def remove_leftovers(owner, older_than=None, **kw):
        calls.append(("leftovers", owner, older_than))
        return []

    def create(*a, **k):
        calls.append(("create", a))
        raise AssertionError("a repository is created")

    monkeypatch.setattr(gr, "capture", capture)
    monkeypatch.setattr(gh, "preflight", lambda cfg: state["preflight"])
    monkeypatch.setattr(gh, "remove_leftovers", remove_leftovers)
    monkeypatch.setattr(gh, "create", create)
    state["calls"] = calls
    return state


def scan_change(repo) -> None:
    change_workflow(repo, BASE_TEXT.replace("trivy fs .", "trivy fs --severity HIGH ."))


def manifest(repo) -> dict:
    return yaml.safe_load((repo / MANIFEST).read_text())


# ---------------- AC-298.2: nothing, or a restamp, and no repository ----------------

def test_samples_that_match_the_workflow_change_nothing_and_create_no_repository(repo, seams):  # AC-298.2
    head = git(repo, "rev-parse", "HEAD")
    out = module("gate_refresh").refresh(repo)
    assert out.code == 0 and out.lines[-1] == f"gate samples match {WORKFLOW}: nothing to refresh"
    assert git(repo, "rev-parse", "HEAD") == head and git(repo, "status", "--porcelain") == ""
    assert seams["calls"] == []


def test_a_workflow_change_a_restamp_accepts_is_restamped_with_a_reason_and_committed(repo, seams):  # AC-298.2
    change_workflow(repo, BASE_TEXT.replace("pytest", "pytest -q"))
    before = git(repo, "rev-parse", "HEAD")
    out = module("gate_refresh").refresh(repo)
    assert out.code == 0, out.lines
    assert out.lines[-1].startswith("RESTAMPED")
    assert git(repo, "rev-parse", "HEAD~1") == before
    assert git(repo, "log", "-1", "--format=%s") == "chore(gates): restamp the gate samples (spec 298)"
    assert git(repo, "show", "--name-only", "--format=", "HEAD") == "tests/cplat/fixtures/gates/manifest.yml"
    assert "Signed-off-by:" in git(repo, "log", "-1", "--format=%B")
    reason = manifest(repo)["samples"]["s.json"]["restamped_reason"]
    assert "refresh on main" in reason and "touches no scan, upload or artifact line" in reason
    assert seams["calls"] == []


def test_an_explicit_reason_is_the_recorded_reason(repo, seams):  # AC-298.2
    base = git(repo, "rev-parse", "HEAD")
    change_workflow(repo, BASE_TEXT.replace("pytest", "pytest -q"))
    out = module("gate_refresh").refresh(repo, since=base, reason="renamed a step")
    assert out.code == 0, out.lines
    assert "renamed a step" in manifest(repo)["samples"]["s.json"]["restamped_reason"]
    assert seams["calls"] == []


# ---------------- AC-298.1: a refused restamp is captured ----------------

def test_a_scan_line_change_is_captured_in_the_account_and_on_the_runner_set_for_captures(repo, seams):  # AC-298.1
    scan_change(repo)
    out = module("gate_refresh").refresh(repo)
    assert out.code == 0 and out.lines[-1] == CAPTURED
    assert [c for c in seams["calls"] if c[0] == "capture"] == [("capture", OWNER, RUNNER)]


def test_a_capture_that_fails_is_returned_unchanged_and_the_committed_samples_stay(repo, seams):  # AC-298.5
    gr = module("gate_refresh")
    line = f'capture failed: job "docker" failed in {OWNER}/gate-capture-x; log: /tmp/pr-1.log'
    seams["capture"] = gr.Outcome(1, [line])
    scan_change(repo)
    head, before = git(repo, "rev-parse", "HEAD"), (repo / MANIFEST).read_text()
    out = gr.refresh(repo)
    assert out.code == 1 and out.lines[-1] == line
    assert git(repo, "rev-parse", "HEAD") == head and (repo / MANIFEST).read_text() == before


# ---------------- AC-298.4: leftovers older than 3 hours go first ----------------

def pipeline(tmp_path, monkeypatch, *, removal_ok: bool = True) -> FakeGh:
    """The real capture against a scripted `gh` whose `variable` call fails right after the repository was created."""
    settings_file(tmp_path, monkeypatch, capture_settings())
    monkeypatch.delenv("CPLAT_GH_ACCESS", raising=False)
    fake = FakeGh(tmp_path, monkeypatch)
    reachable(fake)
    fake.rule("variable", rc=1, stderr="HTTP 500 ghp_secretsecret123456 refused\n")
    if not removal_ok:
        fake.rule("DELETE", rc=1, stderr="HTTP 403: forbidden\n")
        fake.rule("delete", rc=1, stderr="HTTP 403: forbidden\n")
    fake.rule("repos", stdout="[]")
    fake.rule("repo", "list", stdout="[]")
    fake.rule("")
    return fake


def created_name(fake: FakeGh) -> tuple[int, str]:
    for i, j in enumerate(fake.joined()):
        m = re.search(r"gate-capture-\d{8}t\d{6}z-[0-9a-f]{6}", j)
        if m and "create" in j:
            return i, m.group(0)
    raise AssertionError("no repository was created: " + "; ".join(fake.joined()))


def test_leftovers_are_listed_before_any_repository_is_created(repo, tmp_path, monkeypatch):  # AC-298.4
    fake = pipeline(tmp_path, monkeypatch)
    scan_change(repo)
    module("gate_refresh").refresh(repo)
    calls = fake.joined()
    made, _ = created_name(fake)
    listed = [i for i, j in enumerate(calls) if ("repos" in j or "repo list" in j) and "create" not in j and "variable" not in j]
    assert listed and min(listed) < made


# ---------------- AC-298.3: the repository is removed before the command returns ----------------

def test_a_github_call_failing_after_the_create_exits_3_and_removes_the_repository(repo, tmp_path, monkeypatch):  # AC-298.3
    fake = pipeline(tmp_path, monkeypatch)
    scan_change(repo)
    head, before = git(repo, "rev-parse", "HEAD"), (repo / MANIFEST).read_text()
    out = module("gate_refresh").refresh(repo)
    assert out.code == 3 and out.reason.startswith("a GitHub call failed at ")
    made, name = created_name(fake)
    calls = fake.joined()
    gone = [i for i, j in enumerate(calls) if name in j and i > made and ("delete" in j.lower()) and "packages" not in j]
    assert gone, calls
    images = [i for i, j in enumerate(calls) if name in j and "packages" in j and "DELETE" in j]
    assert not images or max(images) < min(gone)
    assert git(repo, "rev-parse", "HEAD") == head and (repo / MANIFEST).read_text() == before
    assert "ghp_secretsecret" not in "\n".join(out.lines) and "ghp_secretsecret" not in out.reason


def test_a_failed_removal_is_one_warning_line_and_the_exit_code_stays(repo, tmp_path, monkeypatch, capsys):  # AC-298.3
    fake = pipeline(tmp_path, monkeypatch, removal_ok=False)
    scan_change(repo)
    out = module("gate_refresh").refresh(repo)
    _, name = created_name(fake)
    text = "\n".join([*out.lines, capsys.readouterr().out])
    warnings = [ln for ln in text.splitlines() if ln.startswith("WARNING:")]
    assert out.code == 3 and len(warnings) == 1
    assert f"{OWNER}/{name}" in warnings[0] and f"cplat platform gate-samples leftovers --remove {OWNER}/{name}" in warnings[0]


# ---------------- AC-298.6: a machine that cannot capture ----------------

def cannot(reason: str) -> str:
    return f"cannot capture here: {reason}; a person runs: {NEXT_STEP}"


def test_without_the_setting_the_refresh_creates_nothing_and_exits_3_with_one_line(repo, seams, tmp_path, monkeypatch):  # AC-298.6
    settings_file(tmp_path, monkeypatch, None).unlink()                  # the fixture wrote one
    monkeypatch.setattr(module("gate_capture_gh"), "preflight", seams["real_preflight"])
    scan_change(repo)
    head = git(repo, "rev-parse", "HEAD")
    out = module("gate_refresh").refresh(repo)
    assert out.code == 3 and out.reason.startswith("no account set for captures (gate_capture.owner in ")
    assert out.lines[-1] == cannot(out.reason)
    assert git(repo, "rev-parse", "HEAD") == head and seams["calls"] == []


def test_a_failed_preflight_exits_3_with_its_reason_and_creates_nothing(repo, seams):  # AC-298.6
    seams["preflight"] = "your login may not remove repositories in acme-corp"
    scan_change(repo)
    out = module("gate_refresh").refresh(repo)
    assert out.code == 3 and out.reason == seams["preflight"]
    assert out.lines[-1] == cannot("your login may not remove repositories in acme-corp")
    assert seams["calls"] == []


def test_check_is_possible_when_the_preflight_passes_and_creates_nothing(repo, seams):  # AC-298.6
    out = module("gate_refresh").check(repo)
    assert out.code == 0 and out.lines[-1] == f"a capture is possible here: {OWNER}, runner {RUNNER}"
    assert seams["calls"] == []


def test_check_needs_no_stale_samples_and_exits_3_when_a_capture_is_not_possible(repo, seams):  # AC-298.6
    seams["preflight"] = "GitHub is not reachable: timeout"
    out = module("gate_refresh").check(repo)
    assert out.code == 3 and out.lines[-1] == cannot("GitHub is not reachable: timeout")
    assert seams["calls"] == []


def test_the_cli_check_exits_0_or_3_and_prints_the_one_line(repo, seams, monkeypatch, capsys):  # AC-298.6
    monkeypatch.chdir(repo)
    assert cplat.main(["platform", "gate-samples", "refresh", "--check"]) == 0
    assert capsys.readouterr().out.rstrip().splitlines()[-1] == f"a capture is possible here: {OWNER}, runner {RUNNER}"
    seams["preflight"] = "gh is not installed"
    assert cplat.main(["platform", "gate-samples", "refresh", "--check"]) == 3
    assert capsys.readouterr().out.rstrip().splitlines()[-1] == cannot("gh is not installed")
    assert seams["calls"] == []


def test_the_cli_refresh_exits_3_without_the_setting(repo, tmp_path, monkeypatch, capsys):  # AC-298.6
    settings_file(tmp_path, monkeypatch, None)
    scan_change(repo)
    monkeypatch.chdir(repo)
    assert cplat.main(["platform", "gate-samples", "refresh"]) == 3
    last = capsys.readouterr().out.rstrip().splitlines()[-1]
    assert last.startswith("cannot capture here: no account set for captures") and last.endswith(f"a person runs: {NEXT_STEP}")


# ---------------- AC-298.4: the leftovers command ----------------

def leftover_listing(now: dt.datetime) -> str:
    def row(name, hours, marker):
        t = (now - timedelta(hours=hours)).strftime("%Y-%m-%dT%H:%M:%SZ")
        return {"name": name, "full_name": f"{OWNER}/{name}", "description": marker, "private": True, "created_at": t, "createdAt": t}
    return json.dumps([row("gate-capture-20261231t070000z-aaaaaa", 5, "cplat-gate-capture:aaaaaa"),
                       row("gate-capture-20261231t060000z-cccccc", 9, "someone else's repo"),
                       row("svc", 900, "a service")])


AAA = "gate-capture-20261231t070000z-aaaaaa"


def image_rules(fake: FakeGh) -> None:
    """The leftover AAA published one container image; deletes succeed; every other package is not found."""
    fake.rule("DELETE", "packages")
    fake.rule("packages", f"container/{AAA}", stdout=json.dumps({"name": AAA, "package_type": "container"}))
    fake.rule("packages", stdout=json.dumps([{"name": AAA, "package_type": "container"}]))


def test_leftovers_lists_each_with_its_age_images_and_no_other_repository(repo, tmp_path, monkeypatch, capsys):  # AC-298.4
    settings_file(tmp_path, monkeypatch, capture_settings())
    monkeypatch.delenv("CPLAT_GH_ACCESS", raising=False)
    fake = FakeGh(tmp_path, monkeypatch)
    reachable(fake)
    image_rules(fake)
    fake.rule("repos", stdout=leftover_listing(dt.datetime.now(dt.timezone.utc)))
    fake.rule("repo", "list", stdout=leftover_listing(dt.datetime.now(dt.timezone.utc)))
    fake.rule("")
    monkeypatch.chdir(repo)
    assert cplat.main(["platform", "gate-samples", "leftovers", "--json"]) == 0
    [entry] = json.loads(capsys.readouterr().out)
    assert entry["repo"] == f"{OWNER}/gate-capture-20261231t070000z-aaaaaa"
    assert 295 <= entry["age_minutes"] <= 310 and len(entry["images"]) == 1
    assert cplat.main(["platform", "gate-samples", "leftovers"]) == 0
    [line] = capsys.readouterr().out.strip().splitlines()
    assert line.startswith(f"{OWNER}/gate-capture-20261231t070000z-aaaaaa") and "5h" in line and "images: 1" in line


def test_removing_a_leftover_with_an_image_removes_the_image_then_the_repository(repo, tmp_path, monkeypatch):  # AC-298.4
    settings_file(tmp_path, monkeypatch, capture_settings())
    monkeypatch.delenv("CPLAT_GH_ACCESS", raising=False)
    fake = FakeGh(tmp_path, monkeypatch)
    reachable(fake)
    image_rules(fake)
    fake.rule("repos", stdout=leftover_listing(dt.datetime.now(dt.timezone.utc)))
    fake.rule("repo", "list", stdout=leftover_listing(dt.datetime.now(dt.timezone.utc)))
    fake.rule("")
    monkeypatch.chdir(repo)
    assert cplat.main(["platform", "gate-samples", "leftovers", "--remove", f"{OWNER}/{AAA}"]) == 0
    calls = fake.joined()
    image = next(i for i, j in enumerate(calls) if "packages" in j and "DELETE" in j and AAA in j)
    gone = next(i for i, j in enumerate(calls) if "packages" not in j and AAA in j and "delete" in j.lower())
    assert image < gone


def test_leftovers_says_so_when_there_is_none(repo, tmp_path, monkeypatch, capsys):  # AC-298.4
    settings_file(tmp_path, monkeypatch, capture_settings())
    monkeypatch.delenv("CPLAT_GH_ACCESS", raising=False)
    fake = FakeGh(tmp_path, monkeypatch)
    reachable(fake)
    fake.rule("repos", stdout="[]")
    fake.rule("repo", "list", stdout="[]")
    fake.rule("")
    monkeypatch.chdir(repo)
    assert cplat.main(["platform", "gate-samples", "leftovers"]) == 0
    assert f"no leftover gate capture repositories in {OWNER}" in capsys.readouterr().out


def test_remove_refuses_a_repository_without_the_pattern_and_the_marker(repo, tmp_path, monkeypatch, capsys):  # AC-298.4
    settings_file(tmp_path, monkeypatch, capture_settings())
    monkeypatch.delenv("CPLAT_GH_ACCESS", raising=False)
    fake = FakeGh(tmp_path, monkeypatch)
    reachable(fake)
    fake.rule("repos", stdout=leftover_listing(dt.datetime.now(dt.timezone.utc)))
    fake.rule("repo", "list", stdout=leftover_listing(dt.datetime.now(dt.timezone.utc)))
    fake.rule("")
    monkeypatch.chdir(repo)
    assert cplat.main(["platform", "gate-samples", "leftovers", "--remove", f"{OWNER}/svc"]) == 1
    assert f"not a gate capture leftover: {OWNER}/svc" in capsys.readouterr().out
    assert not [j for j in fake.joined() if "delete" in j.lower()]


def test_leftovers_without_the_setting_exits_3_with_the_cannot_capture_line(repo, tmp_path, monkeypatch, capsys):  # AC-298.6
    settings_file(tmp_path, monkeypatch, None)
    monkeypatch.chdir(repo)
    assert cplat.main(["platform", "gate-samples", "leftovers"]) == 3
    assert capsys.readouterr().out.rstrip().splitlines()[-1].startswith("cannot capture here: ")


# ---------------- the refresh is a detached wait (note: a wait a unit can resume) ----------------

@pytest.mark.parametrize("argv", [
    ["platform", "gate-samples", "refresh"],
    ["platform", "gate-samples", "refresh", "--since", "abc1234"],
])
def test_the_refresh_is_a_detached_wait_command(argv):  # AC-298.8
    assert waitdetach._matches(argv) is not None


@pytest.mark.parametrize("argv", [
    ["component", "build", "resolved", "298", "t1"],
    ["component", "build", "replan-land", "298"],
])
def test_the_builds_resolved_and_replan_land_are_detached_wait_commands(argv):  # AC-298.9
    assert waitdetach._matches(argv) is not None
