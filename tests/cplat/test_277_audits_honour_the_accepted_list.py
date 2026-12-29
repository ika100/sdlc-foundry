"""Spec 277: the dependency audit of the eight non-Python templates honours .trivyignore.yaml (the list of spec 232).

Templates: service-typescript, web-nextjs, library-typescript (pnpm), service-go (govulncheck), service-java and
library-java (trivy, or OWASP Dependency-Check with NVD_API_KEY), service-dotnet and library-dotnet (trivy).
The scanners are fakes that record their arguments and report the findings a test gives them; the list is checked by the
real scripts/accepted-cves.sh, the helper by the real scripts/audit-accepted.sh, and the pnpm and govulncheck verdicts by
the real audit-verdict.mjs and vulncheck-verdict.go (the Go ones need `go` on PATH and are skipped without it)."""

import datetime
import filecmp
import json
import re
import shutil
import stat

import pytest
import yaml

from changelog_support import changelog_entry
from test_229_audit_reads_the_lock import TEMPLATES, build, calls, recipe, run
from waiting import with_prelude

TS = ["service-typescript", "web-nextjs", "library-typescript"]
GO = ["service-go"]
JAVA = ["service-java", "library-java"]
DOTNET = ["service-dotnet", "library-dotnet"]
LIBRARIES = ["library-typescript", "library-java", "library-dotnet"]
EIGHT = TS + GO + JAVA + DOTNET
CASES = [pytest.param(t, False, id=t) for t in EIGHT] + [pytest.param(t, True, id=f"{t}-nvd") for t in JAVA]

TODAY = datetime.datetime.now(datetime.timezone.utc).date()
CVE_A, GHSA_A = "CVE-2026-1111", "GHSA-aaaa-bbbb-cccc"
CVE_B, GHSA_B = "CVE-2026-2222", "GHSA-dddd-eeee-ffff"
CVE_C = "CVE-2026-3333"
STATEMENT = "not reachable from our code"

PNPM = r"""#!/bin/sh
echo "pnpm $*" >> "$FAKE_LOG"
[ -n "$PNPM_FAIL" ] && { echo "pnpm exploded" >&2; exit 2; }
case "$*" in
  *--json*) [ -n "$PNPM_REPORT" ] && cat "$PNPM_REPORT"; exit "${PNPM_EXIT:-0}" ;;
esac
exit "${PNPM_GATE:-0}"  # the text mode of the old recipe (--audit-level high): 1 for a high or critical advisory
"""

GOVULNCHECK = r"""#!/bin/sh
echo "govulncheck $*" >> "$FAKE_LOG"
case "$*" in
  *-json*) ;;
  *) exit "${GOVULN_CALLED:-0}" ;;  # the text mode of the old recipe: exit 3 when a vulnerable symbol is called
esac
[ -n "$GOVULN_STREAM" ] && cat "$GOVULN_STREAM"
[ "${GOVULN_EXIT:-0}" != 0 ] && echo "govulncheck exploded" >&2
exit "${GOVULN_EXIT:-0}"
"""

# trivy: reports every id of FAKE_FINDINGS that the ignore file does not list; with an explicit --ignorefile it does not
# read ./.trivyignore any more (as the real one)
TRIVY = r"""#!/bin/sh
echo "trivy $*" >> "$FAKE_LOG"
out=""; ign=""; code=0
while [ $# -gt 0 ]; do
  case "$1" in
    --output) out="$2" ;;
    --ignorefile) ign="$2" ;;
    --exit-code) code="$2" ;;
  esac
  shift
done
[ -n "$TRIVY_FAIL" ] && { echo "trivy exploded" >&2; exit 2; }
[ -z "$ign" ] && [ -f .trivyignore ] && ign=.trivyignore
ids=""
for id in $(echo "$FAKE_FINDINGS" | tr ',' ' '); do
  if [ -n "$ign" ] && [ -f "$ign" ] && grep -v '^[[:space:]]*#' "$ign" | awk '{print $1}' | grep -qx "$id"; then continue; fi
  ids="$ids $id"
done
if [ -n "$out" ]; then
  items=""
  for id in $ids; do
    items="${items:+$items,}{\"VulnerabilityID\":\"$id\",\"PkgName\":\"vuln:lib\",\"InstalledVersion\":\"1.0.0\",\"Severity\":\"HIGH\"}"
  done
  echo "{\"Results\":[{\"Target\":\"t\",\"Vulnerabilities\":[$items]}]}" > "$out"
  exit 0
fi
for id in $ids; do echo "FINDING $id"; done
[ -n "$ids" ] && exit "$code"
exit 0
"""

