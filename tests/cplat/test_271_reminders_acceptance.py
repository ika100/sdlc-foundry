"""Spec 271 acceptance tests, amendment 2027-01-02: reminders no longer go to GitHub (AC-271.10 to AC-271.13).

Contract: design.md "Amendment 2027-01-02" and "Notifications": `notify_config.cells_for` / `doctor_checks`, `notify.process`
(closing the reminder issues of the notify state) and `dispatch_notify.notify_pass`. The seams are the public functions, a temporary
XDG home, a fake clock (`notify.now`) and recording `desktop_send`, `gh` and `http_post`. Nothing leaves the machine.
"""
import datetime as dt
import time

import pytest

import dispatch_notify as dn
import dispatch_state as ds
import notify
import notify_config

SLUG = "o/n"
URL = "https://github.com/o/n/issues/"
DUE = dt.datetime(2026, 12, 21, 11, 0)


def at(hour, minute=0, day=21):
    return dt.datetime(2026, 12, day, hour, minute)


class World:
    def __init__(self, tmp_path, monkeypatch):
        self.repo = tmp_path / "repo"
        (self.repo / ".platform").mkdir(parents=True)
        (self.repo / ".platform" / "dispatch.yml").write_text("slots: 4\nbudget:\n  tokens_per_day: 20000000\n")
        self.config = tmp_path / "config" / "sdlc-foundry" / "notify.yaml"
        self.config.parent.mkdir(parents=True)
        self.path = tmp_path / "state" / "notify.json"
        self.now = DUE
        self.desktop, self.gh_calls, self.posts = [], [], []
        self.refuse_close = False
        monkeypatch.setattr(notify, "now", lambda: self.now)
        monkeypatch.setattr(notify, "desktop_send", lambda title, text: self.desktop.append((title, text)) or f"d{len(self.desktop)}")
        monkeypatch.setattr(notify, "desktop_withdraw", lambda ref: None)
        monkeypatch.setattr(notify, "http_post", lambda url, payload: self.posts.append((url, payload)))
        monkeypatch.setattr(notify, "gh", self._gh)
        monkeypatch.setattr(ds, "now", lambda: self.now)

    def _gh(self, args):
        self.gh_calls.append(list(args))
        if args[:2] == ["issue", "close"] and self.refuse_close:
            raise RuntimeError("GitHub refused: HTTP 502")
        if args[:2] == ["issue", "list"]:
            return "[]"
        if args[:2] == ["issue", "create"]:
            return f"{URL}{len(self.gh_calls)}\n"
        return ""

    def closes(self):
        return [c for c in self.gh_calls if c[:2] == ["issue", "close"]]

    def writes_to_github(self):
        return [c for c in self.gh_calls if c[:2] in (["issue", "create"], ["issue", "comment"], ["issue", "edit"])]

    def seed(self, records):
        notify.save_state(self.path, {"events": records, "last_digest": None})

    def state(self):
        return notify.load_state(self.path)["events"]

    def run(self, items=(), *, kinds=("reminder", "escalation", "stuck"), **kw):
        return notify.process(notify_config.load(), {"needs": {"items": list(items)}}, self.path, kinds=kinds, **kw)


