"""Spec 299 acceptance tests: the command-line parts of explore are removed (AC-299.5) and nothing reads `explored` (AC-299.6).

Seams: `cplat.main` for the removed names, `spec.main` in the git worlds of `support_183`, `cplat platform retro` in the world of
`test_retro_cli`. The contract is design.md, section "cplat". A refused call is a SystemExit(2) from argparse, or the return value 2."""
import json
import sys

import pytest

import core
import cplat
import headless
import spec
from retro_world import build, tracker  # noqa: F401  (tracker: fixture of `world`)
from support_183 import add_spec, fake_gh, world as make_world
from test_retro_cli import world  # noqa: F401  (fixture)
from test_runs import clock, mem, store  # noqa: F401  (fixtures of `world`)

ROOT = core.PLATFORM_ROOT


def no_explore_kill_rule(text):
    return not [ln for ln in text.splitlines() if "kill rule" in ln.lower() and "explore" in ln.lower()]


RETIRED = '`cplat explore` was retired in 7.0: use `cplat spec related "<topic>"`\n'


def call(main, argv, capsys):
    """(exit code, stdout, stderr) of a call that may end in SystemExit."""
    capsys.readouterr()
    try:
        rc = main(argv)
    except SystemExit as e:
        rc = e.code
    out = capsys.readouterr()
    return rc, out.out, out.err


@pytest.fixture()
def repo(tmp_path, monkeypatch):
    monkeypatch.setattr(spec, "repo_shape", lambda root: None)
    r = make_world(tmp_path, main_specs=("175-base",))
    fake_gh(tmp_path, monkeypatch, prs={})
    return r


def run(repo, capsys, *argv):
    return call(spec.main, ["--repo", str(repo), *argv], capsys)


def folders(repo):
    return sorted(p.name for p in (repo / "docs" / "specs").iterdir())


# ---------------- AC-299.5 ----------------

@pytest.mark.parametrize("argv", [[], ["context", "invoice export"], ["--json"], ["anything", "at", "all"]])
def test_cplat_explore_exits_2_with_the_one_line_pointer_ac_299_5(argv, capsys, monkeypatch):  # AC-299.5
    monkeypatch.delitem(sys.modules, "explore", raising=False)
    rc, out, err = call(cplat.main, ["explore", *argv], capsys)
    assert (rc, out, err) == (2, "", RETIRED)
    assert "explore" not in sys.modules, "nothing is imported"


def test_the_usage_text_has_no_explore_line_and_spec_related_works_as_before_ac_299_5(tmp_path, capsys):  # AC-299.5
    assert "explore" not in cplat.__doc__.lower()
    spec_related_is_unchanged(tmp_path, capsys)


def test_spec_new_explored_is_a_usage_error_and_creates_nothing_ac_299_5(repo, capsys):  # AC-299.5
    before = folders(repo)
    rc, out, err = run(repo, capsys, "new", "--no-shape", "--explored", "Fresh feature")
    assert rc == 2 and out == "" and "unrecognized arguments: --explored" in err
    assert folders(repo) == before


def test_spec_discard_is_a_usage_error_and_removes_nothing_ac_299_5(repo, capsys):  # AC-299.5
    d = add_spec(repo, "901-draft")
    rc, out, err = run(repo, capsys, "discard", "901-draft")
    assert rc == 2 and out == "" and "invalid choice: 'discard'" in err
    assert d.is_dir()


def test_the_explore_stop_benchmark_is_a_usage_error_and_starts_nothing_ac_299_5(capsys, monkeypatch):  # AC-299.5
    started = []
    monkeypatch.setattr(headless, "main", lambda argv: started.append(argv) or 0)
    rc, out, err = call(cplat.main, ["platform", "runs", "benchmark", "explore-stop"], capsys)
    assert rc == 2 and out == "" and "invalid choice: 'explore-stop'" in err
    assert started == []


def add_numbered(root, n, title, status="done"):
    d = root / "docs" / "specs" / f"{n:03d}-invoice-{n}"
    d.mkdir(parents=True)
    (d / "spec.md").write_text(f"---\nspec_id: {n:03d}-invoice-{n}\ntitle: {title}\nstatus: {status}\npriority: P1\n---\n\n# {n:03d}\n\n"
                               f"## Problem\n\nInvoice export.\n\n## Acceptance criteria\n\n- **AC-{n:03d}.1** Given a, when b, then c.\n")


