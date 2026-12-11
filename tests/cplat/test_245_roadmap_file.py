"""Spec 245 acceptance tests: the roadmap file and the spec field (AC-245.1, AC-245.2).

The parser is `cplat.roadmap.parse` (design.md, Contract); the commands are `cplat spec check`, `cplat spec new --roadmap` and
`cplat roadmap`. Specs and git worlds come from support_183 and support_245."""
import json
import re

import pytest

import spec
from support_183 import add_spec, commit_all, fake_gh, world  # noqa: F401  (fixtures and builders)
from support_245 import ROADMAP, Repo, get, roadmap_cli, run_cli, spec_md


@pytest.fixture(autouse=True)
def no_shape(monkeypatch):
    monkeypatch.setattr(spec, "repo_shape", lambda root: None)


@pytest.fixture()
def repo(tmp_path, monkeypatch):
    r = world(tmp_path, main_specs=("175-base",))
    fake_gh(tmp_path, monkeypatch, prs={})
    return r


def check(repo, capsys, *ids):
    capsys.readouterr()
    rc = spec.main(["--repo", str(repo), "check", *ids])
    out = capsys.readouterr()
    return rc, out.out + out.err


def write_roadmap(repo, text):
    (repo / "docs").mkdir(exist_ok=True)
    (repo / "docs" / "roadmap.md").write_text(text)


def parsed(text):
    import roadmap
    return roadmap.parse(text)


def sections(doc):
    return get(doc, "sections")


def ids(doc, section):
    return [get(i, "id") for i in sections(doc)[section]]


# ---------------- AC-245.1: the file ----------------

def test_items_are_read_with_id_goal_section_and_open_question_ac_245_1():  # AC-245.1
    doc = parsed(ROADMAP)
    assert get(doc, "errors") == []
    assert list(sections(doc)) == ["Now", "Next", "Later", "Done"]
    assert ids(doc, "Now") == ["offline-mode", "a-second"]
    assert ids(doc, "Next") == ["reminders"] and ids(doc, "Later") == ["shared-boards"] and ids(doc, "Done") == ["postgres-storage"]
    first = sections(doc)["Now"][0]
    assert get(first, "goal") == "tasks can be edited without a connection"
    assert get(first, "open") == "sync on every edit or on reconnect"
    assert get(first, "section") == "Now"
    assert get(sections(doc)["Now"][1], "open") is None


def test_everything_else_in_the_file_is_ignored_ac_245_1():  # AC-245.1
    text = ("# Title\n\nSome words.\n\n- **not-an-item**: before any section\n\n## Now\n\n- **real**: a goal\n\nA paragraph under Now.\n\n"
            "## Notes\n\n- **ignored**: under another heading\n- a plain bullet\n\n## Later\n\n- **kept**: still read\n")
    doc = parsed(text)
    assert get(doc, "errors") == []
    assert ids(doc, "Now") == ["real"] and ids(doc, "Later") == ["kept"]
    assert ids(doc, "Next") == [] and ids(doc, "Done") == []


def test_a_section_may_be_missing_or_empty_and_a_goal_may_be_wrapped_ac_245_1():  # AC-245.1
    doc = parsed("## Now\n\n- **wrapped**: a goal that an editor\n  wrapped onto a second line\n  Open: a question\n    wrapped too\n\n## Done\n")
    assert get(doc, "errors") == []
    [item] = sections(doc)["Now"]
    assert get(item, "goal") == "a goal that an editor wrapped onto a second line"
    assert get(item, "open") == "a question wrapped too"
    assert sections(doc)["Done"] == []