# mvn: dependency-check reports every id of FAKE_FINDINGS that the suppression file does not name
MVN = r"""#!/bin/sh
echo "mvn $*" >> "$FAKE_LOG"
case "$*" in *dependency-check-maven*) ;; *) exit 0 ;; esac
sup=""
for a in "$@"; do case "$a" in -DsuppressionFiles=*) sup="${a#-DsuppressionFiles=}" ;; esac; done
[ -n "$DC_FAIL" ] && { echo "dependency-check exploded" >&2; exit 1; }
bad=""
for id in $(echo "$FAKE_FINDINGS" | tr ',' ' '); do
  case "$id" in CVE-*) pat="<cve>$id</cve>" ;; *) pat="<vulnerabilityName>$id</vulnerabilityName>" ;; esac
  if [ -n "$sup" ] && [ -f "$sup" ] && grep -qF "$pat" "$sup"; then continue; fi
  echo "FINDING $id"; bad=1
done
[ -n "$bad" ] && exit 1
exit 0
"""

FAKES = {"pnpm": PNPM, "govulncheck": GOVULNCHECK, "trivy": TRIVY, "mvn": MVN}


def kind_of(template, nvd):
    if template in TS:
        return "pnpm"
    if template in GO:
        return "go"
    return "dc" if nvd else "trivy"


# what the scanner reports for the logical findings A, B, C (and M: moderate, U: vulnerable code not called)
PNPM_ADVISORIES = {
    "A": (GHSA_A, [CVE_A], "high"),
    "B": (GHSA_B, [], "critical"),
    "M": ("GHSA-mmmm-nnnn-oooo", [], "moderate"),
}
GO_OSV = {
    "A": ("GO-2026-0001", [CVE_A, GHSA_A], True),
    "B": ("GO-2026-0002", [CVE_B], True),
    "C": ("GO-2026-0003", [], True),
    "U": ("GO-2026-0004", ["CVE-2026-4444"], False),
}
TRIVY_IDS = {"A": CVE_A, "B": CVE_B, "C": CVE_C}
NAME_B = {"pnpm": GHSA_B, "go": "GO-2026-0002", "trivy": CVE_B, "dc": CVE_B}
FAILURE = {"pnpm": "pnpm audit failed", "go": "govulncheck failed (exit 2)", "trivy": "trivy exploded", "dc": "dependency-check exploded"}


def accept_id(kind):  # the id of an entry that accepts finding A
    return GHSA_A if kind == "pnpm" else CVE_A


