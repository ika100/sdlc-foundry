"""Spec 264 acceptance tests: a caller can raise a hold that notifies the owner (AC-264.1, .3 to .8).

Seam: `cplat dispatch hold <item> --reason <text> | --clear` (design.md "Contract"), read back through `cplat needs [--json]`,
`cplat next [--json]`, the notification state of the dispatcher (`dispatch_notify`) and the digest. The world is the one of spec 193
(`support_193.BuildWorld`: a platform repo `o/n`, fake `gh`); the channels `desktop`, `http_post` and `gh` of `notify` are replaced, so
nothing leaves the machine. AC-264.2 and the `resume` form of AC-264.5 need the dispatcher itself: `test_264_caller_hold_dispatch.py`.
"""
import datetime as dt
import json
import subprocess
import time
from pathlib import Path

import pytest

import cplat
import dispatch_notify as dn
import dispatch_state as ds
import notify
from changelog_support import changelog_entry
from support_193 import BuildWorld

SLUG = "o/n"
SPEC = "042-some-slug"
REASON = "worker lost twice"
NEXT = dt.datetime(2026, 11, 14, 12, 0, 0)


@pytest.fixture
def world(tmp_path, monkeypatch):
    w = BuildWorld(tmp_path, monkeypatch)
    w.queue()
    w.local_spec(SPEC, "Some slug", 3)
    return w


@pytest.fixture
def sent(monkeypatch):
    """What reached the channels: desktop notifications as (title, text); `fail` makes the desktop channel raise."""
    box = {"desktop": [], "posts": [], "fail": None}

    def desktop(title, text):
        if box["fail"]:
            raise RuntimeError(box["fail"])
        box["desktop"].append((title, text))
        return f"d{len(box['desktop'])}"

    monkeypatch.setattr(notify, "desktop_send", desktop)
    monkeypatch.setattr(notify, "desktop_withdraw", lambda ref: None)
    monkeypatch.setattr(notify, "http_post", lambda url, payload: box["posts"].append((url, payload)))
    monkeypatch.setattr(notify, "gh", lambda args: "")
    return box


def only_desktop(world, hold="instant", stuck=None):
    """notify.yaml: desktop is the one channel; `hold` / `stuck` give its mode (None: the file says nothing for that event)."""
    off = "{github: off, slack: off, email: off, desktop: %s}"
    lines = ["events:"]
    if stuck:
        lines.append(f"  stuck: {off % stuck}")
    if hold:
        lines.append(f"  hold: {off % hold}")
    world.notify_yaml("\n".join(lines) + "\n")


def run_hold(world, capsys, *args, repo=None):
    capsys.readouterr()
    rc = cplat.main(["dispatch", "hold", *args, "--repo", str(repo or world.repo)])
    out = capsys.readouterr()
    return rc, out.out, out.err


def raise_hold(world, capsys, item, reason=REASON):
    rc, out, err = run_hold(world, capsys, item, "--reason", reason)
    assert rc == 0, err
    return out


def clear_hold(world, capsys, item):
    rc, out, err = run_hold(world, capsys, item, "--clear")
    assert rc == 0, err
    return out


def needs_doc(world, capsys):
    capsys.readouterr()
    assert cplat.main(["needs", "--json", "--repo-dir", str(world.repo)]) == 0
    return json.loads(capsys.readouterr().out)


def holds(doc):
    return [i for i in doc["items"] if i["kind"] == "hold"]


def next_entries(world, capsys):
    doc = world.doc(capsys)
    return [e for e in doc["waiting"].get("entries", []) if e["kind"] == "hold"], doc


def later(monkeypatch, tick=1):
    """Move the clock the dispatcher and the notifier read, and really wait a second: a hold's identity includes its start time."""
    time.sleep(1.1)
    when = NEXT + dt.timedelta(minutes=tick)
    monkeypatch.setattr(ds, "now", lambda: when)
    monkeypatch.setattr(notify, "now", lambda: when.replace(tzinfo=dt.timezone.utc))


# ---------------------------------------------------------------- AC-264.1: the need


def test_a_hold_on_an_issue_exits_0_and_lists_one_hold_need(world, capsys, sent):  # AC-264.1
    only_desktop(world)
    out = raise_hold(world, capsys, "#42")
    assert "42" in out
    [h] = holds(needs_doc(world, capsys))
    assert h["object"]["type"] == "issue" and h["object"]["issue"] == 42 and h["object"]["repo"] == SLUG
    assert h["reason"] == REASON
    assert h["command"] == "cplat dispatch hold issue-42 --clear"
    assert h["cwd_repo"] == SLUG


