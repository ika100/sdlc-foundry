"""Spec 273 acceptance tests: the local web console is removed and the notifier is `cplat notify`.

Contract: docs/specs/273-the-local-web-console-is-removed/design.md. Tests tagged `(guard)` pin behaviour that must stay as it is.
The names of the removed things are built from parts so that this file does not match its own scans."""
import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

import cplat
import notify
import notify_config
from changelog_support import changelog_entry
from needs_fixtures import need

ROOT = Path(__file__).resolve().parents[2]
CONSOLE = "con" + "sole"
UI = "u" + "i"
GONE_LINE = "was removed in 6.0: `cplat next` and `cplat needs` show what waits for you"


def run_main(argv, capsys):
    code = cplat.main(argv)
    out = capsys.readouterr()
    return code, out.out, out.err


# ---------------- AC-273.1: cplat notify ----------------

def test_cplat_notify_once_runs_one_pass_ac_273_1(tmp_path, monkeypatch):  # AC-273.1
    seen = []
    monkeypatch.setattr(notify, "run_once", lambda repo: seen.append(Path(repo)))
    assert cplat.main(["notify", "--once", "--repo-dir", str(tmp_path)]) == 0
    assert seen == [tmp_path]


def test_cplat_notify_defaults_to_one_pass_in_the_current_directory_ac_273_1(monkeypatch):  # AC-273.1
    seen = []
    monkeypatch.setattr(notify, "run_once", lambda repo: seen.append(Path(repo)))
    assert cplat.main(["notify"]) == 0
    assert seen == [Path(".")]


def test_cplat_notify_loop_passes_until_stopped_ac_273_1(tmp_path, monkeypatch):  # AC-273.1
    passes = []

    def run_once(repo):
        passes.append(Path(repo))

    class Stop(BaseException):
        pass

    def sleep(_seconds):
        if len(passes) >= 2:
            raise Stop

    monkeypatch.setattr(notify, "run_once", run_once)
    monkeypatch.setattr(notify.time, "sleep", sleep)
    with pytest.raises(Stop):
        cplat.main(["notify", "--loop", "--repo-dir", str(tmp_path)])
    assert passes == [tmp_path, tmp_path]


def test_cplat_notify_refuses_once_and_loop_together_ac_273_1(tmp_path, monkeypatch, capsys):  # AC-273.1
    monkeypatch.setattr(notify, "run_once", lambda repo: pytest.fail("a pass ran"))
    code, _out, _err = run_main(["notify", "--once", "--loop", "--repo-dir", str(tmp_path)], capsys)
    assert code == 1


def test_cplat_notify_help_names_the_new_command_ac_273_1(capsys):  # AC-273.1
    code, out, _err = run_main(["notify", "-h"], capsys)
    assert code == 0
    assert out.startswith("usage: cplat notify")


def test_cplat_notify_continues_from_the_state_the_old_notifier_left_ac_273_1(tmp_path, monkeypatch):  # AC-273.1
    from test_notify import INSTANT, TUE_NOON, WEBHOOK, World, esc
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    w = World(tmp_path, monkeypatch, INSTANT, TUE_NOON)
    w.needs = [esc()]
    [old_key] = notify.events_of(w.collect(w.repo))
    at = TUE_NOON.isoformat()
    state = {"events": {old_key: {"first_seen": at, "resolved_at": None, "event": "escalation", "title": "old",
                                  "sent": {c: {"at": at, "ref": "r"} for c in ("github", "slack", "desktop")}}},
             "last_digest": None}
    path = notify.state_path("shop")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(state))

    assert cplat.main(["notify", "--once", "--repo-dir", str(w.repo)]) == 0
    assert w.posts == [] and w.desktop == [] and not w.calls("issue", "create")

    w.needs = [esc(), need("approve", spec="013-search", reason="draft without open questions")]
    assert cplat.main(["notify", "--once", "--repo-dir", str(w.repo)]) == 0
    assert len(w.posts) == 1 and w.posts[0][0] == WEBHOOK and "013-search" in json.dumps(w.posts[0][1])
    assert len(w.desktop) == 1
    assert "3 CI fix rounds" not in json.dumps(w.posts)
    assert set(notify.load_state(path)["events"]) >= {old_key}


def test_the_notifier_kinds_keep_their_value_under_the_new_name_ac_273_1():  # AC-273.1
    assert notify.NOTIFIER_KINDS == ("approve", "answer", "escalation", "promote", "review")
    assert not hasattr(notify, "CONSOLE_KINDS")