def world(kind, tmp_path, found, reported=CVE_A, fail=False):
    """The environment of the fake scanners: they report the logical findings `found`."""
    env = {}
    if kind == "pnpm":
        advisories = {}
        for i, name in enumerate(found):
            ghsa, cves, severity = PNPM_ADVISORIES[name]
            advisories[str(1000 + i)] = {
                "id": 1000 + i, "github_advisory_id": ghsa, "cves": cves, "severity": severity, "module_name": "left-pad",
                "title": f"title {name}", "findings": [{"version": "1.0.0", "paths": ["."]}],
            }
        (tmp_path / "pnpm.json").write_text(json.dumps({"advisories": advisories, "metadata": {"vulnerabilities": {}}}))
        env["PNPM_REPORT"] = str(tmp_path / "pnpm.json")
        env["PNPM_EXIT"] = "1" if advisories else "0"
        env["PNPM_GATE"] = "1" if any(a["severity"] in ("high", "critical") for a in advisories.values()) else "0"
        if fail:
            env["PNPM_FAIL"] = "1"
    elif kind == "go":
        lines = [{"config": {"protocol_version": "v1.0.0", "scanner_name": "govulncheck"}}]
        for name in found:
            osv, aliases, called = GO_OSV[name]
            lines.append({"osv": {"id": osv, "aliases": aliases, "summary": f"summary {name}"}})
        for name in found:
            osv, _, called = GO_OSV[name]
            frame = {"module": "example.com/lib", "version": "v1.0.0", "package": "example.com/lib/pkg"}
            if called:
                frame["function"] = "Do"
            lines.append({"finding": {"osv": osv, "fixed_version": "v1.0.1", "trace": [frame, {"module": "example.com/app", "function": "main"}]}})
        (tmp_path / "vuln.jsonl").write_text("".join(json.dumps(line) + "\n" for line in lines))
        env["GOVULN_STREAM"] = str(tmp_path / "vuln.jsonl")
        env["GOVULN_EXIT"] = "2" if fail else "0"
        env["GOVULN_CALLED"] = "3" if any(GO_OSV[n][2] for n in found) else "0"
    else:
        ids = [reported if name == "A" else TRIVY_IDS[name] for name in found]
        env["FAKE_FINDINGS"] = ",".join(ids)
        if fail:
            env["DC_FAIL" if kind == "dc" else "TRIVY_FAIL"] = "1"
        if kind == "dc":
            env["NVD_API_KEY"] = "key-for-tests"
    return env


def entry(id_, days=10, statement=STATEMENT):
    return f"  - id: {id_}\n    statement: {statement}\n    expired_at: {TODAY + datetime.timedelta(days=days)}\n"


def accepted_line(id_, days=10, statement=STATEMENT):
    return f"accepted: {id_} (until {TODAY + datetime.timedelta(days=days)}: {statement})"


def repo(tmp_path, template, kind, found=(), entries=None, plain=None, stamp=None, reported=CVE_A, fail=False):
    """A work dir with the template's scripts, the fake scanners and the files of the scenario; returns (work, bin, log, env)."""
    tracked = ["pom.xml"] if template in JAVA else ["src/App/packages.lock.json"] if template in DOTNET else []
    work, bindir, log = build(tmp_path, template, tracked)
    for name, text in FAKES.items():
        (bindir / name).write_text(with_prelude(text))
        (bindir / name).chmod((bindir / name).stat().st_mode | stat.S_IEXEC)
    if entries is not None:
        (work / ".trivyignore.yaml").write_text("vulnerabilities:\n" + entries if entries else "vulnerabilities: []\n")
    if plain is not None:
        (work / ".trivyignore").write_text(plain)
    if stamp is not None and stamp.startswith("raw:"):
        (work / ".platform-version").write_text(stamp[4:] + "\n")
    elif stamp is not None:
        (work / ".platform-version").write_text(f"platform: {stamp}\nshape: {template}\nref: v{stamp}\n")
    return work, bindir, log, world(kind, tmp_path, found, reported, fail)


def audit(tmp_path, template, nvd, found=(), needs_go=True, by_recipe=False, **kw):
    """`deps.sh audit` (or, with `by_recipe`, the `audit` recipe of the template's devbox.json, which is the old scanner
    call before this change) with stderr merged into the output; returns (proc, work, log)."""
    kind = kind_of(template, nvd)
    if kind == "go" and needs_go and not shutil.which("go"):
        pytest.skip("go is not on PATH: the govulncheck verdict is a Go program")
    work, bindir, log, env = repo(tmp_path, template, kind, found, **kw)
    command = recipe(template, "audit") if by_recipe else "bash scripts/deps.sh audit"
    return run(work, bindir, log, f"{command} 2>&1", **env), work, log


def findings_step(tmp_path, template, found=(), **kw):
    kind = kind_of(template, False)
    work, bindir, log, env = repo(tmp_path, template, kind, found, **kw)
    out = tmp_path / "report.out"
    proc = run(work, bindir, log, f"bash scripts/deps.sh findings {out} 2>&1", **env)
    return proc, out, work, log