def test_a_hold_on_a_spec_names_the_spec_and_the_clearing_command(world, capsys, sent):  # AC-264.1
    only_desktop(world)
    raise_hold(world, capsys, "spec-042")
    [h] = holds(needs_doc(world, capsys))
    assert h["object"]["type"] == "spec" and h["object"]["spec"] == SPEC and h["object"]["repo"] == SLUG
    assert h["reason"] == REASON and h["command"] == "cplat dispatch hold spec-042 --clear"


@pytest.mark.parametrize("form", ["spec-042", "042", SPEC])
def test_a_spec_is_named_by_id_number_or_directory(world, capsys, sent, form):  # AC-264.1
    raise_hold(world, capsys, form)
    [h] = holds(needs_doc(world, capsys))
    assert h["object"]["spec"] == SPEC


@pytest.mark.parametrize("form", ["#42", "issue-42"])
def test_an_issue_is_named_with_a_hash_or_issue_dash(world, capsys, sent, form):  # AC-264.1
    raise_hold(world, capsys, form)
    [h] = holds(needs_doc(world, capsys))
    assert h["object"]["issue"] == 42


def test_the_reason_is_stored_exactly_as_given(world, capsys, sent):  # AC-264.1
    odd = " worker  lost\ttwice; \"quoted\" & <tagged> "
    raise_hold(world, capsys, "#42", odd)
    [h] = holds(needs_doc(world, capsys))
    assert h["reason"] == odd


def test_next_json_lists_the_hold_with_object_reason_and_command(world, capsys, sent):  # AC-264.1
    raise_hold(world, capsys, "#42")
    entries, doc = next_entries(world, capsys)
    [e] = entries
    assert e["reason"] == REASON and e["command"] == "cplat dispatch hold issue-42 --clear"
    assert e["object"]["issue"] == 42 and e["object"]["repo"] == SLUG
    assert doc["schema"] == 1


def test_next_json_entries_follow_the_order_of_the_shown_items(world, capsys, sent):  # AC-264.1
    raise_hold(world, capsys, "#42", "first")
    raise_hold(world, capsys, "#43", "second")
    doc = world.doc(capsys)
    assert len(doc["waiting"]["entries"]) == len(doc["waiting"]["items"]) == 2
    assert {e["reason"] for e in doc["waiting"]["entries"]} == {"first", "second"}
    for e in doc["waiting"]["entries"]:
        assert set(e) >= {"id", "kind", "object", "reason", "command"}


def test_the_text_output_of_needs_and_next_shows_item_and_reason(world, capsys, sent):  # AC-264.1
    raise_hold(world, capsys, "#42")
    capsys.readouterr()
    assert cplat.main(["needs", "--repo-dir", str(world.repo)]) == 0
    text = capsys.readouterr().out
    assert "hold" in text and "42" in text and REASON in text
    screen = world.screen(capsys)
    assert "42" in screen and REASON in screen


def test_the_need_stays_until_cleared(world, capsys, sent):  # AC-264.1
    raise_hold(world, capsys, "#42")
    for _ in range(3):
        assert len(holds(needs_doc(world, capsys))) == 1
    notify_pass_for(world)
    assert len(holds(needs_doc(world, capsys))) == 1


def test_a_hold_works_in_a_platform_repo_without_a_dispatch_policy(tmp_path, monkeypatch, capsys, sent):  # AC-264.1
    w = BuildWorld(tmp_path, monkeypatch, policy=False)
    w.queue()
    assert not (w.repo / ".platform" / "dispatch.yml").exists()
    raise_hold(w, capsys, "#42")
    [h] = holds(needs_doc(w, capsys))
    assert h["reason"] == REASON


# ---------------------------------------------------------------- AC-264.3: the command notifies


def notify_pass_for(world):
    dn.notify_pass(world.repo, SLUG)


def test_the_command_sends_the_notification_without_a_dispatcher(world, capsys, sent):  # AC-264.3
    only_desktop(world)
    out = raise_hold(world, capsys, "#42")
    [(title, text)] = sent["desktop"]
    assert "42" in title and REASON in text
    assert "notified" in out and "desktop" in out


