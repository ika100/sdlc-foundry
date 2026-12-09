"""Spec 239 acceptance tests: the PR lists the deferred approvals (AC-239.4) and a land with pending ones still merges (AC-239.8).

Seams: `deferred_pr.section` / `deferred_pr.apply` (design.md, PR block); `cplat component ship pr` on the spec 126 world (fake `gh`,
recorded push and CI); `cplat component ship land` on the spec 171 world (a bare repository stands for GitHub, a `gh` stub answers).
The ledger is written as design.md fixes it, under `CPLAT_RUNS_DIR`.
"""
import re

import pytest

import runs_built
import ship
from land171_world import make_world
from support_239 import FILE, SPEC, WHY, ledger_entry, write_ledger
from test_ship import repo  # noqa: F401  (fixture)
from test_ship_pr_126 import world as pr_world  # noqa: F401  (fixture)

SLUG = "acme/shop-api"
DIFF = "+2/-2 lines; tests changed: test_alert; assertion lines changed: 0"


@pytest.fixture(autouse=True)
def runs_dir(tmp_path, monkeypatch):
    monkeypatch.setenv("CPLAT_RUNS_DIR", str(tmp_path / "runs-239"))


def entries():
    return [ledger_entry(FILE, repo=SLUG, diff=DIFF, task="t2"),
            ledger_entry("tests/test_hooks.py", repo=SLUG, rule="answer", reason="the hook is read from the env", task="t3",
                         status="confirmed"),
            ledger_entry("tests/test_other.py", repo="another/repo", reason="belongs to another repository"),
            ledger_entry("tests/test_later.py", repo=SLUG, spec_id="008-later", reason="belongs to another spec")]


# ---------------- AC-239.4: the PR block ----------------

def test_the_section_lists_each_entry_of_the_spec_with_the_two_commands_ac_239_4(repo):  # AC-239.4
    import deferred_pr
    write_ledger(entries())
    block = deferred_pr.section(repo, SPEC)
    lines = block.splitlines()
    assert lines[0] == deferred_pr.START == "<!-- cplat:deferred-tests -->" and lines[-1] == deferred_pr.END
    assert any(ln.startswith("#") and "Deferred test approvals" in ln for ln in lines)
    for f in (FILE, "tests/test_hooks.py"):
        assert f in block
    for needle in ("task t2", "assertions kept", WHY, DIFF, "task t3", "answer", "the hook is read from the env", "confirmed"):
        assert needle in block, needle
    assert f"cplat spec deferred confirm 007 {FILE} --reason '" in block
    assert f"cplat spec deferred revert 007 {FILE}" in block
    assert "tests/test_other.py" not in block and "tests/test_later.py" not in block      # another repository, another spec


def test_the_section_is_none_without_entries_ac_239_4(repo):  # AC-239.4
    import deferred_pr
    assert deferred_pr.section(repo, SPEC) is None
    write_ledger(entries()[2:])
    assert deferred_pr.section(repo, SPEC) is None


def test_apply_replaces_an_earlier_block_inserts_after_how_built_or_appends_ac_239_4():  # AC-239.4
    import deferred_pr
    block = f"{deferred_pr.START}\n## Deferred test approvals\n\n- `{FILE}`\n{deferred_pr.END}"
    how = f"{runs_built.START}\n<details><summary>How this was built</summary>\n\nx\n\n</details>\n{runs_built.END}"
    appended = deferred_pr.apply("## Summary\n\nDid it.\n", block)
    assert appended.startswith("## Summary") and appended.count(deferred_pr.START) == 1 and appended.rstrip().endswith(deferred_pr.END)
    body = f"## Summary\n\n{how}\n\nTrailer.\n"
    inserted = deferred_pr.apply(body, block)
    assert inserted.index(runs_built.END) < inserted.index(deferred_pr.START) < inserted.index("Trailer.")
    newer = block.replace(f"- `{FILE}`", "- `tests/test_new.py`")
    replaced = deferred_pr.apply(inserted, newer)
    assert replaced.count(deferred_pr.START) == 1 and "tests/test_new.py" in replaced and f"`{FILE}`" not in replaced
    assert deferred_pr.apply(replaced, newer) == replaced


def create_body(w):
    (create,) = w.gh.has("pr", "create")
    with open(create[create.index("--body-file") + 1]) as f:
        return f.read()


def test_ship_pr_writes_the_deferred_block_into_the_body_ac_239_4(pr_world):  # AC-239.4
    write_ledger(entries())
    assert pr_world.pr() == 0
    body = create_body(pr_world)
    assert body.count("<!-- cplat:deferred-tests -->") == 1 and "Deferred test approvals" in body
    assert FILE in body and WHY in body and DIFF in body and "assertions kept" in body and "task t2" in body
    assert f"cplat spec deferred confirm 007 {FILE}" in body and f"cplat spec deferred revert 007 {FILE}" in body
    assert "tests/test_later.py" not in body


def test_ship_pr_updates_the_body_of_a_reused_pr_with_the_block_ac_239_4(pr_world):  # AC-239.4
    from test_ship_pr_126 import PR_URL as OPEN_URL
    from test_ship_pr_126 import TITLE
    write_ledger(entries())
    pr_world.gh.open = [{"number": 7, "url": OPEN_URL, "title": TITLE, "labels": [], "isDraft": False}]
    assert pr_world.pr() == 0
    (edit,) = [c for c in pr_world.gh.has("pr", "edit") if "--body-file" in c]
    with open(edit[edit.index("--body-file") + 1]) as f:
        body = f.read()
    assert "Deferred test approvals" in body and FILE in body


# ---------------- AC-239.8: pending approvals do not block the merge ----------------

@pytest.fixture()
def land_world(tmp_path, monkeypatch):
    return make_world(tmp_path, monkeypatch)


def land(w, capsys):
    capsys.readouterr()
    rc = w.land("ship")
    cap = capsys.readouterr()
    return rc, cap.out + cap.err


def test_a_land_with_pending_deferred_approvals_merges_and_says_so_ac_239_8(land_world, capsys):  # AC-239.8
    write_ledger([ledger_entry(FILE, repo=SLUG), ledger_entry("tests/test_hooks.py", repo=SLUG, rule="answer"),
                  ledger_entry("tests/test_done.py", repo=SLUG, status="confirmed"),
                  ledger_entry("tests/test_gone.py", repo=SLUG, status="reverted"),
                  ledger_entry("tests/test_other.py", repo="another/repo")])
    rc, out = land(land_world, capsys)
    assert rc == 0, out
    assert len(land_world.events("merged")) == 1                           # they do not block the merge
    lines = [ln for ln in out.splitlines() if "pending deferred test approval" in ln]
    assert len(lines) == 1
    assert re.fullmatch(r"merged with 2 pending deferred test approval\(s\): confirm or revert with cplat spec deferred "
                        r"007", lines[0].strip()), lines[0]
    assert "tests/test_done.py" not in out and "tests/test_other.py" not in out   # settled ones and other repositories do not count


def test_a_no_merge_ship_stays_unmerged_and_prints_no_merged_line_ac_239_8(land_world, capsys):  # AC-239.8
    write_ledger([ledger_entry(FILE, repo=SLUG)])
    st = ship.load_state(land_world.repo)
    st["merge"] = False
    ship.save_state(land_world.repo, st)
    rc, out = land(land_world, capsys)
    assert rc == 0, out
    assert land_world.events("merged") == []
    assert not any(ln.startswith("merged ") for ln in out.splitlines())
    assert "pending deferred test approval" not in out