def output_lines(proc):
    return proc.stdout.splitlines()


def suppression_args(log):
    return [c for c in calls(log) if "-DsuppressionFiles=" in c]


def reported(proc, *ids):
    """The ids that the output names outside its `accepted:` and `WARNING:` lines (the scanner's own wording is not pinned)."""
    lines = [line for line in output_lines(proc) if not line.startswith(("accepted:", "WARNING:"))]
    return {i for i in ids if any(i in line for line in lines)}


# ---------------- AC-277.1: a valid entry accepts the only finding ----------------


@pytest.mark.parametrize("template,nvd", CASES)
def test_a_valid_entry_accepts_the_only_finding(tmp_path, template, nvd):  # AC-277.1
    kind = kind_of(template, nvd)
    proc, work, log = audit(tmp_path, template, nvd, ["A"], entries=entry(accept_id(kind)))
    assert proc.returncode == 0, proc.stdout
    assert accepted_line(accept_id(kind)) in output_lines(proc)
    assert not reported(proc, accept_id(kind), "GO-2026-0001"), proc.stdout
    if kind in ("pnpm", "go"):
        assert output_lines(proc)[-1] == "audit: no finding outside the accepted list"
    if kind == "dc":
        assert suppression_args(log), calls(log)
    if kind == "trivy":
        trivy = [c for c in calls(log) if c.startswith("trivy")]
        assert len(trivy) == 1 and "--ignorefile" in trivy[0].split(), trivy


@pytest.mark.parametrize("template", TS + GO)
def test_pnpm_matches_a_cve_and_go_a_ghsa_alias(tmp_path, template):  # AC-277.1
    kind = kind_of(template, False)
    other = CVE_A if kind == "pnpm" else GHSA_A  # npm: the CVE the advisory lists; Go: an alias of the GO- advisory
    proc, _, _ = audit(tmp_path, template, False, ["A"], entries=entry(other))
    assert proc.returncode == 0, proc.stdout
    assert accepted_line(other) in output_lines(proc)


@pytest.mark.parametrize("template,nvd", [c for c in CASES if c.values[0] in JAVA + DOTNET])
@pytest.mark.parametrize("reported", [CVE_A, GHSA_A])
def test_java_and_dotnet_match_the_id_the_scanner_reports(tmp_path, template, nvd, reported):  # AC-277.1
    proc, _, _ = audit(tmp_path, template, nvd, ["A"], entries=entry(reported), reported=reported)
    assert proc.returncode == 0, proc.stdout
    assert accepted_line(reported) in output_lines(proc)


@pytest.mark.parametrize("template,nvd", CASES)
def test_an_entry_that_matches_no_finding_does_not_fail_the_audit(tmp_path, template, nvd):  # AC-277.1
    proc, _, _ = audit(tmp_path, template, nvd, [], entries=entry("CVE-2026-9999"))
    assert proc.returncode == 0, proc.stdout
    assert accepted_line("CVE-2026-9999") in output_lines(proc)


# ---------------- AC-277.2: another finding, or a scanner failure, still fails ----------------


@pytest.mark.parametrize("template,nvd", CASES)
def test_a_second_finding_fails_and_is_named(tmp_path, template, nvd):  # AC-277.2
    kind = kind_of(template, nvd)
    proc, _, _ = audit(tmp_path, template, nvd, ["A", "B"], entries=entry(accept_id(kind)))
    assert proc.returncode != 0
    assert accepted_line(accept_id(kind)) in output_lines(proc)
    assert NAME_B[kind] in reported(proc, NAME_B[kind]), proc.stdout
    assert not reported(proc, accept_id(kind), "GO-2026-0001"), proc.stdout


@pytest.mark.parametrize("template,nvd", CASES)
def test_the_audit_recipe_runs_the_accepted_list_audit(tmp_path, template, nvd):  # AC-277.1
    kind = kind_of(template, nvd)
    proc, _, _ = audit(tmp_path, template, nvd, ["A"], by_recipe=True, entries=entry(accept_id(kind)))
    assert proc.returncode == 0, proc.stdout
    assert accepted_line(accept_id(kind)) in output_lines(proc)