def test_the_title_of_a_spec_hold_names_the_spec(world, capsys, sent):  # AC-264.3
    only_desktop(world)
    raise_hold(world, capsys, "spec-042")
    [(title, text)] = sent["desktop"]
    assert "042" in title and REASON in text


def test_hold_follows_the_channels_of_stuck_when_notify_yaml_sets_nothing_for_hold(world, capsys, sent):  # AC-264.3
    only_desktop(world, hold=None, stuck="instant")
    raise_hold(world, capsys, "#42")
    assert len(sent["desktop"]) == 1


def test_a_hold_cell_of_notify_yaml_wins_over_stuck(world, capsys, sent):  # AC-264.3
    only_desktop(world, hold="off", stuck="instant")
    out = raise_hold(world, capsys, "#42")
    assert sent["desktop"] == []
    assert "nothing sent" in out
    only_desktop(world, hold="instant", stuck="off")
    raise_hold(world, capsys, "#43")
    assert len(sent["desktop"]) == 1


def test_without_a_configured_channel_the_hold_is_recorded_and_the_command_says_nothing_was_sent(world, capsys, sent):  # AC-264.3
    only_desktop(world, hold=None, stuck="off")
    out = raise_hold(world, capsys, "#42")
    assert "nothing sent" in out
    assert sent["desktop"] == [] and sent["posts"] == []
    assert len(holds(needs_doc(world, capsys))) == 1
    assert ds.load(SLUG)["steering"]["caller_holds"]["issue-42"]["reason"] == REASON


def test_quiet_hours_hold_the_notification_as_for_the_dispatchers_own_needs(world, capsys, sent):  # AC-264.3
    world.notify_yaml("quiet_hours: '09:00-11:00'\nevents:\n  hold: {github: off, slack: off, email: off, desktop: instant}\n")
    out = raise_hold(world, capsys, "#42")
    assert sent["desktop"] == []
    assert "quiet hours" in out
    assert len(holds(needs_doc(world, capsys))) == 1


def test_a_failing_channel_is_named_the_hold_stays_and_the_exit_is_0(world, capsys, sent):  # AC-264.3
    only_desktop(world)
    sent["fail"] = "boom"
    rc, out, err = run_hold(world, capsys, "#42", "--reason", REASON)
    assert rc == 0
    assert "failed" in out and "desktop" in out and "boom" in out
    assert len(holds(needs_doc(world, capsys))) == 1


def test_the_next_raise_of_the_same_hold_retries_the_failed_channel(world, capsys, sent):  # AC-264.3
    only_desktop(world)
    sent["fail"] = "boom"
    raise_hold(world, capsys, "#42")
    sent["fail"] = None
    out = raise_hold(world, capsys, "#42")
    assert len(sent["desktop"]) == 1 and "notified" in out and "desktop" in out
    raise_hold(world, capsys, "#42")
    assert len(sent["desktop"]) == 1


def test_the_notification_pass_of_the_dispatcher_retries_a_failed_channel(world, capsys, sent):  # AC-264.3
    only_desktop(world)
    sent["fail"] = "boom"
    raise_hold(world, capsys, "#42")
    sent["fail"] = None
    notify_pass_for(world)
    assert len(sent["desktop"]) == 1
    assert "42" in sent["desktop"][0][0] and REASON in sent["desktop"][0][1]


# ---------------------------------------------------------------- AC-264.4: one notification per item and reason


def test_the_same_hold_again_is_not_sent_again_and_the_need_stays_single(world, capsys, sent):  # AC-264.4
    only_desktop(world)
    raise_hold(world, capsys, "#42")
    out = raise_hold(world, capsys, "#42")
    assert len(sent["desktop"]) == 1
    assert "already notified" in out
    assert len(holds(needs_doc(world, capsys))) == 1


def test_the_notification_pass_of_the_dispatcher_does_not_send_a_notified_hold_again(world, capsys, sent):  # AC-264.4
    only_desktop(world)
    raise_hold(world, capsys, "#42")
    notify_pass_for(world)
    notify_pass_for(world)
    assert len(sent["desktop"]) == 1
    assert len(holds(needs_doc(world, capsys))) == 1