# ---------------- AC-273.2: removed names ----------------

@pytest.fixture()
def no_server(monkeypatch):
    """A stand-in for the removed module and a failing notifier: a removed name must load or start neither."""
    class Fake:
        @staticmethod
        def main(argv):
            pytest.fail(f"the removed command started: {argv}")

    monkeypatch.setitem(sys.modules, UI, Fake)
    monkeypatch.setattr(notify, "main", Fake.main)


@pytest.mark.parametrize("argv", [["ui", "notify"], ["ui", "notify", "--once", "--repo-dir", "x"], ["ui", "notify", "--loop"]])
def test_cplat_ui_notify_points_to_cplat_notify_ac_273_2(argv, no_server, capsys):  # AC-273.2
    code, out, err = run_main(argv, capsys)
    assert code == 2
    assert out == ""
    assert err.strip().splitlines() == ["`cplat ui notify` is `cplat notify` in 6.0"]


@pytest.mark.parametrize("argv", [["ui"], ["ui", "--repo-dir", "x", "--no-notify"], ["ui", "--port", "1"]])
def test_cplat_ui_says_the_console_was_removed_ac_273_2(argv, no_server, capsys):  # AC-273.2
    code, out, err = run_main(argv, capsys)
    assert code == 2
    assert out == ""
    assert err.strip().splitlines() == [f"`cplat ui` {GONE_LINE}"]


@pytest.mark.parametrize("argv", [["platform", "ui"], ["platform", "ui", "--no-open"]])
def test_cplat_platform_ui_says_the_console_was_removed_ac_273_2(argv, no_server, capsys):  # AC-273.2
    code, out, err = run_main(argv, capsys)
    assert code == 2
    assert out == ""
    assert err.strip().splitlines() == [f"`cplat platform ui` {GONE_LINE}"]


def test_cplat_platform_without_a_verb_does_not_list_the_console_ac_273_2(capsys):  # AC-273.2
    code, _out, err = run_main(["platform"], capsys)
    assert code == 2
    verbs = re.search(r"verbs: (.*)\)", err).group(1).split()
    assert "doctor" in verbs
    assert UI not in verbs


def test_no_command_table_names_the_console_ac_273_2():  # AC-273.2
    assert UI not in cplat.PLUMBING
    assert UI not in cplat.NOUNS["platform"]
    assert "notify" in cplat.PLUMBING


# ---------------- AC-273.3: the dispatcher leaves four kinds to the notifier ----------------

def test_the_dispatcher_keeps_budget_stuck_and_hold_for_a_linked_repo_ac_273_3():  # AC-273.3 (guard)
    import dispatch_notify
    assert dispatch_notify.KINDS == ("approve", "answer", "escalation", "triage", "budget", "stuck", "hold", "idle", "slow", "reminder", "drained")
    assert dispatch_notify.SYSTEM_KINDS == ("budget", "stuck", "hold", "idle", "slow", "reminder", "drained")


def test_the_dispatcher_wording_names_the_systems_notifier_ac_273_5():  # AC-273.5
    import dispatch_notify
    doc = " ".join(dispatch_notify.__doc__.split())
    assert "the system's notifier" in doc
    assert CONSOLE not in doc.lower()


# ---------------- AC-273.4: the console is gone ----------------

GONE_PATHS = [
    "scripts/cplat/" + CONSOLE, "scripts/cplat/" + UI + ".py", f"plugins/platform/commands/{UI}.md",
    f"docs/{CONSOLE}.md", f"docs/img/{CONSOLE}", f"docs/rules/plugins/platform/commands/{UI}.yml",
]


@pytest.mark.parametrize("rel", GONE_PATHS)
def test_the_console_file_does_not_exist_ac_273_4(rel):  # AC-273.4
    assert not (ROOT / rel).exists(), rel


def test_no_console_entry_is_left_in_the_media_list_ac_273_4():  # AC-273.4
    assert CONSOLE not in (ROOT / "docs" / "media.yml").read_text(encoding="utf-8").lower()


def test_the_site_has_no_console_page_source_ac_273_4():  # AC-273.4
    sync = (ROOT / "site" / "scripts" / "sync-docs.mjs").read_text(encoding="utf-8")
    assert f"docs/{CONSOLE}.md" not in sync
    config = (ROOT / "site" / "astro.config.mjs").read_text(encoding="utf-8")
    assert f"guides/{CONSOLE}'" not in config


