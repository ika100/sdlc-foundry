"""Spec 261: the docs step's phase is recorded although the mutation check is collected just before it (AC-261.12)."""
import pytest
import test_152_mutation as m
from test_152_mutation import passing_when
from test_211_bookkeeping import _env, begin_build, build_markers  # noqa: F401  (fixture)
from test_runs import clock, mem, store  # noqa: F401  (fixtures)

import runs
import spec
import spec_docs


@pytest.mark.parametrize(("docs", "after_mutate", "in_the_end"), [
    ("needed", [], ["build:docs", "build:image"]),
    ("none", ["build:image"], ["build:image"]),          # no docs step: the marker stays where it was, and only goes forward
])
def test_the_image_phase_waits_for_a_docs_step(tmp_path, monkeypatch, store, docs, after_mutate, in_the_end):  # noqa: F811  AC-261.12
    monkeypatch.setattr(spec, "repo_shape", lambda root: "service-python")
    root = tmp_path / "r"
    (root / "src/app").mkdir(parents=True)
    (root / "src/app/rules.py").write_text(m.BASE)
    (root / "tests").mkdir()
    (root / "tests/test_rules.py").write_text("def test_ac_007_1(): ...  # AC-007.1\n")
    from test_ship import git
    from test_spec import make
    make(root, plan=False)
    git(root, "init", "-q", "-b", "main")
    git(root, "config", "user.name", "t")
    git(root, "config", "user.email", "t@t")
    git(root, "add", "-A")
    git(root, "commit", "-qm", "base")
    git(root, "checkout", "-qb", "feature/007")
    (root / "src/app/rules.py").write_text(m.CHANGED)
    git(root, "commit", "-qam", "feature")
    monkeypatch.setattr(m.mutation, "run_tests", passing_when((30, True)))
    monkeypatch.setattr(spec_docs, "decide", lambda *_: {"docs": docs})
    monkeypatch.chdir(root)
    rid = begin_build(root)
    (spec.find(root, "007").dir / "verification.md").write_text("# Verification\n\n**Result:** pass\n")
    assert spec.main(["--repo", str(root), "mutate", "007", "--base", "main", "--write"]) == 0
    assert build_markers(rid) == after_mutate
    runs.mark(root, "build:docs")
    runs.main(["phase", "build:image", "--dir", str(root)])
    assert build_markers(rid) == in_the_end