@pytest.fixture()
def world(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("TZ", "UTC")
    monkeypatch.delenv("CPLAT_SLACK_WEBHOOK_SHOP_DEV", raising=False)
    time.tzset()
    yield World(tmp_path, monkeypatch)
    monkeypatch.undo()
    time.tzset()


def record(event="reminder", number=1, *, resolved=False, desktop=True, github=True, ref=None, title=None):
    sent = {}
    if desktop:
        sent["desktop"] = {"at": "2026-12-21T09:00:00", "ref": "d0"}
    if github:
        sent["github"] = {"at": "2026-12-21T09:00:00", "ref": ref or f"{URL}{number}"}
    return {"first_seen": "2026-12-21T09:00:00", "sent": sent, "resolved_at": "2026-12-21T10:00:00" if resolved else None,
            "event": event, "title": title or f"{event} {number}"}


def item(kind="reminder", key="reminder:o/n:escalation:1", reason="reminder 1: 265-some-spec waits for you since 2026-12-21 08:30 (2.5 h)"):
    return {"id": key, "kind": kind, "stage": "Build", "since": "2026-12-21T08:30:00Z", "reason": reason, "detail": "stopped: which database?",
            "command": "cplat dispatch answer spec-265 '<answer>'", "cwd_repo": SLUG, "consequence": None, "way_back": None,
            "object": {"type": "run", "repo": SLUG, "spec": "265-some-spec", "run_id": "run-1", "issue": None, "component": None,
                       "version": None, "pr": None, "url": None}}


# ---------------- AC-271.11 the GitHub reminders end ----------------

def test_the_first_pass_closes_the_issue_of_an_open_reminder_and_keeps_its_desktop_notice(world):  # AC-271.11
    key = "reminder:o/n:escalation:1"
    world.seed({key: record()})
    out = world.run([item(key=key)])
    assert world.closes() == [["issue", "close", f"{URL}1"]]
    rec = world.state()[key]
    assert "github" not in rec["sent"] and "desktop" in rec["sent"] and rec["github_closed"]
    assert rec["resolved_at"] is None                           # the need is still open: not resolved
    assert world.desktop == [] and out[key]["already"] == ["desktop"]   # the desktop does not repeat it
    assert world.writes_to_github() == []


def test_a_resolved_reminder_whose_issue_is_still_open_is_closed_too(world):  # AC-271.11
    key = "reminder:o/n:escalation:1"
    world.seed({key: record(resolved=True)})
    world.run([])
    assert world.closes() == [["issue", "close", f"{URL}1"]]
    rec = world.state()[key]
    assert "github" not in rec["sent"] and rec["github_closed"]


def test_every_reminder_record_with_an_issue_is_closed_in_one_pass(world):  # AC-271.11
    world.seed({f"reminder:o/n:escalation:{n}": record(number=n, resolved=n < 3) for n in (1, 2, 3)})
    world.run([item(key="reminder:o/n:escalation:3")])
    assert sorted(c[2] for c in world.closes()) == [f"{URL}1", f"{URL}2", f"{URL}3"]
    assert all("github" not in r["sent"] for r in world.state().values())


def test_the_records_of_other_events_and_non_issue_refs_are_never_touched(world):  # AC-271.11
    world.seed({
        "escalation:o/n:spec:1": record("escalation", 7),
        "stuck:o/n:issue-123": record("stuck", 8),
        "alert:o/n:9": record("alert", 9, resolved=True),
        "reminder:o/n:escalation:2": record(github=True, ref="assign:o/n#5"),
        "reminder:o/n:escalation:3": record(github=False),
    })
    world.seed({**notify.load_state(world.path)["events"], "reminder:o/n:escalation:4": record(number=4)})
    world.run([item(key="reminder:o/n:escalation:3"), item(key="reminder:o/n:escalation:4"), item("escalation", "escalation:o/n:spec:1", "stopped: which database?"),
               item("stuck", "stuck:o/n:issue-123", "stuck: #123")])
    assert world.closes() == [["issue", "close", f"{URL}4"]]      # the reminder record only
    state = world.state()
    assert state["escalation:o/n:spec:1"]["sent"]["github"]["ref"] == f"{URL}7" and "github_closed" not in state["escalation:o/n:spec:1"]
    assert state["stuck:o/n:issue-123"]["sent"]["github"]["ref"] == f"{URL}8"
    assert state["alert:o/n:9"]["sent"]["github"]["ref"] == f"{URL}9"


def test_a_refused_close_is_tried_again_in_the_next_pass(world):  # AC-271.11
    key = "reminder:o/n:escalation:1"
    world.seed({key: record()})
    world.refuse_close = True
    world.run([item(key=key)])
    rec = world.state()[key]
    assert rec["sent"]["github"]["ref"] == f"{URL}1" and "github_closed" not in rec     # left as it was
    world.refuse_close = False
    world.now = at(11, 5)
    world.run([item(key=key)])
    assert len(world.closes()) == 2 and all(c == ["issue", "close", f"{URL}1"] for c in world.closes())
    rec = world.state()[key]
    assert "github" not in rec["sent"] and rec["github_closed"]


def test_an_issue_closed_once_is_not_closed_again(world):  # AC-271.11
    key = "reminder:o/n:escalation:1"
    world.seed({key: record()})
    world.run([item(key=key)])
    world.now = at(11, 5)
    world.run([item(key=key)])
    assert len(world.closes()) == 1


def test_the_old_issues_are_closed_in_quiet_hours_too(world):  # AC-271.11
    world.config.write_text("quiet_hours: '03:00-12:00'\n")
    key = "reminder:o/n:escalation:1"
    world.seed({key: record()})
    world.run([item(key=key)], defer=("idle", "slow", "reminder"))
    assert world.closes() == [["issue", "close", f"{URL}1"]]


@pytest.mark.parametrize("notify_yaml", [
    "",
    "events:\n  reminder:\n    github: instant\n",
    "preset: recommended\nevents:\n  reminder: {github: instant, desktop: instant}\n",
])
def test_a_due_reminder_sends_nothing_to_github_whatever_notify_yaml_says(world, notify_yaml):  # AC-271.11
    world.config.write_text(notify_yaml)
    need = dn.stuck_need(SLUG, {"unit": "issue-123.1", "item": "#123", "key": "issue-123", "run_id": "r1", "log": "/tmp/x.log"})
    need["since"] = "2026-12-21T08:30:00Z"
    doc = {"items": [need], "unavailable": []}
    world.now = at(9, 0)
    dn.notify_pass(world.repo, SLUG, doc)
    world.now = at(11, 0)
    dn.notify_pass(world.repo, SLUG, doc)
    assert [t for t, _ in world.desktop if t.startswith("reminder")] == ["reminder 1: #123 waits for you since 2026-12-21 08:30 (2.5 h)"]
    created = [c[c.index("--title") + 1] for c in world.gh_calls if c[:2] == ["issue", "create"]]
    assert not [t for t in created if t.startswith("reminder")]
    assert not [c for c in world.gh_calls if any("reminder" in str(a) for a in c)]
    assert ds.load(SLUG)["watchdog"]["reminders"][need["id"]]["count"] == 1      # the counts carry on


def test_the_reminder_counts_carry_on_after_the_old_issues_are_closed(world):  # AC-271.11
    need = dn.stuck_need(SLUG, {"unit": "issue-123.1", "item": "#123", "key": "issue-123", "run_id": "r1", "log": "/tmp/x.log"})
    need["since"] = "2026-12-21T08:30:00Z"
    doc = {"items": [need], "unavailable": []}
    world.now = at(9, 0)
    dn.notify_pass(world.repo, SLUG, doc)
    world.now = at(11, 0)
    dn.notify_pass(world.repo, SLUG, doc)
    old = f"reminder:{need['id']}:1"
    state = notify.load_state(dn.notify_path(SLUG))
    state["events"][old]["sent"]["github"] = {"at": "2026-12-21T11:00:00", "ref": f"{URL}42"}     # an issue of the old dispatcher
    notify.save_state(dn.notify_path(SLUG), state)
    world.gh_calls.clear()
    world.now = at(13, 0)
    dn.notify_pass(world.repo, SLUG, doc)
    assert world.closes() == [["issue", "close", f"{URL}42"]]
    assert [t for t, _ in world.desktop if t.startswith("reminder")][-1].startswith("reminder 2: #123")
    assert ds.load(SLUG)["watchdog"]["reminders"][need["id"]]["count"] == 2
    assert world.writes_to_github() == []


# ---------------- AC-271.12 reminder.github: instant stays valid ----------------

def test_a_notify_yaml_with_reminder_github_instant_loads_and_its_other_settings_apply(world):  # AC-271.12
    world.config.write_text("quiet_hours: '22:00-07:00'\nevents:\n  reminder:\n    github: instant\n    slack: digest\n"
                            "  approve:\n    email: digest\n")
    cfg = notify_config.load()
    assert cfg.quiet_hours == "22:00-07:00"
    assert cfg.events["approve"]["email"] == "digest" and cfg.events["reminder"]["slack"] == "digest"
    assert notify_config.cells_for(cfg, "reminder", "platform")["github"] == "off"


def test_doctor_warns_that_reminder_github_has_no_effect(world):  # AC-271.12
    import doctor
    world.config.write_text("events:\n  reminder:\n    github: instant\n")
    rows = [r for r in notify_config.doctor_checks() if "events.reminder.github" in r["detail"]]
    assert len(rows) == 1
    assert rows[0]["status"] == doctor.WARN
    assert rows[0]["detail"] == "events.reminder.github has no effect: reminders no longer go to GitHub"
    assert str(notify_config.default_path()) in (rows[0]["fix"] or "")


def test_doctor_does_not_warn_without_the_setting(world):  # AC-271.12
    import doctor
    world.config.write_text("events:\n  reminder:\n    github: instant\n")
    assert [r for r in notify_config.doctor_checks() if r["status"] == doctor.WARN and "reminder" in r["detail"]]
    for notify_yaml in ("", "events:\n  reminder:\n    github: off\n", "events:\n  reminder:\n    desktop: instant\n"):
        world.config.write_text(notify_yaml)
        assert not [r for r in notify_config.doctor_checks() if "reminder" in r["detail"]]


# ---------------- AC-271.10 (guard): Slack and e-mail reminders stay possible ----------------

def test_a_reminder_goes_to_slack_when_notify_yaml_sets_it_to_instant(world, monkeypatch):  # AC-271.10
    monkeypatch.setenv("CPLAT_SLACK_WEBHOOK_SHOP_DEV", "https://hooks.slack.test/services/T/B/X")
    world.config.write_text("slack:\n  channels: ['#shop-dev']\nevents:\n  reminder:\n    slack: instant\n")
    key = "reminder:o/n:escalation:1"
    world.run([item(key=key)])
    assert [t for t, _ in world.desktop] == ["reminder 1: 265-some-spec waits for you since 2026-12-21 08:30 (2.5 h)"]
    assert len(world.posts) == 1 and "reminder 1: 265-some-spec" in world.posts[0][1]["text"]


# ---------------- AC-271.13 (the channels are in test_271_watchdog_acceptance.py and test_271_notify_unit.py) ----------------

def test_a_reminder_is_desktop_only_and_idle_and_slow_desktop_and_github_in_every_repo(world):  # AC-271.13
    cfg = notify_config.load()
    for shape in (None, "platform", "service-python"):
        assert notify_config.cells_for(cfg, "reminder", shape) == {"github": "off", "slack": "off", "email": "off", "desktop": "instant"}
        for event in ("idle", "slow"):
            cells = notify_config.cells_for(cfg, event, shape)
            assert cells["github"] == "instant" and cells["desktop"] == "instant"


def test_reminder_github_instant_in_notify_yaml_gives_no_github_cell(world):  # AC-271.13
    world.config.write_text("events:\n  reminder:\n    github: instant\n")
    cfg = notify_config.load()
    for shape in (None, "platform"):
        assert notify_config.cells_for(cfg, "reminder", shape)["github"] == "off"
    assert notify_config.cells_for(cfg, "reminder", "platform")["desktop"] == "instant"