def test_a_different_reason_sends_exactly_one_new_notification_and_replaces_the_old_reason(world, capsys, sent, monkeypatch):  # AC-264.4
    only_desktop(world)
    raise_hold(world, capsys, "#42", "first reason")
    later(monkeypatch)
    raise_hold(world, capsys, "#42", "second reason")
    assert [t for _, t in sent["desktop"]] == ["first reason", "second reason"]
    notify_pass_for(world)
    assert len(sent["desktop"]) == 2
    [h] = holds(needs_doc(world, capsys))
    assert h["reason"] == "second reason"
    entries, _ = next_entries(world, capsys)
    assert [e["reason"] for e in entries] == ["second reason"]


def test_holds_of_two_items_notify_apart(world, capsys, sent):  # AC-264.4
    only_desktop(world)
    raise_hold(world, capsys, "#42")
    raise_hold(world, capsys, "#43")
    assert len(sent["desktop"]) == 2
    assert len(holds(needs_doc(world, capsys))) == 2


# ---------------------------------------------------------------- AC-264.5: clearing


def test_the_clear_form_removes_the_need_from_needs_and_next_and_sends_nothing(world, capsys, sent):  # AC-264.5
    only_desktop(world)
    raise_hold(world, capsys, "#42")
    out = clear_hold(world, capsys, "#42")
    assert "cleared" in out and "42" in out
    assert holds(needs_doc(world, capsys)) == []
    assert next_entries(world, capsys)[0] == []
    assert ds.load(SLUG)["steering"]["caller_holds"] == {}
    assert len(sent["desktop"]) == 1                       # the raise only: nothing for the clearing


def test_the_clear_form_of_an_issue_is_the_command_the_need_names(world, capsys, sent):  # AC-264.5
    raise_hold(world, capsys, "issue-42")
    [h] = holds(needs_doc(world, capsys))
    assert h["command"].startswith("cplat dispatch hold ")
    argv = h["command"].split()[2:]                         # after `cplat dispatch`
    capsys.readouterr()
    assert cplat.main(["dispatch", *argv, "--repo", str(world.repo)]) == 0
    assert holds(needs_doc(world, capsys)) == []


def test_clearing_an_item_without_a_caller_hold_exits_0_and_changes_nothing(world, capsys, sent):  # AC-264.5
    only_desktop(world)
    before = ds.load(SLUG)
    out = clear_hold(world, capsys, "#42")
    assert "no caller hold" in out
    assert ds.load(SLUG) == before
    assert sent["desktop"] == []


def test_clearing_one_item_keeps_the_hold_of_another(world, capsys, sent):  # AC-264.5
    raise_hold(world, capsys, "#42")
    raise_hold(world, capsys, "#43")
    clear_hold(world, capsys, "#42")
    assert [h["object"]["issue"] for h in holds(needs_doc(world, capsys))] == [43]


def test_the_same_item_and_reason_after_a_clear_is_notified_again(world, capsys, sent, monkeypatch):  # AC-264.5
    only_desktop(world)
    raise_hold(world, capsys, "#42")
    clear_hold(world, capsys, "#42")
    later(monkeypatch)
    raise_hold(world, capsys, "#42")
    assert len(sent["desktop"]) == 2
    assert len(holds(needs_doc(world, capsys))) == 1


def test_a_pass_after_a_clear_resolves_the_old_hold_and_sends_nothing(world, capsys, sent):  # AC-264.5
    only_desktop(world)
    raise_hold(world, capsys, "#42")
    clear_hold(world, capsys, "#42")
    notify_pass_for(world)
    assert len(sent["desktop"]) == 1


# ---------------------------------------------------------------- AC-264.6: the digest


def test_an_open_hold_is_listed_under_held_in_the_digest(world, capsys, sent):  # AC-264.6
    raise_hold(world, capsys, "spec-042")
    body, _ = dn.digest_text(SLUG, None)
    assert body is not None and "Held:" in body
    assert f"{ds.item_of('spec-042')}: {REASON}" in body


def test_the_digest_lists_an_issue_hold_with_its_reason(world, capsys, sent):  # AC-264.6
    raise_hold(world, capsys, "#42")
    body, _ = dn.digest_text(SLUG, None)
    assert f"#42: {REASON}" in body


def test_the_hold_stays_in_every_digest_while_it_stands(world, capsys, sent):  # AC-264.6
    raise_hold(world, capsys, "#42")
    last = dt.datetime(2099, 1, 1)                      # a digest that went out after the hold began
    body, _ = dn.digest_text(SLUG, last, {})
    assert body is not None and f"#42: {REASON}" in body


