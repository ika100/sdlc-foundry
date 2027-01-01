"""Spec 188 acceptance tests: `check` of the `## Notes for the architect` section (AC-188.5 check side).

Git worlds and the fake `gh` come from support_183."""
import pytest

import spec
from support_183 import SPEC_TEXT, add_spec, fake_gh, world


@pytest.fixture(autouse=True)
def no_shape(monkeypatch):
    monkeypatch.setattr(spec, "repo_shape", lambda root: None)


def run(repo, capsys, *argv):
    capsys.readouterr()
    rc = spec.main(["--repo", str(repo), *argv])
    out = capsys.readouterr()
    return rc, out.out, out.err


@pytest.fixture()
def repo(tmp_path, monkeypatch):
    r = world(tmp_path, main_specs=("175-base",))
    fake_gh(tmp_path, monkeypatch, prs={})
    return r


NOTES = SPEC_TEXT.replace(
    "## Non-goals", "## Assumptions\n\n- **A1** The export is CSV. (affects AC-001.1) (decided in explore)\n\n"
    "## Notes for the architect\n\n- Use a streaming writer.\n- **AC-001.9** Given a hint, when read, then it is no criterion.\n\n"
    "## Non-goals")


def spec_of(repo, text):
    d = add_spec(repo, "901-notes", text)
    return spec.read(d)


def test_a_notes_for_the_architect_section_passes_check_ac_188_5(repo, capsys):  # AC-188.5
    spec_of(repo, NOTES.format(name="901-notes", num="901", title="Notes"))
    rc, out, err = run(repo, capsys, "check", "901-notes")
    assert rc == 0, out + err


def test_notes_bullets_are_no_criteria_and_outside_the_hash_ac_188_5(repo):  # AC-188.5
    with_notes = spec_of(repo, NOTES.format(name="901-notes", num="901", title="Notes"))
    plain = spec.Spec(with_notes.dir, with_notes.meta, with_notes.body.split("## Notes for the architect")[0] + "## Non-goals"  # interface: the section heading cplat spec splits on
                      + with_notes.body.split("## Non-goals", 1)[1])
    assert with_notes.active_acs() == ["AC-901.1"] == plain.active_acs()
    assert with_notes.ac_hash() == plain.ac_hash()
    assert "notes for the architect" in spec.sections(with_notes.body)