def test_no_code_imports_the_console_ac_273_4():  # AC-273.4
    names = rf"(cplat\.)?({CONSOLE}|{UI}|{CONSOLE}_support)\b"
    pattern = re.compile(rf"^\s*(from\s+{names}|import\s+(\w+\s*,\s*)*{names}|from\s+cplat\s+import\s+[^\n]*\b({CONSOLE}|{UI})\b)", re.M)
    offenders = []
    for base in ("scripts", "tests"):
        for path in (ROOT / base).rglob("*.py"):
            if path.name == Path(__file__).name or "node_modules" in path.parts:
                continue
            if pattern.search(path.read_text(encoding="utf-8")):
                offenders.append(str(path.relative_to(ROOT)))
    assert offenders == []


# ---------------- AC-273.5: docs, site and plugin texts ----------------

NAMES = re.compile(rf"/platform:{UI}\b|cplat {UI}\b|cplat platform {UI}\b")


def reader_files():
    files = [ROOT / "README.md", ROOT / "CONTRIBUTING.md"]
    files += [p for p in (ROOT / "docs").glob("*.md") if p.name != "CHANGELOG.md"]
    files += [p for p in (ROOT / "plugins").rglob("*.md")]
    files += [p for p in (ROOT / "docs" / "rules").rglob("*.yml")]
    files += list((ROOT / "site" / "src").rglob("*.md")) + list((ROOT / "site" / "src").rglob("*.mdx"))
    files += list((ROOT / "site" / "scripts").glob("*.mjs"))
    files += [ROOT / "docs" / "img" / "sdlc-map.svg"]
    return [p for p in files if p.is_file()]


def test_no_reader_page_names_the_removed_commands_ac_273_5():  # AC-273.5
    hits = [f"{p.relative_to(ROOT)}: {m.group(0)}" for p in reader_files() for m in NAMES.finditer(p.read_text(encoding="utf-8"))]
    assert hits == []


def test_no_reader_page_links_the_console_guide_ac_273_5():  # AC-273.5
    hits = [str(p.relative_to(ROOT)) for p in reader_files() if f"{CONSOLE}.md" in p.read_text(encoding="utf-8")]
    assert hits == []


def test_the_old_console_url_redirects_to_notifications_ac_273_5():  # AC-273.5
    redirects = (ROOT / "site" / "redirects.mjs").read_text(encoding="utf-8")
    assert re.search(rf"['\"]guides/{CONSOLE}['\"]\s*:\s*['\"]guides/notifications['\"]", redirects)


def test_the_link_check_passes_ac_273_5():  # AC-273.5
    r = subprocess.run([sys.executable, "scripts/check-links.py"], cwd=ROOT, capture_output=True, text=True, timeout=300)
    assert r.returncode == 0, r.stdout + r.stderr


# ---------------- AC-273.6: docs/notifications.md ----------------

def guide():
    path = ROOT / "docs" / "notifications.md"
    assert path.is_file(), "docs/notifications.md is missing"
    return path.read_text(encoding="utf-8")


def test_the_notifications_guide_holds_events_channels_and_settings_ac_273_6():  # AC-273.6
    text = guide()
    assert text.startswith("# Notifications")
    for event in notify_config.EVENTS:
        assert f"`{event}`" in text, event
    for word in (*notify_config.CHANNELS, *notify_config.VALUES, "notify.yaml", "quiet_hours", "digest"):
        assert word in text, word
    assert "quiet hours" in text.lower()


def test_the_notifications_guide_has_a_schedule_example_ac_273_6():  # AC-273.6
    text = guide()
    assert "cplat notify --once" in text
    assert "cplat notify --once --repo-dir" in text


def test_the_notifications_guide_avoids_the_words_the_4x_scan_refuses_ac_273_6():  # AC-273.6
    text = guide()
    for word in ("cplat runs", "cplat status", "addon", f"cplat {UI}"):
        assert word not in text, word


def test_the_notification_hints_point_to_the_new_guide_ac_273_6():  # AC-273.6
    assert notify_config.HINT == "see docs/notifications.md"
    source = (ROOT / "scripts" / "cplat" / "unattended.py").read_text(encoding="utf-8")
    assert "(docs/notifications.md)" in source
    assert f"{CONSOLE}.md" not in source