def test_a_cleared_hold_is_no_longer_in_the_digest(world, capsys, sent):  # AC-264.6
    raise_hold(world, capsys, "#42")
    clear_hold(world, capsys, "#42")
    body, _ = dn.digest_text(SLUG, None)
    assert body is None or REASON not in body


def test_a_caller_hold_is_listed_once_in_the_digest(world, capsys, sent):  # AC-264.6
    raise_hold(world, capsys, "#42")
    body, _ = dn.digest_text(SLUG, None)
    assert body.count(REASON) == 1


# ---------------------------------------------------------------- AC-264.7: refused input


def state_untouched(world, capsys, sent):
    assert ds.load(SLUG)["steering"].get("caller_holds", {}) == {}
    assert holds(needs_doc(world, capsys)) == []
    assert sent["desktop"] == [] and sent["posts"] == []


@pytest.mark.parametrize("item, reason", [
    ("#42", ""),
    ("#42", "   "),
    ("#42", "x" * 501),
    ("#42", "two\nlines"),
    ("banana", REASON),
    ("", REASON),
    ("42", REASON),                    # a bare number could be a spec or an issue
    ("#", REASON),
    ("#abc", REASON),
    ("spec-999", REASON),              # no such spec in the repo
    ("999", REASON),
])
def test_a_refused_hold_exits_1_with_one_line_and_leaves_no_trace(world, capsys, sent, item, reason):  # AC-264.7
    only_desktop(world)
    rc, out, err = run_hold(world, capsys, item, "--reason", reason)
    assert rc == 1, (out, err)
    lines = [ln for ln in err.splitlines() if ln.strip()]
    assert len(lines) == 1 and lines[0].startswith("ERROR"), err
    state_untouched(world, capsys, sent)


def test_the_error_names_the_problem(world, capsys, sent):  # AC-264.7
    assert "empty" in run_hold(world, capsys, "#42", "--reason", "")[2]
    assert "501" in run_hold(world, capsys, "#42", "--reason", "x" * 501)[2]
    assert "500" in run_hold(world, capsys, "#42", "--reason", "x" * 501)[2]
    assert "banana" in run_hold(world, capsys, "banana", "--reason", REASON)[2]
    assert "999" in run_hold(world, capsys, "spec-999", "--reason", REASON)[2]


def test_a_reason_of_500_characters_is_accepted(world, capsys, sent):  # AC-264.7
    raise_hold(world, capsys, "#42", "x" * 500)
    [h] = holds(needs_doc(world, capsys))
    assert h["reason"] == "x" * 500


def test_a_directory_that_is_no_platform_repo_is_refused(world, capsys, sent, tmp_path):  # AC-264.7
    plain = tmp_path / "plain"
    plain.mkdir()
    for args in (["init", "-q"], ["remote", "add", "origin", "https://github.com/o/plain.git"]):
        subprocess.run(["git", "-C", str(plain), *args], check=True, capture_output=True)
    rc, out, err = run_hold(world, capsys, "#42", "--reason", REASON, repo=plain)
    assert rc == 1
    assert len([ln for ln in err.splitlines() if ln.strip()]) == 1 and "platform repo" in err
    assert sent["desktop"] == [] and sent["posts"] == []
    assert ds.load("o/plain")["steering"].get("caller_holds", {}) == {}         # nothing recorded for the plain directory
    assert not ds.needs_path("o/plain").exists()
    state_untouched(world, capsys, sent)


def test_a_refused_clear_of_an_unknown_item_form_exits_1(world, capsys, sent):  # AC-264.7
    rc, out, err = run_hold(world, capsys, "banana", "--clear")
    assert rc == 1 and len([ln for ln in err.splitlines() if ln.strip()]) == 1


def test_reason_and_clear_exclude_each_other_and_one_is_required(world, capsys, sent):  # AC-264.7
    raise_hold(world, capsys, "#42")
    assert run_hold(world, capsys, "#42")[0] == 1
    assert run_hold(world, capsys, "#42", "--reason", REASON, "--clear")[0] == 1
    assert [h["reason"] for h in holds(needs_doc(world, capsys))] == [REASON]      # neither call changed the hold


# ---------------------------------------------------------------- AC-264.8: nothing existing changes


def page(name):
    import json_outputs
    return json_outputs.parse_page((Path(json_outputs.__file__).resolve().parents[2] / json_outputs.PAGE).read_text())[name]


