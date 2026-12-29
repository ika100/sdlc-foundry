"""Spec 292 guard tests: AC-292.2, a build or ship without the option takes today's path unchanged.

These pass before the feature exists and must keep passing: they guard the unchanged behaviour (spec 292 marks AC-292.2 `guard`).
"""
import inspect
import json
from pathlib import Path

import cplat
import headless
import mutation
import ship
from support_292 import SID, git, make_repo, commit

ROOT = Path(__file__).resolve().parents[2]
CPLAT = ROOT / "scripts" / "cplat"


def test_nothing_that_starts_work_by_itself_adds_the_option_ac_292_2():  # AC-292.2  (guard)
    files = [*CPLAT.glob("dispatch*.py"), *CPLAT.glob("appship*.py"), CPLAT / "nextstate.py", CPLAT / "briefing.py",
             *(ROOT / "plugins" / "system").rglob("*.md")]
    assert len(files) > 5
    offenders = [str(f.relative_to(ROOT)) for f in files if "--one-session" in f.read_text(errors="ignore")]
    assert offenders == []


def test_a_headless_session_without_the_option_keeps_its_agent_tools_ac_292_2(monkeypatch):  # AC-292.2  (guard)
    monkeypatch.delenv("CPLAT_HEADLESS_LEAN", raising=False)
    args = headless.session_tools(f"/component:ship {SID}")
    tools = args[args.index("--tools") + 1].split(",")
    assert "Agent" in tools and "SendMessage" in tools


def test_the_fault_check_without_the_option_keeps_90_seconds_and_the_traced_tests_ac_292_2():  # AC-292.2  (guard)
    params = inspect.signature(mutation.mutate).parameters
    assert params["budget"].default == 90 and params["limit"].default == 20
    assert mutation.BUDGET == 90 and mutation.MAX_MUTANTS == 20


def test_a_ship_start_without_the_option_merges_and_plans_as_before_ac_292_2(tmp_path, monkeypatch, capsys):  # AC-292.2  (guard)
    repo = make_repo(tmp_path, monkeypatch, shape="service-python")
    (repo / ".copier-answers.yml").write_text("_src_path: gh:ika100/sdlc-foundry/templates/service-python\nproject_name: work\n")
    commit(repo, "chore: copier answers")
    capsys.readouterr()
    assert cplat.main(["component", "ship", "--repo", str(repo), "start", SID]) == 0
    out = capsys.readouterr().out
    assert "one-session" not in out
    st = ship.load_state(repo)
    assert st["phase"] == "plan" and st["merge"] is True and "one-session" not in json.dumps(st)
    assert git(repo, "rev-parse", "--abbrev-ref", "HEAD") in ("main", f"feature/{SID}")