@pytest.mark.parametrize("template,nvd", CASES)
def test_a_scanner_failure_fails_and_is_named(tmp_path, template, nvd):  # AC-277.2
    kind = kind_of(template, nvd)
    proc, _, _ = audit(tmp_path, template, nvd, [], needs_go=False, entries=entry(accept_id(kind)), fail=True)
    assert proc.returncode != 0
    assert FAILURE[kind] in proc.stdout, proc.stdout
    assert accepted_line(accept_id(kind)) in output_lines(proc)  # the list was read before the scanner ran


# ---------------- AC-277.3: an invalid list fails before any scanner ----------------

NO_STATEMENT = f"  - id: CVE-2026-0003\n    expired_at: {TODAY + datetime.timedelta(days=5)}\n"
BAD = {
    "expired": (entry("CVE-2026-0001", -3), "CVE-2026-0001"),
    "too-far": (entry("CVE-2026-0002", 31), "CVE-2026-0002"),
    "no-statement": (NO_STATEMENT, "CVE-2026-0003"),
    "bad-id": (entry("GO-2026-0004", 5), "GO-2026-0004"),
}
FIX_IT = "audit: .trivyignore.yaml has an invalid or expired entry: fix it before the audit can pass"


@pytest.mark.parametrize("template,nvd", CASES)
@pytest.mark.parametrize("problem", list(BAD))
def test_an_invalid_entry_fails_without_a_scanner(tmp_path, template, nvd, problem):  # AC-277.3
    kind = kind_of(template, nvd)
    text, bad_id = BAD[problem]
    proc, work, log = audit(tmp_path, template, nvd, ["A"], needs_go=False, entries=entry(accept_id(kind)) + text)
    assert proc.returncode != 0
    invalid = [line for line in output_lines(proc) if line.startswith("INVALID:")]
    assert len(invalid) == 1 and bad_id in invalid[0], proc.stdout
    assert FIX_IT in output_lines(proc)
    assert calls(log) == []  # no scanner, no Maven or restore step


@pytest.mark.parametrize("template,nvd", CASES)
def test_every_problem_gets_its_invalid_line(tmp_path, template, nvd):  # AC-277.3
    kind = kind_of(template, nvd)
    entries = entry(accept_id(kind)) + "".join(text for text, _ in BAD.values())
    proc, _, log = audit(tmp_path, template, nvd, ["A"], needs_go=False, entries=entries)
    assert proc.returncode != 0
    invalid = [line for line in output_lines(proc) if line.startswith("INVALID:")]
    assert len(invalid) == len(BAD), proc.stdout
    for _, bad_id in BAD.values():
        assert any(bad_id in line for line in invalid), proc.stdout
    assert calls(log) == []


# ---------------- AC-277.4: the output names the id to put in the list ----------------

NOT_ACCEPTED = "to accept one after a review, add its id to .trivyignore.yaml (statement, expired_at at most 30 days ahead)"


@pytest.mark.parametrize("template", TS)
def test_npm_findings_name_their_ghsa_id(tmp_path, template):  # AC-277.4
    proc, work, _ = audit(tmp_path, template, False, ["A", "B"])
    assert proc.returncode == 1
    lines = output_lines(proc)
    finding_a = [line for line in lines if line.startswith(f"FINDING: {GHSA_A} left-pad@1.0.0 (high): ")]
    finding_b = [line for line in lines if line.startswith(f"FINDING: {GHSA_B} left-pad@1.0.0 (critical): ")]
    assert len(finding_a) == 1 and finding_a[0].endswith(f"; accept with: {GHSA_A}"), proc.stdout
    assert len(finding_b) == 1 and finding_b[0].endswith(f"; accept with: {GHSA_B}"), proc.stdout
    assert lines[-1] == f"audit: 2 finding(s) not accepted; {NOT_ACCEPTED}"
    assert not (work / ".trivyignore.yaml").exists()  # the audit does not write the list