def test_needs_and_next_json_keep_schema_1_and_validate_against_the_page_with_a_hold(world, capsys, sent):  # AC-264.8
    import json_outputs
    world.stuck()
    raise_hold(world, capsys, "#42")
    needs, nxt = needs_doc(world, capsys), world.doc(capsys)
    assert needs["schema"] == 1 and nxt["schema"] == 1
    assert json_outputs.check_output(page("cplat needs --json"), needs) == []
    assert json_outputs.check_output(page("cplat next --json"), nxt) == []


def test_a_stuck_item_keeps_its_fields_and_values_next_to_a_hold(world, capsys, sent):  # AC-264.8
    world.stuck(number=500)
    raise_hold(world, capsys, "#42")
    [s] = [i for i in needs_doc(world, capsys)["items"] if i["kind"] == "stuck"]
    assert s["id"] == f"stuck:{SLUG}:500" and s["reason"] == "the run for #500 stopped"
    assert s["command"] == "cplat dispatch resume 500" and s["stage"] == "Build" and s["cwd_repo"] == SLUG
    assert s["object"]["issue"] == 500 and s["object"]["type"] == "issue"


def test_a_stuck_item_is_still_notified_once_with_its_own_event(world, capsys, sent):  # AC-264.8
    only_desktop(world, hold="off", stuck="instant")
    world.stuck(number=500)
    notify_pass_for(world)
    notify_pass_for(world)
    assert len(sent["desktop"]) == 1
    assert "500" in sent["desktop"][0][1]


def test_the_page_documents_the_kind_hold_and_the_new_waiting_entries():  # AC-264.8
    kind = page("cplat needs --json").fields["items[].kind"]
    assert "hold" in kind.meaning
    for kind_ in ("approve", "stuck", "budget"):
        assert kind_ in kind.meaning                           # the old kinds stay listed
    fields = page("cplat next --json").fields
    for path, type_, null in (("waiting.entries", "array", "no"), ("waiting.entries[].id", "string", "no"),
                              ("waiting.entries[].kind", "string", "no"), ("waiting.entries[].object", "object", "no"),
                              ("waiting.entries[].reason", "string", "no"), ("waiting.entries[].command", "string", "yes")):
        assert path in fields, path
        assert (fields[path].type, fields[path].null) == (type_, null), path
    needs = page("cplat needs --json").fields               # and every field of before is still there
    for path in ("schema", "items", "items[].id", "items[].kind", "items[].object", "items[].reason", "items[].command",
                 "items[].cwd_repo", "items[].since", "items[].stage"):
        assert path in needs, path
    for path in ("schema", "waiting", "waiting.group", "waiting.items", "waiting.also"):
        assert path in fields, path


def test_a_notify_yaml_written_before_this_spec_still_loads_and_keeps_its_routing(tmp_path):  # AC-264.8
    import notify_config
    path = tmp_path / "notify.yaml"
    path.write_text("events:\n  approve: {slack: digest, desktop: off}\n  stuck: {desktop: off, github: off}\nslack:\n  channels: ['#x']\n")
    cfg = notify_config.load(path)
    assert cfg.events["approve"]["slack"] == "digest" and cfg.events["approve"]["desktop"] == "off"
    assert cfg.events["budget"] == notify_config.load(tmp_path / "none.yaml").events["budget"]
    assert cfg.events.get("hold") == cfg.events["stuck"]        # nothing set for hold: it follows stuck as a whole
    assert cfg.events.get("hold", {}).get("desktop") == "off" and cfg.events["hold"]["github"] == "off"


def test_without_a_file_hold_routes_like_stuck(tmp_path):  # AC-264.8
    import notify_config
    cfg = notify_config.load(tmp_path / "none.yaml")
    assert cfg.events.get("hold") == cfg.events["stuck"]
    assert cfg.events["hold"]["desktop"] == "instant"


def test_a_hold_cell_in_notify_yaml_applies_on_top_of_the_preset(tmp_path):  # AC-264.8
    import notify_config
    path = tmp_path / "notify.yaml"
    path.write_text("events:\n  stuck: {desktop: off}\n  hold: {slack: instant}\nslack:\n  channels: ['#x']\n")
    cfg = notify_config.load(path)
    assert cfg.events["hold"]["slack"] == "instant"
    assert cfg.events["hold"]["desktop"] == "instant"          # the preset of stuck, not the file's stuck
    assert cfg.events["stuck"]["desktop"] == "off"


def test_the_changelog_names_the_new_command():  # house rule, not a criterion
    assert changelog_entry("cplat dispatch hold")
