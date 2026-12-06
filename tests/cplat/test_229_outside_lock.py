"""Spec 229: cplat rejects a finding for a package the repo's lock file does not hold (AC-229.6).

Uses the patch loop's fake world (test_deps_patch.py); the report names a package that is not in uv.lock."""

import json
import subprocess

import pytest

import core
from test_deps_patch import World, git, make  # noqa: F401  (make is a fixture)

MESSAGE = "deps-findings failed: ghostpkg is not in the lock file; the audit read more than the lock"


def foreign_report(w, with_lock=True):
    deps = [{"name": "ghostpkg", "version": "1.0.0", "vulns": [{"id": "GHSA-ghost", "fix_versions": ["2.0.0"], "aliases": []}]}]
    if with_lock:
        deps += [{"name": n, "version": v, "vulns": []} for n, v in w.lock.items()]
    return json.dumps({"dependencies": deps})


def raised(w, *argv):
    with pytest.raises(core.PlatformError) as e:
        w.deps.main([*argv, "--dir", str(w.repo)])
    return e.value


@pytest.mark.parametrize("flags", [[], ["--json"]])
def test_findings_fails_for_a_package_outside_the_lock(make, capsys, flags):  # AC-229.6
    w = make()
    w.report_override = foreign_report(w)
    err = raised(w, "findings", *flags)
    assert str(err) == MESSAGE
    assert "/platform:update" in (err.hint or "")
    assert capsys.readouterr().out.strip() == ""  # nothing is listed as a finding
    rc, out = w.run(capsys, "findings", *flags)
    assert rc == 1 and MESSAGE in out


def test_patch_fails_on_the_first_read_without_a_bump_or_an_escalation(make, capsys):  # AC-229.6
    w = make()
    w.adv["urllib3"] = [("GHSA-1", "1.26.18")]
    w.report_override = foreign_report(w)
    pre = w.head()
    err = raised(w, "patch")
    assert str(err) == MESSAGE and "/platform:update" in (err.hint or "")
    assert w.bump_calls() == [] and w.head() == pre
    assert "ESCALATE" not in capsys.readouterr().out
    rc, out = w.patch(capsys)
    assert rc == 1 and MESSAGE in out and "ESCALATE" not in out and "PATCHED" not in out


@pytest.mark.parametrize("argv", [["findings"], ["patch"]])
def test_the_cli_prints_the_update_fix_hint_on_stderr(make, capsys, argv):  # AC-229.6
    import cplat

    w = make()
    w.adv["urllib3"] = [("GHSA-1", "1.26.18")]
    w.report_override = foreign_report(w)
    capsys.readouterr()
    assert cplat.main(["deps", *argv, "--dir", str(w.repo)]) == 1
    err = capsys.readouterr().err.splitlines()
    assert f"ERROR: {MESSAGE}" in err
    assert [line for line in err if line.startswith("  fix:") and "/platform:update" in line], err


def test_patch_recheck_after_a_round_fails_and_reverts_the_round(make, capsys):  # AC-229.6
    w = make()
    w.adv["urllib3"] = [("GHSA-1", "1.26.18")]
    w.reveal["urllib3"] = [("idna", ("PYSEC-1", "3.7"))]  # the bump turns the security gate red again
    clean = w.report
    w.report = lambda: foreign_report(w) if w.bumped else clean()  # and the re-read then names a package outside the lock
    pre = w.head()
    lock_before = (w.repo / "uv.lock").read_text()
    rc, out = w.patch(capsys)
    assert w.bump_calls() == [("urllib3", "1.26.18")]  # the round did run ...
    assert rc == 1 and MESSAGE in out, out
    assert "ESCALATE" not in out and "PATCHED" not in out and "GREEN" not in out
    assert w.head() == pre  # ... and was reverted exactly
    assert (w.repo / "uv.lock").read_text() == lock_before
    assert git(w.repo, "status", "--porcelain", "--", "uv.lock", "pyproject.toml") == ""


# ---------------- the check itself: deps_parse.outside_lock ----------------

def finding(package):
    import deps_parse

    return deps_parse.Finding(package, "1.0.0", "2.0.0", ["GHSA-x"], "HIGH", True, False)


def test_outside_lock_python_compares_pep503_normalised_names(tmp_path):  # AC-229.6
    import deps_parse

    (tmp_path / "uv.lock").write_text('[[package]]\nname = "typing-extensions"\nversion = "4.0"\n\n[[package]]\nname = "zope.interface"\nversion = "6"\n')
    fs = [finding("Typing_Extensions"), finding("zope-interface"), finding("ghost"), finding("ghost"), finding("abc")]
    assert deps_parse.outside_lock("service-python", tmp_path, fs) == ["abc", "ghost"]
    assert deps_parse.outside_lock("library-python", tmp_path, []) == []


def test_outside_lock_python_without_a_readable_lock_is_an_error(tmp_path):  # AC-229.6
    import deps_parse

    with pytest.raises(core.PlatformError, match="uv.lock"):
        deps_parse.outside_lock("service-python", tmp_path, [finding("a")])
    (tmp_path / "uv.lock").write_text("[[package\nbroken")
    with pytest.raises(core.PlatformError, match="uv.lock"):
        deps_parse.outside_lock("service-python", tmp_path, [finding("a")])


def test_outside_lock_dotnet_reads_every_lock_file_case_insensitively(tmp_path):  # AC-229.6
    import deps_parse

    for rel, pkg in (("src/App/packages.lock.json", "Newtonsoft.Json"), ("src/Lib/packages.lock.json", "Serilog")):
        p = tmp_path / rel
        p.parent.mkdir(parents=True)
        p.write_text(json.dumps({"version": 1, "dependencies": {"net8.0": {pkg: {"type": "Direct", "resolved": "1.0.0"}}}}))
    fs = [finding("newtonsoft.json"), finding("SERILOG"), finding("Ghost.Pkg")]
    assert deps_parse.outside_lock("service-dotnet", tmp_path, fs) == ["Ghost.Pkg"]
    assert deps_parse.outside_lock("library-dotnet", tmp_path, fs) == ["Ghost.Pkg"]


def test_outside_lock_java_wants_a_maven_coordinate(tmp_path):  # AC-229.6
    import deps_parse

    fs = [finding("org.apache.logging.log4j:log4j-core"), finding("urllib3"), finding("left-pad")]
    for shape in ("service-java", "library-java"):
        assert deps_parse.outside_lock(shape, tmp_path, fs) == ["left-pad", "urllib3"]


@pytest.mark.parametrize("shape", ["web-nextjs", "service-go", "service-typescript", "library-typescript"])
def test_outside_lock_is_empty_for_shapes_that_read_the_lock_by_construction(tmp_path, shape):  # AC-229.6
    import deps_parse

    assert deps_parse.outside_lock(shape, tmp_path, [finding("ghost")]) == []