@pytest.mark.parametrize("text,problem", [
    ("## Now\n\n- **Bad_Id**: goal\n",
     "item id 'Bad_Id' is not kebab-case (lowercase letters, digits and hyphens, starting with a letter)"),
    ("## Now\n\n- **9lives**: goal\n",
     "item id '9lives' is not kebab-case (lowercase letters, digits and hyphens, starting with a letter)"),
    ("## Now\n\n- **dup**: one\n\n## Later\n\n- **dup**: two\n", "item 'dup' appears twice (Now, Later)"),
    ("## Now\n\n- **dup**: one\n- **dup**: two\n", "item 'dup' appears twice (Now, Now)"),
    ("## Now\n\n- just a note\n", "line 3: '- just a note' under ## Now is not an item line (- **<item-id>**: <goal>)"),
    ("## Now\n\n- **ok**: fine\n\n## Now\n", "heading '## Now' appears twice"),
])
def test_each_file_error_has_its_problem_text_ac_245_1(text, problem):  # AC-245.1
    assert problem in get(parsed(text), "errors")


def test_a_bad_id_is_no_item_and_a_duplicate_keeps_its_first_ac_245_1():  # AC-245.1
    doc = parsed("## Now\n\n- **BadId**: x\n- **twice**: first\n\n## Next\n\n- **twice**: second\n")
    assert ids(doc, "Now") == ["twice"] and ids(doc, "Next") == []   # a duplicate keeps its first occurrence
    assert get(sections(doc)["Now"][0], "goal") == "first"


def test_load_returns_none_without_the_file_ac_245_1(tmp_path):  # AC-245.1
    import roadmap
    assert roadmap.load(tmp_path) is None
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "roadmap.md").write_text(ROADMAP)
    assert ids(roadmap.load(tmp_path), "Now") == ["offline-mode", "a-second"]


BAD_FILES = [
    ("## Now\n\n- **Bad_Id**: goal\n", "item id 'Bad_Id' is not kebab-case"),
    ("## Now\n\n- **dup**: one\n\n## Later\n\n- **dup**: two\n", "item 'dup' appears twice (Now, Later)"),
    ("## Now\n\n- a loose bullet\n", "is not an item line (- **<item-id>**: <goal>)"),
    ("## Later\n\n## Later\n", "heading '## Later' appears twice"),
]


@pytest.mark.parametrize("text,problem", BAD_FILES)
def test_spec_check_prints_each_file_error_and_fails_ac_245_1(repo, capsys, text, problem):  # AC-245.1
    write_roadmap(repo, text)
    rc, out = check(repo, capsys)
    assert rc == 1
    assert any(ln.startswith("ERROR: docs/roadmap.md: ") and problem in ln for ln in out.splitlines()), out


@pytest.mark.parametrize("text,problem", BAD_FILES)
@pytest.mark.parametrize("flags", [[], ["--json"]])
def test_cplat_roadmap_prints_the_errors_and_no_view_ac_245_1(tmp_path, capsys, text, problem, flags):  # AC-245.1
    r = Repo(tmp_path / "r")
    r.write("docs/roadmap.md", text)
    r.commit("roadmap")
    rc, out, err = roadmap_cli(capsys, r, *flags)
    assert rc == 1
    lines = [ln for ln in (out + err).splitlines() if ln.strip()]
    assert lines and all(ln.startswith("ERROR: docs/roadmap.md: ") for ln in lines), out + err
    assert any(problem in ln for ln in lines)


def test_spec_check_accepts_a_good_file_with_ignored_text_ac_245_1(repo, capsys):  # AC-245.1
    write_roadmap(repo, ROADMAP + "\n## Notes\n\n- anything goes here\n")
    rc, out = check(repo, capsys)
    assert rc == 0, out
    assert "roadmap" not in out.lower().replace("docs/roadmap.md", "")
    write_roadmap(repo, ROADMAP + "\n## Notes\n\n- anything goes here\n\n## Later\n")      # a heading twice is an error
    rc, out = check(repo, capsys)
    assert rc == 1 and "ERROR: docs/roadmap.md: heading '## Later' appears twice" in out


# ---------------- AC-245.2: the link ----------------

def add(repo, sid, roadmap=None, status="draft", raw=None):
    text = raw if raw is not None else spec_md(sid, "A feature", status=status, roadmap=roadmap)
    return add_spec(repo, sid, text)


def spec_errors(out, sid):
    return [ln for ln in out.splitlines() if ln.startswith("ERROR:") and sid in ln]