@pytest.mark.parametrize("template", GO)
def test_go_findings_name_their_alias_or_say_there_is_none(tmp_path, template):  # AC-277.4
    proc, _, _ = audit(tmp_path, template, False, ["A", "B", "C"])
    assert proc.returncode == 1
    lines = output_lines(proc)
    both = [line for line in lines if line.startswith("FINDING: GO-2026-0001 example.com/lib@v1.0.0: summary A")]
    assert len(both) == 1 and both[0].endswith(f"; accept with: {CVE_A}, {GHSA_A}"), proc.stdout
    one = [line for line in lines if line.startswith("FINDING: GO-2026-0002 example.com/lib@v1.0.0: summary B")]
    assert len(one) == 1 and one[0].endswith(f"; accept with: {CVE_B}"), proc.stdout
    none = [line for line in lines if line.startswith("FINDING: GO-2026-0003 example.com/lib@v1.0.0: summary C")]
    assert len(none) == 1 and none[0].endswith("; cannot be accepted: no CVE or GHSA id"), proc.stdout
    assert lines[-1] == f"audit: 3 finding(s) not accepted; {NOT_ACCEPTED}"


# ---------------- AC-277.5: the plain .trivyignore warns, then stops counting ----------------


def stops():
    helper = TEMPLATES / "service-typescript" / "scripts" / "audit-accepted.sh"
    assert helper.is_file(), "templates/service-typescript/scripts/audit-accepted.sh does not exist"
    match = re.search(r"^PLAIN_TRIVYIGNORE_STOPS=(\d+\.\d+\.0)\s*$", helper.read_text(), re.M)
    assert match, "audit-accepted.sh sets no PLAIN_TRIVYIGNORE_STOPS=<X.Y.0>"
    return match.group(1)


def minor_before(version):
    major, minor, _ = version.split(".")
    assert int(minor) > 0
    return f"{major}.{int(minor) - 1}.0"


def warning(ids, version, stopped):
    joined = ", ".join(ids)
    move = "move each to .trivyignore.yaml with a statement and an expired_at at most 30 days ahead"
    if not stopped:
        return f"WARNING: .trivyignore lists {joined}: {move}; .trivyignore stops counting with platform {version}"
    return f"WARNING: .trivyignore lists {joined}: they hide no finding since platform {version}; {move}"


def warnings(proc):
    return [line for line in output_lines(proc) if line.startswith("WARNING:") and ".trivyignore lists" in line]


PLAIN = f"# accepted in 2025\n\n{CVE_A} reason text\n{CVE_B}  # second\n"
TRIVY_CASES = [c for c in CASES if c.values[0] in JAVA + DOTNET and not c.values[1]]
PLAIN_CASES = [c for c in CASES if c.values[0] in JAVA + DOTNET]


def test_the_cutoff_is_a_minor_release():  # AC-277.5
    assert re.fullmatch(r"\d+\.[1-9]\d*\.0", stops())


@pytest.mark.parametrize("template,nvd", TRIVY_CASES)
def test_before_the_cutoff_plain_ids_hide_findings_with_a_warning(tmp_path, template, nvd):  # AC-277.5
    version = stops()
    proc, _, _ = audit(tmp_path, template, nvd, ["A", "B"], plain=PLAIN, stamp=minor_before(version))
    assert proc.returncode == 0, proc.stdout
    assert warnings(proc) == [warning([CVE_A, CVE_B], version, stopped=False)], proc.stdout


@pytest.mark.parametrize("stamp", ["cutoff", "later"])
@pytest.mark.parametrize("template,nvd", TRIVY_CASES)
def test_from_the_cutoff_plain_ids_hide_nothing_and_are_still_named(tmp_path, template, nvd, stamp):  # AC-277.5
    version = stops()
    major = int(version.split(".")[0])
    proc, _, _ = audit(tmp_path, template, nvd, ["A", "B"], plain=PLAIN, stamp=version if stamp == "cutoff" else f"{major + 1}.0.0")
    assert proc.returncode != 0
    assert reported(proc, CVE_A, CVE_B) == {CVE_A, CVE_B}, proc.stdout
    assert warnings(proc) == [warning([CVE_A, CVE_B], version, stopped=True)], proc.stdout