def test_the_unknown_channel_error_does_not_mention_the_console_ac_273_6():  # AC-273.6
    source = (ROOT / "scripts" / "cplat" / "notify_config.py").read_text(encoding="utf-8")
    assert CONSOLE not in source.lower()


# ---------------- AC-273.7 / AC-273.8: what stays ----------------

def test_the_json_outputs_keep_their_options_ac_273_7():  # AC-273.7 (guard)
    import needs
    ns = needs.build_parser().parse_args(["--json", "--repo-dir", "x", "--system", "s", "--since", "3"])
    assert (ns.json, ns.repo_dir, ns.system, ns.since) == (True, "x", "s", 3)


def test_the_json_producers_keep_their_fields_ac_273_7():  # AC-273.7 (guard)
    import needs
    import runlist
    assert callable(needs.collect) and callable(runlist.collect)
    assert needs.SCHEMA == 1
    assert runlist.build_parser().parse_args(["--json"]).json is True
    source = (ROOT / "scripts" / "cplat" / "needs.py").read_text(encoding="utf-8")
    for field in ('"schema"', '"system"', '"read_at"', '"items"', '"unavailable"'):
        assert field in source, field


def test_the_stage_vocabulary_keeps_its_functions_ac_273_7():  # AC-273.7 (guard)
    import stages
    for name in ("bar_step", "PLAIN"):
        assert hasattr(stages, name), name


def test_next_and_needs_still_answer_their_help_ac_273_8(capsys):  # AC-273.8 (guard)
    for name in ("next", "needs"):
        code, out, _err = run_main([name, "-h"], capsys)
        assert code == 0, name
        assert f"cplat {name}" in out


def test_the_triage_fix_pointer_names_commands_ac_273_5():  # AC-273.5
    import triage_act
    assert triage_act.FIX_POINTER == "(cplat dispatch status, or cplat next)"


def test_no_hint_in_the_code_sends_the_person_to_the_console_ac_273_5():  # AC-273.5
    hits = []
    for path in sorted((ROOT / "scripts" / "cplat").glob("*.py")):
        if path.name in ("cplat.py", "red_runner.py"):       # cplat.py answers the removed names; red_runner is dotnet's console logger
            continue
        for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if re.search(rf"\b{CONSOLE}\b", line, re.I):
                hits.append(f"{path.name}:{n}")
    assert hits == []


def test_the_rate_limit_hint_names_no_console_ac_273_5():  # AC-273.5
    source = (ROOT / "scripts" / "cplat" / "core.py").read_text(encoding="utf-8")
    assert "another session's CI waits" in source
    assert f"platform {UI}" not in source


# ---------------- AC-273.9: records ----------------

def version(path, *keys):
    doc = json.loads((ROOT / path).read_text(encoding="utf-8"))
    return doc


def test_the_platform_plugin_has_a_new_major_version_ac_273_9():  # AC-273.9
    plugin = version("plugins/platform/.claude-plugin/plugin.json")["version"]
    market = next(p["version"] for p in version(".claude-plugin/marketplace.json")["plugins"] if p["name"] == "platform")
    assert plugin == market
    assert int(plugin.split(".")[0]) >= 2


def test_a_new_adr_supersedes_adr_055_ac_273_9():  # AC-273.9
    adrs = sorted((ROOT / "docs" / "adr").glob("*-console-removed-*.md"))
    assert len(adrs) == 1
    text = adrs[0].read_text(encoding="utf-8")
    assert re.search(r"Supersedes:\*{0,2}\s*.*ADR-055", text)
    old = (ROOT / "docs" / "adr" / "055-local-console-over-cplat-json.md").read_text(encoding="utf-8")
    assert re.search(r"Status:\*{0,2}\s*Superseded by", old)
    assert adrs[0].name.split("-")[0] in old


def test_a_breaking_fragment_says_what_replaces_the_console_ac_273_9():  # AC-273.9
    fragments = sorted((ROOT / "docs" / "changelog.d").glob("*.breaking.md"))
    entries = [p.read_text(encoding="utf-8") for p in fragments] + changelog_entry(re.compile(r"/platform:" + UI), fragment="*.breaking.md")
    hits = [e for e in entries if "/platform:" + UI in e and f"cplat {UI} notify" in e and "cplat notify" in e and f"cplat {UI}" in e]
    assert hits, "no breaking entry names /platform:ui, cplat ui and cplat ui notify with cplat notify as their replacement"
    assert any("cplat next" in e or "cplat needs" in e for e in hits)