@pytest.mark.parametrize("item", ["offline-mode", "reminders", "shared-boards", "postgres-storage"])
def test_a_spec_naming_an_item_of_any_section_passes_ac_245_2(repo, capsys, item):  # AC-245.2
    write_roadmap(repo, ROADMAP)
    add(repo, "180-linked", item)
    rc, out = check(repo, capsys, "180-linked")
    assert rc == 0, out
    write_roadmap(repo, ROADMAP.replace(f"**{item}**", "**renamed-item**"))      # the item is gone: the spec fails
    rc, out = check(repo, capsys, "180-linked")
    assert rc == 1 and f"roadmap '{item}' names no item of docs/roadmap.md" in out


def test_a_value_that_is_not_one_item_id_is_reported_ac_245_2(repo, capsys):  # AC-245.2
    write_roadmap(repo, ROADMAP)
    for n, value in enumerate(["Two Words", "Upper", "5"], 181):
        add(repo, f"{n}-bad", value)
    for n in (181, 182, 183):
        rc, out = check(repo, capsys, f"{n}-bad")
        assert rc == 1 and any("roadmap must be one item id" in ln for ln in spec_errors(out, f"{n}-bad")), out


def test_a_value_without_a_roadmap_file_is_reported_ac_245_2(repo, capsys):  # AC-245.2
    add(repo, "180-linked", "offline-mode")
    rc, out = check(repo, capsys, "180-linked")
    assert rc == 1
    assert any("roadmap 'offline-mode' but this repo has no docs/roadmap.md" in ln for ln in spec_errors(out, "180-linked")), out


def test_a_value_that_names_no_item_lists_the_items_in_file_order_ac_245_2(repo, capsys):  # AC-245.2
    write_roadmap(repo, ROADMAP)
    add(repo, "180-linked", "no-such-item")
    rc, out = check(repo, capsys, "180-linked")
    assert rc == 1
    want = ("roadmap 'no-such-item' names no item of docs/roadmap.md "
            "(items: offline-mode, a-second, reminders, shared-boards, postgres-storage)")
    assert any(want in ln for ln in spec_errors(out, "180-linked")), out


def test_the_listing_says_none_for_a_file_without_items_ac_245_2(repo, capsys):  # AC-245.2
    write_roadmap(repo, "## Now\n")
    add(repo, "180-linked", "anything")
    rc, out = check(repo, capsys, "180-linked")
    assert rc == 1 and "names no item of docs/roadmap.md (items: none)" in out


def test_a_superseded_spec_is_not_checked_ac_245_2(repo, capsys):  # AC-245.2
    write_roadmap(repo, ROADMAP)
    d = add(repo, "180-old", "no-such-item", status="superseded")
    rc, out = check(repo, capsys, "180-old")
    assert rc == 0, out
    f = d / "spec.md"
    f.write_text(f.read_text().replace("status: superseded", "status: draft"))     # the same spec, no longer superseded
    rc, out = check(repo, capsys, "180-old")
    assert rc == 1 and "names no item" in out


def test_the_field_moves_neither_status_nor_criteria_hash_ac_245_2(repo, capsys):  # AC-245.2
    write_roadmap(repo, ROADMAP)
    d = add(repo, "180-linked", None, status="approved")
    before = spec.read(d)
    f = d / "spec.md"
    f.write_text(f.read_text().replace("priority: P1\n", "priority: P1\nroadmap: offline-mode\n", 1))
    rc, out = check(repo, capsys, "180-linked")
    assert rc == 0, out
    after = spec.read(d)
    assert (after.status, after.ac_hash()) == (before.status, before.ac_hash())
    f.write_text(f.read_text().replace("roadmap: offline-mode", "roadmap: no-such-item"))
    rc, out = check(repo, capsys, "180-linked")
    assert rc == 1 and "names no item" in out          # the field is read; a change of it still leaves status and hash alone
    changed = spec.read(d)
    assert (changed.status, changed.ac_hash()) == (before.status, before.ac_hash())


