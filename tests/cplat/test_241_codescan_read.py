"""Spec 241 acceptance tests: a red code-scanning check arrives as alert lines (AC-241.1), a refused read or dismissal is an
environment problem (AC-241.2), and a session cannot call the code-scanning API (AC-241.9).

Seams: `ship.gh(args, cwd=repo, check=False)` (replaced by `FakeGh`), `codescan` (design.md, Contract), `failsum.CiCheck.verbatim`,
`denyrules.refused_rules` and the dry run of `cplat headless`.
"""
import contextlib
import importlib
import re

import pytest

import ship
from changelog_support import changelog_entry
from support_241 import (ALERTS_URL, CHECK_LINK, CLEAR_TEXT, PR_URL, SLUG, URL_SUBSTRING, FakeGh, alert, dismiss_args, raw, red_check)
from units131_support import World

CAP = "… and {k} more"
NO_ALERT = "code scanning: check red, but no open alert on the PR"
READ_REASON = (f"code scanning: the gh login cannot read alerts of {SLUG}: it needs the security_events scope (classic token) or "
               "Code scanning alerts: read and write (fine-grained token)")


@pytest.fixture()
def repo(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    monkeypatch.setattr(ship, "sleep", lambda s: None)
    r = tmp_path / "shop-api"
    r.mkdir()
    return r


@pytest.fixture()
def gh(monkeypatch):
    fake = FakeGh()
    monkeypatch.setattr(ship, "gh", fake)
    return fake


def cs():
    return importlib.import_module("codescan")


# ---------------- AC-241.1: the alert line, its order and cap ----------------

def test_an_alert_line_has_number_rule_severity_location_and_first_message_line_ac_241_1():  # AC-241.1
    a = alert(47, CLEAR_TEXT, "src/app/settings.py", 31, sev="high", text="This expression logs sensitive data (secret) as clear text.")
    assert a.line_text() == f"alert #47 {CLEAR_TEXT} high src/app/settings.py:31: This expression logs sensitive data (secret) as clear text."
    assert a.key() == f"{CLEAR_TEXT}|src/app/settings.py"


def test_the_alerts_are_read_through_the_code_scanning_api_per_tool_ac_241_1(repo, gh):  # AC-241.1
    gh.alerts = [raw(47, CLEAR_TEXT, "src/app/settings.py", 31, text="First line.\nSecond line."),
                 raw(48, URL_SUBSTRING, "tests/test_x.py", 5, sev="warning", level=False, classes=["test"])]
    got = cs().open_alerts(repo, SLUG, 7, "CodeQL")
    assert gh.calls == [["api", ALERTS_URL, "--paginate", "--jq", ".[]"]]
    first, second = got
    assert (first.number, first.rule, first.severity, first.path, first.line, first.message, first.tool) == \
        (47, CLEAR_TEXT, "high", "src/app/settings.py", 31, "First line.", "CodeQL")
    assert first.url == f"https://github.com/{SLUG}/security/code-scanning/47" and tuple(first.classes) == ()
    assert second.severity == "warning", "the rule severity when there is no security severity"
    assert tuple(second.classes) == ("test",)


def test_a_tool_name_with_spaces_is_url_quoted_in_the_read_ac_241_1(repo, gh):  # AC-241.1
    cs().open_alerts(repo, SLUG, 7, "Some Tool")
    assert "tool_name=Some%20Tool" in gh.calls[0][1] or "tool_name=Some+Tool" in gh.calls[0][1]


def test_alerts_are_ordered_by_severity_then_path_then_line_ac_241_1():  # AC-241.1
    alerts = [alert(1, sev="low", path="a.py", line=1), alert(2, sev="critical", path="z.py", line=9),
              alert(3, sev="high", path="b.py", line=20), alert(4, sev="high", path="b.py", line=3),
              alert(5, sev="warning", path="a.py", line=1), alert(6, sev="medium", path="a.py", line=1),
              alert(7, sev="error", path="a.py", line=1), alert(8, sev="note", path="a.py", line=1),
              alert(9, sev="high", path="a.py", line=99), alert(10, sev="weird", path="a.py", line=1)]
    assert [a.number for a in cs().ordered(alerts)] == [2, 9, 4, 3, 6, 1, 7, 5, 8, 10]


def test_at_most_20_lines_follow_with_the_rest_counted_ac_241_1():  # AC-241.1
    alerts = [alert(n, path=f"src/f{n:02d}.py", line=n) for n in range(1, 26)]
    out = cs().lines(alerts)
    assert len(out) == 21 and out[-1] == CAP.format(k=5)
    assert out[0].startswith("alert #1 ") and out[19].startswith("alert #20 ")
    assert cs().lines(alerts[:20]) == [a.line_text() for a in cs().ordered(alerts[:20])]


# ---------------- AC-241.1: the failure summary ----------------

def test_the_summary_of_a_code_scanning_check_lists_its_alerts_instead_of_log_none_ac_241_1(repo, gh):  # AC-241.1
    gh.alerts = [raw(46, STORAGE_RULE, "src/app/store.py", 8, sev="medium"), raw(47, CLEAR_TEXT, "src/app/settings.py", 31)]
    lines, summary = ship.red_summary(repo, PR_URL, [red_check()], [red_check()])
    text = "\n".join(lines)
    head = next(ln for ln in lines if ln.startswith("== check: CodeQL | "))
    assert re.fullmatch(r"== check: CodeQL \| format: code-scanning \| command: CodeQL \| exit: \? \| log: /\S+", head), head
    assert "log: none" not in text
    wanted = [f"alert #47 {CLEAR_TEXT} high src/app/settings.py:31: Message of 47.",
              f"alert #46 {STORAGE_RULE} medium src/app/store.py:8: Message of 46."]
    assert [ln for ln in lines if ln.startswith("alert #")] == wanted, "high before medium"
    assert lines.index(wanted[0]) == lines.index(head) + 1
    assert summary is not None and gh.calls[0][1].startswith(f"repos/{SLUG}/code-scanning/alerts?pr=7&state=open")


STORAGE_RULE = "py/clear-text-storage-sensitive-data"


def test_the_alert_lines_are_also_saved_to_the_quiet_log_ac_241_1(repo, gh):  # AC-241.1
    gh.alerts = [raw(47, CLEAR_TEXT, "src/app/settings.py", 31)]
    lines, _ = ship.red_summary(repo, PR_URL, [red_check()], [red_check()])
    found = re.search(r"log: (/\S+)", next(ln for ln in lines if ln.startswith("== check: CodeQL")))
    assert found, "the check has a log path"
    assert f"alert #47 {CLEAR_TEXT} high src/app/settings.py:31: Message of 47." in open(found.group(1)).read()


def test_a_summary_beyond_20_alerts_ends_with_the_count_of_the_rest_ac_241_1(repo, gh):  # AC-241.1
    gh.alerts = [raw(n, CLEAR_TEXT, f"src/f{n:02d}.py", n) for n in range(1, 24)]
    lines, _ = ship.red_summary(repo, PR_URL, [red_check()], [red_check()])
    assert len([ln for ln in lines if ln.startswith("alert #")]) == 20 and CAP.format(k=3) in lines


def test_the_signature_of_a_code_scanning_check_is_per_alert_and_ignores_the_line_ac_241_1(repo, gh):  # AC-241.1
    gh.alerts = [raw(47, CLEAR_TEXT, "src/app/settings.py", 31)]
    _, one = ship.red_summary(repo, PR_URL, [red_check()], [red_check()])
    gh.alerts = [raw(47, CLEAR_TEXT, "src/app/settings.py", 57, text="Another message of 47.")]
    _, two = ship.red_summary(repo, PR_URL, [red_check()], [red_check()])
    assert one.normalized() == two.normalized() == f"CodeQL|code-scanning|{CLEAR_TEXT}|src/app/settings.py"


def test_a_red_check_without_open_alerts_says_so_ac_241_1(repo, gh):  # AC-241.1
    lines, summary = ship.red_summary(repo, PR_URL, [red_check()], [red_check()])
    assert NO_ALERT in lines and not any(ln.startswith("alert #") for ln in lines)
    assert "format: code-scanning" in "\n".join(lines) and summary is not None


def test_a_verbatim_failsum_check_renders_whole_with_its_own_keys_ac_241_1(tmp_path):  # AC-241.1
    import dataclasses

    import failsum
    assert {"verbatim", "fmt", "keys"} <= {f.name for f in dataclasses.fields(failsum.CiCheck)}
    rows = tuple(f"alert #{n} {CLEAR_TEXT} high src/f{n}.py:{n}: m" for n in range(1, 31))
    keys = tuple(f"{CLEAR_TEXT}|src/f{n}.py" for n in range(1, 31))
    log = tmp_path / "ci-CodeQL.log"
    log.write_text("\n".join(rows))
    check = failsum.CiCheck("CodeQL", CHECK_LINK, log, "\n".join(rows), verbatim=rows, fmt="code-scanning", keys=keys)
    summary = failsum.summarize_ci("RED: 1 of 1 check(s) failed on x: CodeQL", [check], root=tmp_path)
    out = summary.render().splitlines()
    assert all(r in out for r in rows), "never trimmed by the line schedule"
    assert "format: code-scanning" in next(ln for ln in out if ln.startswith("== check: CodeQL"))
    assert summary.normalized().splitlines() == [f"CodeQL|code-scanning|{k}" for k in keys]


def test_with_summaries_off_the_alert_lines_follow_the_title_ac_241_1(repo, gh):  # AC-241.1
    (repo / ".platform-settings.yml").write_text("failure_summary: off\n")
    gh.alerts = [raw(47, CLEAR_TEXT, "src/app/settings.py", 31)]
    lines, summary = ship.red_summary(repo, PR_URL, [red_check()], [red_check()])
    assert summary is None and lines[0].startswith("RED: 1 of 1 check(s) failed on ")
    assert f"alert #47 {CLEAR_TEXT} high src/app/settings.py:31: Message of 47." in lines


# ---------------- AC-241.1: recognising the check ----------------

def test_a_check_with_a_code_scanning_link_is_a_code_scanning_check_named_by_its_title_ac_241_1(repo, gh):  # AC-241.1
    assert cs().tool_of(repo, red_check("CodeQL", CHECK_LINK)) == "CodeQL"
    assert cs().tool_of(repo, red_check("Code scanning results / Semgrep", CHECK_LINK)) == "Semgrep"
    assert gh.calls == []


def test_a_check_run_of_the_advanced_security_app_is_a_code_scanning_check_ac_241_1(repo, monkeypatch):  # AC-241.1
    seen = []

    def fake(args, *, cwd, check=True):
        seen.append(list(args))
        return '{"name": "CodeQL", "app": {"slug": "github-advanced-security"}}'
    monkeypatch.setattr(ship, "gh", fake)
    assert cs().tool_of(repo, red_check("CodeQL", f"https://github.com/{SLUG}/runs/555")) == "CodeQL"
    assert seen == [["api", f"repos/{SLUG}/check-runs/555"]]


def test_an_actions_check_and_a_foreign_check_are_not_code_scanning_ac_241_1(repo, monkeypatch):  # AC-241.1
    def fake(args, *, cwd, check=True):
        return '{"name": "build", "app": {"slug": "circleci"}}'
    monkeypatch.setattr(ship, "gh", fake)
    assert cs().tool_of(repo, red_check("test", f"https://github.com/{SLUG}/actions/runs/42/job/9")) is None
    assert cs().tool_of(repo, red_check("build", f"https://github.com/{SLUG}/runs/556")) is None
    assert cs().tool_of(repo, red_check("external", "https://ci.example.com/build/9")) is None


# ---------------- AC-241.2: a refused read or dismissal ----------------

@pytest.mark.parametrize("code", ["HTTP 403", "HTTP 404"])
def test_a_refused_read_of_alerts_is_a_denial_ac_241_2(repo, gh, code):  # AC-241.2
    gh.deny["read"] = f"gh: Resource not accessible by personal access token ({code})"
    with pytest.raises(cs().Denied) as e:
        cs().open_alerts(repo, SLUG, 7, "CodeQL")
    assert (e.value.verb, e.value.slug) == ("read", SLUG)
    assert cs().denied_reason(e.value) == READ_REASON


@pytest.mark.parametrize("code", ["HTTP 403", "HTTP 404"])
def test_a_refused_dismissal_is_a_denial_with_the_dismiss_verb_ac_241_2(repo, gh, code):  # AC-241.2
    gh.deny["dismiss"] = f"gh: Forbidden ({code})"
    with pytest.raises(cs().Denied) as e:
        cs().dismiss(repo, SLUG, alert(47), "false positive", "dismissed by cplat")
    assert (e.value.verb, e.value.slug) == ("dismiss", SLUG)
    assert cs().denied_reason(e.value) == READ_REASON.replace("cannot read", "cannot dismiss")


def test_any_other_github_failure_is_an_error_never_a_denial_or_a_dismissal_ac_241_2(repo, gh):  # AC-241.2
    gh.deny["read"] = "gh: Server Error (HTTP 502)"
    with pytest.raises(ship.PlatformError) as e:
        cs().open_alerts(repo, SLUG, 7, "CodeQL")
    assert not isinstance(e.value, cs().Denied)
    gh.deny["dismiss"] = "gh: Server Error (HTTP 500)"
    with pytest.raises(ship.PlatformError) as e:
        cs().dismiss(repo, SLUG, alert(47), "false positive", "c")
    assert not isinstance(e.value, cs().Denied)
    assert gh.patches == []


def test_the_summary_of_a_check_whose_alerts_cannot_be_read_is_the_reason_ac_241_2(repo, gh):  # AC-241.2
    gh.deny["read"] = "gh: Not Found (HTTP 404)"
    lines, _ = ship.red_summary(repo, PR_URL, [red_check()], [red_check()])
    assert READ_REASON in lines


# ---------------- AC-241.5/6 at the call level: the shape of dismiss and reopen ----------------

def test_dismiss_patches_the_alert_with_reason_and_a_comment_cut_to_280_characters_ac_241_5(repo, gh):  # AC-241.5
    cs().dismiss(repo, SLUG, alert(47), "used in tests", "x" * 400)
    (call,) = gh.calls
    assert call[:6] == dismiss_args(47, "used in tests", "")[:6] and "dismissed_reason=used in tests" in call
    (comment,) = [a for a in call if a.startswith("dismissed_comment=")]
    assert len(comment) - len("dismissed_comment=") == 280


@pytest.mark.parametrize("reason", ["won't fix", "wontfix", "anything"])
def test_no_other_reason_than_the_two_is_ever_sent_ac_241_5(repo, gh, reason):  # AC-241.5
    module = cs()
    with contextlib.suppress(Exception):          # how a refusal is signalled is the module's business
        module.dismiss(repo, SLUG, alert(47), reason, "c")
    sent = [c for c in gh.calls if "PATCH" in c]
    assert all("dismissed_reason=false positive" in c or "dismissed_reason=used in tests" in c for c in sent)
    assert gh.patches == [] or all(p["dismissed_reason"] in ("false positive", "used in tests") for p in gh.patches)


def test_reopen_sets_the_alert_back_to_open_and_returns_none_ac_241_6(repo, gh):  # AC-241.6
    assert cs().reopen(repo, SLUG, 47) is None
    assert gh.calls == [["api", f"repos/{SLUG}/code-scanning/alerts/47", "-X", "PATCH", "-f", "state=open"]]


def test_a_refused_reopen_returns_the_first_error_line_ac_241_6(repo, gh):  # AC-241.6
    gh.deny["reopen"] = "\ngh: Resource not accessible (HTTP 403)\nsecond line"
    assert cs().reopen(repo, SLUG, 47) == "gh: Resource not accessible (HTTP 403)"


# ---------------- AC-241.9: sessions never call the code-scanning API ----------------

COMMANDS = ["gh api repos/acme/x/code-scanning/alerts?pr=7&state=open",
            "gh api -X PATCH repos/acme/x/code-scanning/alerts/3 -f state=dismissed",
            "gh api repos/acme/x/code-scanning/alerts/3 -X PATCH -f state=open -f dismissed_reason=x",
            "gh api repos/acme/x/code-scanning/analyses"]


def dr():
    return importlib.import_module("denyrules")


@pytest.mark.parametrize("default", ["main", "master", "develop"])
def test_the_refused_rules_refuse_every_code_scanning_api_command_ac_241_9(default):  # AC-241.9
    rules = dr().refused_rules(default)
    assert "Bash(gh api *code-scanning*)" in rules
    for command in COMMANDS:
        assert any(dr().refuses(r, command) for r in rules), command
    for command in ["gh api repos/acme/x/pulls/7 --jq .mergeable", "gh api repos/acme/x/actions/runs/1", "gh pr view 7"]:
        assert not any(dr().refuses(r, command) for r in rules), f"{command} stays allowed"


def test_the_must_refuse_sample_holds_the_two_code_scanning_commands_ac_241_9():  # AC-241.9
    sample = dr().must_refuse("main", "feature/x")
    assert "gh api repos/acme/x/code-scanning/alerts?pr=7&state=open" in sample
    assert "gh api -X PATCH repos/acme/x/code-scanning/alerts/3 -f state=dismissed" in sample
    assert dr().problem(dr().refused_rules("main"), "main", ["feature/x"]) is None


def test_a_rule_set_without_the_code_scanning_rule_fails_the_check_and_names_it_ac_241_9():  # AC-241.9
    rules = [r for r in dr().refused_rules("main") if "code-scanning" not in r]
    msg = dr().problem(rules, "main", ["feature/x"])
    assert msg is not None and "code-scanning" in msg


def test_the_run_allowlist_does_not_allow_the_code_scanning_api_ac_241_9():  # AC-241.9
    import preflight
    for command in ["/component:ship", "/system:ship"]:
        allow = preflight.run_allowlist(command, ["feature/x"])
        for c in COMMANDS:
            assert not any(preflight.matches(r, c) for r in allow), (command, c)
    assert "Bash(gh api *code-scanning*)" in preflight.refused_rules("main")


def test_the_dry_run_prints_the_refused_code_scanning_pattern_ac_241_9(tmp_path, monkeypatch, capsys):  # AC-241.9
    w = World(tmp_path, monkeypatch, plan=False)
    assert w.run("--dry-run") == 0
    line = next(l for l in capsys.readouterr().out.splitlines() if l.startswith("refused:"))
    assert "Bash(gh api *code-scanning*)" in line


# ---------------- changelog ----------------

def test_the_changelog_tells_how_a_run_settles_code_scanning_alerts_ac_241_5():  # AC-241.5 AC-241.6 AC-241.9
    found = changelog_entry("reopen-alert")
    assert found and any("code-scanning" in e or "code scanning" in e for e in found)
