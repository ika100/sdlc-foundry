"""Spec 227 acceptance tests, seeing the extras from the repo (AC-227.7): the `EXTRAS:` lines of `devbox run render` and
`devbox run check`. The doctor rows are in test_227_doctor.py.

Contract: design.md, "Output lines (success)"."""
import pytest
import yaml

from cluster_fixtures import cluster_repo, render
from support_201 import multi, setup
from support_227 import HOME, LOCAL, app, check, extra, lines, ok_render, one, pin_later, put, rtree


@pytest.fixture()
def repo(shared_renders, tmp_path):
    return cluster_repo(shared_renders, tmp_path)


def extras_lines(p) -> list[str]:
    return [ln for ln in lines(p.stdout) if ln.startswith("EXTRAS:")]


def test_ac_227_7_render_prints_the_extras_of_a_one_cluster_repo_in_alphabetical_order(repo):  # AC-227.7
    put(repo, "cluster.yaml", one())
    extra(repo, None, "z-file.yaml", app("alpha"))
    extra(repo, None, "a-file.yaml", app("zulu"))
    extra(repo, None, "m-file.yaml", app("mike"))
    p = ok_render(repo)
    assert extras_lines(p) == ["EXTRAS: home: alpha, mike, zulu"], p.stdout
    assert lines(p.stdout)[-1].startswith("rendered ("), "the line comes before the summary"
    assert lines(p.stdout).index("EXTRAS: home: alpha, mike, zulu") == len(lines(p.stdout)) - 2


def test_ac_227_7_the_applications_of_a_multi_document_file_are_listed_by_name(repo):  # AC-227.7
    put(repo, "cluster.yaml", one())
    extra(repo, None, "all.yaml", "---\n".join(yaml.safe_dump(app(n)) for n in ("two", "one")))
    assert extras_lines(ok_render(repo)) == ["EXTRAS: home: one, two"]


def test_ac_227_7_render_prints_one_line_per_cluster_in_the_listed_order_with_none_for_an_empty_one(repo):  # AC-227.7
    setup(repo, multi())
    extra(repo, HOME, "runner.yaml", app("runner"))
    extra(repo, HOME, "lgtm.yaml", app("lgtm"))
    p = ok_render(repo)
    assert extras_lines(p) == ["EXTRAS: local: none", "EXTRAS: home: lgtm, runner"], p.stdout


def test_ac_227_7_a_cluster_whose_last_extra_was_removed_is_listed_as_none(repo):  # AC-227.7
    put(repo, "cluster.yaml", one())
    extra(repo, None, "runner.yaml", app("runner"))
    ok_render(repo)
    (repo / "extras" / "runner.yaml").unlink()
    assert extras_lines(ok_render(repo)) == ["EXTRAS: home: none"]


def test_ac_227_7_the_lines_come_after_exception_and_behind_lines(repo):  # AC-227.7
    setup(repo, multi(operators=("cloudnative-pg", "external-secrets")), {HOME: {"operators": {"external-secrets": False}}})
    pin_later(repo)
    extra(repo, LOCAL, "lgtm.yaml", app("lgtm"))
    out = lines(ok_render(repo).stdout)
    kinds = [ln.split(":", 1)[0] for ln in out]
    assert "EXCEPTION" in kinds and "BEHIND" in kinds and kinds.count("EXTRAS") == 2, out
    assert max(i for i, k in enumerate(kinds) if k in ("EXCEPTION", "BEHIND")) < min(i for i, k in enumerate(kinds) if k == "EXTRAS")
    assert out[-1].startswith("rendered (")


def test_ac_227_7_render_check_prints_no_extras_line_and_exits_0(repo):  # AC-227.7
    put(repo, "cluster.yaml", one())
    extra(repo, None, "runner.yaml", app("runner"))
    ok_render(repo)
    assert "extras/runner.yaml" in rtree(repo)
    p = render(repo, None, "--check")
    assert p.returncode == 0 and lines(p.stdout) == ["OK: up to date"], p.stdout + p.stderr


def test_ac_227_7_check_prints_the_same_lines_and_exits_0(repo):  # AC-227.7
    setup(repo, multi())
    extra(repo, HOME, "runner.yaml", app("runner"))
    extra(repo, HOME, "lgtm.yaml", app("lgtm"))
    ok_render(repo)
    (repo / ".platform-version").write_text("platform: 5.1.0\n")
    p = check(repo)
    assert p.returncode == 0, p.stdout + p.stderr
    assert extras_lines(p) == ["EXTRAS: local: none", "EXTRAS: home: lgtm, runner"], p.stdout


def test_ac_227_7_check_prints_them_after_the_exception_and_behind_lines(repo):  # AC-227.7
    setup(repo, multi(operators=("cloudnative-pg", "external-secrets")), {HOME: {"operators": {"external-secrets": False}}})
    pin_later(repo)
    extra(repo, LOCAL, "lgtm.yaml", app("lgtm"))
    ok_render(repo)
    p = check(repo)
    assert p.returncode == 0, p.stdout + p.stderr
    kinds = [ln.split(":", 1)[0] for ln in lines(p.stdout)]
    assert kinds[:2] == ["EXCEPTION", "BEHIND"] and kinds.count("EXTRAS") == 2, kinds
    assert kinds.index("EXTRAS") == 2


def test_ac_227_7_a_repo_without_extras_prints_no_extras_line(repo):  # AC-227.7
    setup(repo, multi())
    p = ok_render(repo)
    assert rtree(repo, LOCAL), "rendered/local/ was written"
    assert extras_lines(p) == []
    (repo / ".platform-version").write_text("platform: 5.1.0\n")
    k = check(repo)
    assert k.returncode == 0 and extras_lines(k) == [], k.stdout + k.stderr


def test_ac_227_7_check_with_extras_and_no_systems_registered_exits_0_with_the_lines(repo):  # AC-227.7
    put(repo, "cluster.yaml", one())
    extra(repo, None, "runner.yaml", app("runner"))
    ok_render(repo)
    (repo / ".platform-version").write_text("platform: 5.1.0\n")
    p = check(repo)
    assert p.returncode == 0 and extras_lines(p) == ["EXTRAS: home: runner"], p.stdout + p.stderr