def new_spec(repo, capsys, *argv):
    capsys.readouterr()
    try:
        rc = spec.main(["--repo", str(repo), "new", "--no-shape", *argv])
    except SystemExit as e:
        rc = e.code
    out = capsys.readouterr()
    return rc, out.out, out.err


def front(repo, name):
    return (repo / "docs" / "specs" / name / "spec.md").read_text().split("---")[1].strip().splitlines()


def test_spec_new_with_roadmap_writes_the_field_as_its_last_key_ac_245_2(repo, capsys):  # AC-245.2
    write_roadmap(repo, ROADMAP)
    rc, out, err = new_spec(repo, capsys, "Offline editing", "--roadmap", "offline-mode")
    assert rc == 0, err
    name = out.strip().splitlines()[0].split("/")[2]
    assert front(repo, name)[-1] == "roadmap: offline-mode"
    rc, out = check(repo, capsys, name)
    assert rc == 0, out


@pytest.mark.parametrize("value,problem,file", [
    ("no-such-item", "roadmap 'no-such-item' names no item of docs/roadmap.md (items: offline-mode, a-second, reminders, "
                     "shared-boards, postgres-storage)", True),
    ("offline-mode", "roadmap 'offline-mode' but this repo has no docs/roadmap.md", False),
    ("Two Words", "roadmap must be one item id", True),
])
def test_spec_new_with_a_bad_item_exits_1_and_creates_no_spec_ac_245_2(repo, capsys, value, problem, file):  # AC-245.2
    if file:
        write_roadmap(repo, ROADMAP)
    folders = sorted(p.name for p in (repo / "docs" / "specs").iterdir())
    rc, out, err = new_spec(repo, capsys, "Offline editing", "--roadmap", value)
    assert rc == 1 and problem in out + err, (out, err)
    assert sorted(p.name for p in (repo / "docs" / "specs").iterdir()) == folders


def test_roadmap_with_from_plan_exits_2_ac_245_2(repo, capsys):  # AC-245.2
    with pytest.raises(SystemExit) as e:
        spec.main(["--repo", str(repo), "new", "--roadmap", "offline-mode", "--from-plan", "p", "r"])
    assert e.value.code == 2
    err = capsys.readouterr().err
    assert "unrecognized arguments" not in err and "--roadmap" in err and "--from-plan" in err


def test_a_component_spec_from_a_plan_gets_no_roadmap_field_and_passes_ac_245_2(tmp_path, repo, capsys):  # AC-245.2
    sysrepo = tmp_path / "sys"
    (sysrepo / "docs" / "plan").mkdir(parents=True)
    (sysrepo / "docs" / "specs" / "001-offline").mkdir(parents=True)
    (sysrepo / "docs" / "specs" / "001-offline" / "spec.md").write_text(
        spec_md("001-offline", "Offline", "approved", "offline-mode", shape="gitops-app"))
    plan = sysrepo / "docs" / "plan" / "001-offline.md"
    plan.write_text("---\nplan_id: 001-offline\nspec: 001-offline\ngitops_app: acme/sys\nstatus: draft\nrepos:\n"
                    "  - {id: api, shape: service-python, acs: [AC-001.1]}\n---\n\n# Plan\n")
    with pytest.raises(SystemExit) as refused:         # the flag exists and is refused together with --from-plan
        spec.main(["--repo", str(repo), "new", "--roadmap", "offline-mode", "--from-plan", str(plan), "api"])
    assert refused.value.code == 2 and "unrecognized arguments" not in capsys.readouterr().err
    capsys.readouterr()
    try:
        rc = spec.main(["--repo", str(repo), "new", "--from-plan", str(plan), "api"])
    except SystemExit as e:
        rc = e.code
    out = capsys.readouterr()
    assert rc == 0, out.err
    name = out.out.strip().splitlines()[0].split("/")[2]
    assert not any(ln.startswith("roadmap:") for ln in front(repo, name))
    rc, text = check(repo, capsys, name)         # this repo has no roadmap file: no error about the field
    assert "roadmap" not in text.lower()