@pytest.mark.parametrize("stamp", [None, "raw:not a stamp", "raw:platform:"])
@pytest.mark.parametrize("template,nvd", TRIVY_CASES)
def test_without_a_readable_stamp_plain_ids_do_not_count(tmp_path, template, nvd, stamp):  # AC-277.5
    proc, work, _ = audit(tmp_path, template, nvd, ["A"], plain=PLAIN, stamp=stamp)
    assert proc.returncode != 0, proc.stdout
    assert len(warnings(proc)) == 1


@pytest.mark.parametrize("stamp", ["before", "after"])
@pytest.mark.parametrize("template,nvd", PLAIN_CASES)
def test_every_audit_prints_one_warning_for_the_plain_ids(tmp_path, template, nvd, stamp):  # AC-277.5
    version = stops()
    stamped = minor_before(version) if stamp == "before" else version
    proc, _, _ = audit(tmp_path, template, nvd, [], plain=PLAIN, stamp=stamped)
    assert proc.returncode == 0, proc.stdout
    assert warnings(proc) == [warning([CVE_A, CVE_B], version, stopped=stamp == "after")], proc.stdout


@pytest.mark.parametrize("template,nvd", PLAIN_CASES)
def test_no_plain_ids_no_warning(tmp_path, template, nvd):  # AC-277.5
    proc, _, _ = audit(tmp_path, template, nvd, [], plain="# nothing accepted\n\n", stamp=minor_before(stops()))
    assert proc.returncode == 0, proc.stdout
    assert warnings(proc) == []


@pytest.mark.parametrize("template,nvd", TRIVY_CASES)
def test_the_list_and_the_plain_file_work_together_before_the_cutoff(tmp_path, template, nvd):  # AC-277.5
    version = stops()
    kwargs = {"entries": entry(CVE_B), "plain": f"{CVE_A}\n"}
    proc, _, _ = audit(tmp_path, template, nvd, ["A", "B"], stamp=minor_before(version), **kwargs)
    assert proc.returncode == 0, proc.stdout
    (tmp_path / "after").mkdir()
    proc, _, _ = audit(tmp_path / "after", template, nvd, ["A", "B"], stamp=version, **kwargs)
    assert proc.returncode != 0
    assert reported(proc, CVE_A, CVE_B) == {CVE_A}, proc.stdout


@pytest.mark.parametrize("stamp", ["before", "after"])
@pytest.mark.parametrize("template", JAVA + DOTNET)
def test_deps_findings_follow_the_cutoff_without_a_warning(tmp_path, template, stamp):  # AC-277.5
    version = stops()
    proc, out, _, _ = findings_step(
        tmp_path, template, ["A", "B"], plain=f"{CVE_A}\n", stamp=minor_before(version) if stamp == "before" else version
    )
    assert proc.returncode == 0, proc.stdout
    assert warnings(proc) == []
    ids = [v["VulnerabilityID"] for r in json.loads(out.read_text())["Results"] for v in r["Vulnerabilities"]]
    assert ids == ([CVE_B] if stamp == "before" else [CVE_A, CVE_B])


def test_the_changelog_names_the_release_the_plain_file_stops_counting():  # AC-277.5
    version = stops()
    entries = changelog_entry(re.compile(rf"(?s)\.trivyignore\b.*{re.escape(version)}"), fragment="*.changed.md")
    assert entries, f"no changelog entry names {version}, from which the plain .trivyignore stops counting"
    assert any("**Action:**" in e for e in entries)


# ---------------- AC-277.6: the libraries get the list and the check ----------------


@pytest.mark.parametrize("template", LIBRARIES)
def test_a_library_ships_an_empty_list(template):  # AC-277.6
    path = TEMPLATES / template / ".trivyignore.yaml"
    assert path.is_file(), f"{template} has no .trivyignore.yaml"
    assert not (yaml.safe_load(path.read_text()) or {}).get("vulnerabilities")


