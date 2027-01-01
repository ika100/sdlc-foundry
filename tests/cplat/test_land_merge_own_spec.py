"""land_merge (spec 266, t4, AC-266.8): the spec's own spec.md and plan.md are settled by the land's merge (`Mode.own_spec`),
and a `SpecDiffers` is a person's decision. Real git repositories, as in test_land_merge_take_theirs.py."""
import subprocess
from pathlib import Path

import pytest

import land_merge
import ship
import spec
from core import run

GIT = ["git", "-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "commit.gpgsign=false"]
SID = "007-price-alerts"
OWN = f"docs/specs/{SID}"

SPEC_MD = """---
id: 007-price-alerts
status: {status}
---

# Price alerts

## Acceptance criteria

- **AC-007.1** Given a rule, then an email is sent.
- **AC-007.2** Given a rule, then it is called.

## Assumptions

- SMS
{extra}
## Changelog

- 2026-10-01 created
{log}"""

PLAN_MD = """---
spec_id: 007-price-alerts
shape: platform
spec_hash: {hash}
tasks:
  - {{id: t1, title: a, files: [{files}], covers: [AC-007.1], parallel_safe: true, depends_on: []{done}}}
---

## t1 - a
"""


def git(repo: Path, *args: str) -> str:
    return subprocess.run([*GIT, *args], cwd=repo, check=True, capture_output=True, text=True).stdout.strip()


def spec_text(status="approved", extra="", log="", ac1="then an email is sent.") -> str:
    return SPEC_MD.format(status=status, extra=extra, log=log).replace("then an email is sent.", ac1)


def hash_of(text: str) -> str:
    import land_specfiles
    return land_specfiles._criteria_hash(text)


def plan_text(spec_md: str, files="f.txt", done="") -> str:
    return PLAN_MD.format(hash=hash_of(spec_md), files=files, done=done)


def put(repo: Path, files: dict[str, str], msg: str) -> None:
    for name, text in files.items():
        (repo / name).parent.mkdir(parents=True, exist_ok=True)
        (repo / name).write_text(text)
        git(repo, "add", name)
    git(repo, "commit", "-q", "-m", msg)


def make(tmp_path, *, branch_spec, main_spec, branch_plan=None, main_plan=None):
    base_spec = spec_text()
    r = tmp_path / "r"
    r.mkdir()
    git(r, "init", "-q", "-b", "main")
    git(r, "config", "user.name", "t")
    git(r, "config", "user.email", "t@example.com")
    git(r, "config", "commit.gpgsign", "false")
    put(r, {f"{OWN}/spec.md": base_spec, f"{OWN}/plan.md": plan_text(base_spec), "f.txt": "base\n"}, "base")
    git(r, "checkout", "-q", "-b", "feature")
    files = {f"{OWN}/spec.md": branch_spec, "h.txt": "branch\n"}
    if branch_plan is not None:
        files[f"{OWN}/plan.md"] = branch_plan
    put(r, files, "branch")
    git(r, "checkout", "-q", "main")
    files = {f"{OWN}/spec.md": main_spec, "g.txt": "main\n"}
    if main_plan is not None:
        files[f"{OWN}/plan.md"] = main_plan
    put(r, files, "main")
    git(r, "checkout", "-q", "feature")
    return r


@pytest.fixture()
def status_vs_changelog(tmp_path):
    return make(tmp_path,
                branch_spec=spec_text(status="building", log="- 2026-12-01 building\n"),
                main_spec=spec_text(extra="- Push\n", log="- 2026-12-02 reworded\n"))


@pytest.fixture()
def both_changed(tmp_path):
    return make(tmp_path,
                branch_spec=spec_text(ac1="then two emails are sent."), main_spec=spec_text(ac1="then a push and an email are sent."),
                branch_plan=plan_text(spec_text(ac1="then two emails are sent.")))


def head_state(repo: Path) -> tuple[str, str]:
    return git(repo, "rev-parse", "HEAD"), git(repo, "status", "--porcelain")


def test_merge_base_into_settles_a_status_and_changelog_conflict_without_a_marker(status_vs_changelog):
    repo = status_vs_changelog
    lines = land_merge.merge_base_into(repo, "main", run, label="feature", own_spec=OWN)
    assert any(ln.startswith(f"settled {OWN}/spec.md") for ln in lines)
    text = (repo / OWN / "spec.md").read_text()
    assert "- Push" in text.splitlines() and "status: building" in text.splitlines()
    assert text.splitlines().count("- 2026-12-01 building") == 1 and text.splitlines().count("- 2026-12-02 reworded") == 1
    assert "<<<<<<<" not in text and git(repo, "status", "--porcelain") == ""
    assert git(repo, "merge-base", "--is-ancestor", "main", "HEAD") == ""


def test_both_sides_changing_a_criterion_is_spec_differs_and_the_merge_is_aborted(both_changed):
    repo = both_changed
    before = head_state(repo)
    with pytest.raises(land_merge.SpecDiffers) as e:
        land_merge.merge_base_into(repo, "main", run, label="feature", own_spec=OWN)
    assert e.value.paths == () and e.value.spec == SID and e.value.criteria == ("AC-007.1",)
    assert "AC-007.1" in str(e.value) and "AC-007.2" not in str(e.value) and "conflicts with" not in str(e.value)
    assert head_state(repo) == before
    assert subprocess.run(["git", "rev-parse", "-q", "--verify", "MERGE_HEAD"], cwd=repo, capture_output=True).returncode != 0


def test_a_plan_written_for_other_criteria_than_the_settled_ones_stops_on_the_hash(tmp_path):
    repo = make(tmp_path,                      # both append to the Changelog (a conflict); main also changed AC-007.1
                branch_spec=spec_text(status="building", log="- 2026-12-01 building\n"),
                main_spec=spec_text(ac1="then a push is sent.", log="- 2026-12-02 reworded\n"))
    with pytest.raises(land_merge.SpecDiffers) as e:
        land_merge.merge_base_into(repo, "main", run, label="feature", own_spec=OWN)
    assert "AC-007.1" in str(e.value) and "plan was written" in str(e.value)


def test_unsettled_paths_drops_the_own_files(status_vs_changelog):
    repo = status_vs_changelog
    before = head_state(repo)
    assert land_merge.unsettled_paths(repo, "main", run, own_spec=OWN) == []
    assert head_state(repo) == before


def test_unsettled_paths_raises_spec_differs_after_it_aborted_the_trial_merge(both_changed):
    repo = both_changed
    before = head_state(repo)
    with pytest.raises(land_merge.SpecDiffers):
        land_merge.unsettled_paths(repo, "main", run, own_spec=OWN)
    assert head_state(repo) == before


def test_without_own_spec_the_same_conflict_is_unresolvable_and_names_spec_md(status_vs_changelog):
    repo = status_vs_changelog
    with pytest.raises(land_merge.Unresolvable) as e:
        land_merge.merge_base_into(repo, "main", run, label="feature")
    assert not isinstance(e.value, land_merge.SpecDiffers) and f"{OWN}/spec.md" in e.value.paths
    assert land_merge.unsettled_paths(repo, "main", run) == [f"{OWN}/spec.md"]


def test_for_spec_names_the_spec_folder_and_falls_back_to_catch_up(tmp_path):
    repo = make(tmp_path, branch_spec=spec_text(status="building"), main_spec=spec_text())
    assert land_merge.for_spec(repo, SID).own_spec == OWN and land_merge.for_spec(repo, "007").own_spec == OWN
    assert land_merge.for_spec(repo, SID).catch_up and land_merge.for_spec(repo, SID).name == "catch-up"
    ship_only = land_merge.replace(land_merge.CATCH_UP, ship=True)      # spec 295: a ship's land, without a spec folder
    assert land_merge.for_spec(repo, "999-none") == ship_only and land_merge.for_spec(repo, None) == ship_only
    assert spec.find(repo, SID).id == SID


def test_ship_land_with_spec_differs_stops_for_a_decision(monkeypatch, tmp_path):
    repo = tmp_path / "r"
    repo.mkdir()
    escalated = []
    err = land_merge.SpecDiffers(SID, land_merge.land_specfiles.Differs("x", criteria=("AC-007.1",), what=("spec.md",)))
    st = {"spec": SID, "pr": "https://github.com/o/r/pull/1", "phase": "land", "branch": "feature/x"}
    monkeypatch.setattr(ship, "require_state", lambda r: st)
    monkeypatch.setattr(ship, "_resume_step", lambda *a, **k: None)
    monkeypatch.setattr(ship, "drop_foreign_pr", lambda *a, **k: False)
    monkeypatch.setattr(ship, "gh", lambda *a, **k: '{"state": "OPEN"}')
    monkeypatch.setattr(ship, "escalate", lambda r, reason, cause=None, **kw: escalated.append((reason, cause, kw)) or st)
    import land_bookkeeping
    import land_trace
    monkeypatch.setattr(land_trace, "lost", lambda r: None)
    monkeypatch.setattr(land_bookkeeping, "finish", lambda *a, **k: [])
    monkeypatch.setattr(ship, "_land", lambda *a, **k: (_ for _ in ()).throw(err))
    monkeypatch.setattr(ship, "run", lambda *a, **k: subprocess.CompletedProcess(a, 0, "", ""))
    import merge_lock
    monkeypatch.setattr(merge_lock, "slug_of", lambda *a: "o/r")
    monkeypatch.setattr(merge_lock, "who_of", lambda *a: "who")
    with pytest.raises(ship.LandStopped) as e:
        ship.land(repo, 1, 1)
    assert str(e.value) == str(err) and len(escalated) == 1
    reason, cause, kw = escalated[0]
    assert cause == "decision" and "AC-007.1" in reason and "conflicts with" not in reason
    assert kw["questions"] and "AC-007.1" in kw["questions"][0] and "/component:plan 007" in kw["questions"][0]
