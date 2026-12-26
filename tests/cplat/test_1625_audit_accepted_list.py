"""#1625: the Python dependency audit honours .trivyignore.yaml, the accepted list of the image scans (spec 232).

pip-audit is a fake that records its arguments; the list is checked by the real scripts/accepted-cves.sh."""

import datetime

import pytest

from test_229_audit_reads_the_lock import build, calls, run

PYTHON = ["service-python", "library-python"]
TODAY = datetime.datetime.now(datetime.timezone.utc).date()


def entry(id_, days, statement="pillow is not on untrusted input"):
    return f"  - id: {id_}\n    statement: {statement}\n    expired_at: {TODAY + datetime.timedelta(days=days)}\n"


def audit(tmp_path, template, ignore=None):
    work, bindir, log = build(tmp_path, template, ["pyproject.toml", "uv.lock"])
    if ignore is not None:
        (work / ".trivyignore.yaml").write_text("vulnerabilities:\n" + ignore if ignore else "vulnerabilities: []\n")
    proc = run(work, bindir, log, "bash scripts/deps.sh audit")
    return proc, [c for c in calls(log) if c.startswith("pip-audit")]


@pytest.mark.parametrize("template", PYTHON)
def test_an_accepted_id_is_ignored_and_printed(tmp_path, template):
    proc, audits = audit(tmp_path, template, entry("CVE-2026-13794", 10) + entry("GHSA-abcd-1234-wxyz", 5, "not reachable"))
    assert proc.returncode == 0, proc.stderr
    assert len(audits) == 1
    assert "--ignore-vuln CVE-2026-13794" in audits[0] and "--ignore-vuln GHSA-abcd-1234-wxyz" in audits[0]
    shown = proc.stdout + proc.stderr
    assert f"accepted: CVE-2026-13794 (until {TODAY + datetime.timedelta(days=10)}: pillow is not on untrusted input)" in shown
    assert "not reachable" in shown


@pytest.mark.parametrize("template", PYTHON)
@pytest.mark.parametrize("days", [0, -3, 31])
def test_an_expired_or_too_distant_entry_fails_without_an_audit(tmp_path, template, days):
    proc, audits = audit(tmp_path, template, entry("CVE-2026-13794", days))
    assert proc.returncode != 0
    assert "INVALID:" in proc.stdout + proc.stderr
    assert audits == []


@pytest.mark.parametrize("template", PYTHON)
def test_a_bad_entry_fails_even_beside_a_good_one(tmp_path, template):
    proc, audits = audit(tmp_path, template, entry("CVE-2026-13794", 5) + "  - id: nonsense\n    expired_at: 2099-01-01\n")
    assert proc.returncode != 0 and audits == []


@pytest.mark.parametrize("template", PYTHON)
@pytest.mark.parametrize("ignore", [None, ""])
def test_nothing_is_ignored_without_entries(tmp_path, template, ignore):
    proc, audits = audit(tmp_path, template, ignore)
    assert proc.returncode == 0, proc.stderr
    assert len(audits) == 1 and "--ignore-vuln" not in audits[0]


@pytest.mark.parametrize("template", PYTHON)
def test_the_findings_report_is_never_filtered(tmp_path, template):
    work, bindir, log = build(tmp_path, template, ["pyproject.toml", "uv.lock"])
    (work / ".trivyignore.yaml").write_text("vulnerabilities:\n" + entry("CVE-2026-13794", 5))
    proc = run(work, bindir, log, f"bash scripts/deps.sh findings {tmp_path}/out.json")
    assert proc.returncode == 0, proc.stderr
    assert not [c for c in calls(log) if "--ignore-vuln" in c]