def spec_related_is_unchanged(tmp_path, capsys):
    root = tmp_path / "repo"
    root.mkdir()
    (root / ".platform-settings.yml").write_text("shape: platform\n")
    for n in range(1, 8):
        add_numbered(root, n, f"Invoice feature {n}", "done" if n % 2 else "approved")
    add_numbered(root, 8, "Login page")
    rc, out, _ = call(cplat.main, ["spec", "--repo", str(root), "related", "invoice", "export", "--limit", "3", "--json"], capsys)
    rows = json.loads(out)
    assert rc == 0 and [r["id"] for r in rows] == ["007-invoice-7", "006-invoice-6", "005-invoice-5"]
    assert set(rows[0]) == {"id", "title", "status"}
    rc, out, _ = call(cplat.main, ["spec", "--repo", str(root), "related", "login"], capsys)
    assert rc == 0 and out.splitlines() == ["008-invoice-8  done  Login page"]
    rc, out, _ = call(cplat.main, ["spec", "--repo", str(root), "related", "kubernetes"], capsys)
    assert rc == 0 and out.strip() == ""


# ---------------- AC-299.6 ----------------

def test_an_explored_true_line_stays_accepted_and_list_json_has_no_explored_field_ac_299_6(repo, capsys):  # AC-299.6
    add_spec(repo, "901-old")
    p = repo / "docs" / "specs" / "901-old" / "spec.md"
    p.write_text(p.read_text().replace("status: draft\n", "status: draft\nexplored: true\n"))
    rc, out, err = run(repo, capsys, "check", "901-old")
    assert rc == 0, out + err
    assert "explored: true" in p.read_text().splitlines()
    real = [f for f in (ROOT / "docs" / "specs").glob("*/spec.md") if "explored: true" in f.read_text().split("---")[1].splitlines()]
    assert len(real) == 18, "the explored: true lines of the existing specs stay as history"
    broken = repo / "docs" / "specs" / "180-broken"
    broken.mkdir()
    (broken / "spec.md").write_text("no front matter at all\n")
    for extra in ((), ("--detail",)):
        rc, out, _ = run(repo, capsys, "list", "--all", "--json", *extra)
        table = {r["id"]: r for r in json.loads(out)}
        assert rc == 0 and {"175-base", "901-old", "180-broken"} <= set(table)
        assert all("explored" not in r for r in table.values())


def test_the_retro_report_has_no_explore_section_and_no_kill_rule_ac_299_6(world, tmp_path, monkeypatch, capsys):  # AC-299.6
    root = tmp_path / "platform"
    (root / "docs").mkdir(parents=True)
    (root / "docs" / "CHANGELOG.md").write_text("# Changelog\n\n## [5.20.0] - 2026-11-13\n\n- Added: `/component:explore` (spec 188).\n")
    d = root / "docs" / "specs" / "001-s1"
    d.mkdir(parents=True)
    (d / "spec.md").write_text("---\nspec_id: 001-s1\ntitle: S1\nstatus: done\npriority: P1\nexplored: true\n---\n\n# 001\n\n## Problem\n\nx\n\n"
                               "## Acceptance criteria\n\n- **AC-001.1** Given a, when b, then c.\n\n## Non-goals\n\n- None\n\n"
                               "## Open questions\n\nNone.\n\n## Changelog\n\n- 2026-11-14 created\n")
    monkeypatch.setattr(core, "PLATFORM_ROOT", root)
    assert cplat.main(["platform", "retro", "--json"]) == 0
    assert "explore" not in json.loads(capsys.readouterr().out)
    assert cplat.main(["platform", "retro"]) == 0
    printed = capsys.readouterr().out
    assert "## Explore" not in printed and no_explore_kill_rule(printed)


def test_an_old_stored_report_with_an_explore_key_renders_without_it_ac_299_6(tmp_path):  # AC-299.6
    import inspect
    import retro_report
    assert "explore" not in inspect.signature(retro_report.build).parameters
    report = build()
    report["explore"] = {"release": None}
    text = retro_report.render_private(report, "## Proposals\n1. A proposal")
    assert "## Explore" not in text and no_explore_kill_rule(text)