@pytest.mark.parametrize("template", LIBRARIES)
def test_update_leaves_an_existing_list_alone(template):  # AC-277.6
    skip = yaml.safe_load((TEMPLATES / template / "copier.yml").read_text()).get("_skip_if_exists", [])
    assert ".trivyignore.yaml" in skip


@pytest.mark.parametrize("template", LIBRARIES)
def test_a_library_has_the_same_check_script(template):  # AC-277.6
    mine = TEMPLATES / template / "scripts" / "accepted-cves.sh"
    assert mine.is_file(), f"{template} has no scripts/accepted-cves.sh"
    assert filecmp.cmp(mine, TEMPLATES / "service-typescript" / "scripts" / "accepted-cves.sh", shallow=False)


@pytest.mark.parametrize("template", EIGHT)
def test_the_helper_is_one_copy_in_the_eight_templates(template):  # AC-277.6
    mine = TEMPLATES / template / "scripts" / "audit-accepted.sh"
    assert mine.is_file(), f"{template} has no scripts/audit-accepted.sh"
    assert filecmp.cmp(mine, TEMPLATES / "service-typescript" / "scripts" / "audit-accepted.sh", shallow=False)


# ---------------- AC-277.7 (guard): without entries the verdict is the old one; deps-findings stays unfiltered ----------------


@pytest.mark.parametrize("entries", [None, ""])
@pytest.mark.parametrize("template,nvd", CASES)
def test_without_entries_a_finding_still_fails_and_nothing_else_does(tmp_path, template, nvd, entries):  # AC-277.7
    proc, work, log = audit(tmp_path, template, nvd, ["A"], by_recipe=True, entries=entries)
    assert proc.returncode != 0, proc.stdout
    if entries is None:
        assert not (work / ".trivyignore.yaml").exists()  # the audit never creates the list
    assert suppression_args(log) == []  # Dependency-Check runs with its old arguments
    for call in (c for c in calls(log) if c.startswith("trivy")):
        assert call.split()[-1].startswith("/"), call  # the staging dir stays the last argument


@pytest.mark.parametrize("entries", [None, ""])
@pytest.mark.parametrize("template,nvd", CASES)
def test_without_entries_a_clean_audit_passes(tmp_path, template, nvd, entries):  # AC-277.7
    proc, work, _ = audit(tmp_path, template, nvd, [], by_recipe=True, entries=entries)
    assert proc.returncode == 0, proc.stdout
    if entries is None:
        assert not (work / ".trivyignore.yaml").exists()


@pytest.mark.parametrize("template", TS)
def test_pnpm_below_high_does_not_gate(tmp_path, template):  # AC-277.7
    proc, _, _ = audit(tmp_path, template, False, ["M"], by_recipe=True)
    assert proc.returncode == 0, proc.stdout


@pytest.mark.parametrize("template", GO)
def test_govulncheck_gates_only_a_called_symbol(tmp_path, template):  # AC-277.7
    proc, _, _ = audit(tmp_path, template, False, ["U"], by_recipe=True)
    assert proc.returncode == 0, proc.stdout


@pytest.mark.parametrize("list_state", ["valid", "invalid"])
@pytest.mark.parametrize("template", EIGHT)
def test_deps_findings_reports_an_accepted_finding_and_never_reads_the_list(tmp_path, template, list_state):  # AC-277.7
    kind = kind_of(template, False)
    entries = entry(accept_id(kind)) if list_state == "valid" else entry(accept_id(kind), -3) + NO_STATEMENT
    proc, out, work, log = findings_step(tmp_path, template, ["A"], entries=entries)
    assert proc.returncode == 0, proc.stdout
    assert "INVALID" not in proc.stdout and "accepted:" not in proc.stdout
    report = out.read_text()
    if kind == "pnpm":
        assert GHSA_A in json.loads(report)["advisories"]["1000"]["github_advisory_id"]
    elif kind == "go":
        assert "GO-2026-0001" in report
    else:
        assert [v["VulnerabilityID"] for r in json.loads(report)["Results"] for v in r["Vulnerabilities"]] == [CVE_A]
    assert (work / ".trivyignore.yaml").read_text() == "vulnerabilities:\n" + entries
