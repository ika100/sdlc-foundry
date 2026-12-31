"""Spec 270 acceptance tests: the host load cap (AC-270.11).

The world of spec 167 (`dispatch_world`). The machine is read through the seam `CPLAT_HOST_PROBE="<load5>,<free GiB>"`
(`?` for an unknown free memory), which replaces both readings. Contract: design.md, Host policy keys, `host_load`, Cycle, Status.
Results are read as parsed documents (`plan --json`, `status --json`); the text lines are the ones the criterion names.
"""
import pytest

from dispatch_world import git, world  # noqa: F401  (fixture)

PLAN_FILES = "files: [f1.py]"


def specs(world, *rows):
    """`rows`: (number, files). Returns the spec ids; each spec has an approved plan listing its files."""
    out = []
    for number, files in rows:
        sid = world.spec(number, "feature", plan="single")
        p = world.repo / "docs" / "specs" / sid / "plan.md"
        assert PLAN_FILES in p.read_text()
        p.write_text(p.read_text().replace(PLAN_FILES, f"files: [{', '.join(files)}]"))
        git(world.repo, "add", "-A")
        git(world.repo, "commit", "-qm", f"plan {sid}")
        git(world.repo, "push", "-q", "origin", "main")
        git(world.repo, "fetch", "-q", "origin")
        out.append(sid)
    return out


def cand(doc, number):
    [c] = [c for c in doc["candidates"] if f"{number:03d}" in c["item"]]
    return c


def started(world):
    return [c["unit"] for c in world.calls()]


def host(world):
    r = world.run("status", "--json")
    assert r.rc == 0, r
    return r.json()["host"]


# ---------------- AC-270.11: a start only while the host has room ----------------

def test_a_busy_load_holds_the_next_ready_item_and_starts_nothing_ac_270_11(world, monkeypatch):  # AC-270.11
    world.policy(sources=["specs"], slots=3, ship_slots=3, host={"max_load": 12})
    specs(world, (7, ["src/a.py"]), (8, ["src/b.py"]))
    monkeypatch.setenv("CPLAT_HOST_PROBE", "14.2,18.4")
    world.behave(mode="wait")
    first = cand(world.plan(), 7)
    assert first["verdict"] == "held" and first["reason"] == "host busy"
    assert first["detail"] == "load 14.2 of 12, 18.4 GiB free"
    assert "held: host busy (load 14.2 of 12, 18.4 GiB free)" in world.run("plan").out
    assert world.run("start", "--once").rc == 0
    assert started(world) == []


def test_a_busy_host_leaves_later_items_in_the_queue_without_a_start_ac_270_11(world, monkeypatch):  # AC-270.11
    world.policy(sources=["specs"], slots=3, ship_slots=3, host={"max_load": 12})
    specs(world, (7, ["src/a.py"]), (8, ["src/b.py"]))
    monkeypatch.setenv("CPLAT_HOST_PROBE", "14.2,18.4")
    second = cand(world.plan(), 8)
    assert second["verdict"] == "ready" and second["slot"] is None


def test_too_little_free_memory_holds_a_start_ac_270_11(world, monkeypatch):  # AC-270.11
    world.policy(sources=["specs"], slots=2, host={"max_load": 12})                  # min_free_memory defaults to 4 GiB
    specs(world, (7, ["src/a.py"]))
    monkeypatch.setenv("CPLAT_HOST_PROBE", "1.0,3.1")
    held = cand(world.plan(), 7)
    assert held["verdict"] == "held" and held["reason"] == "host busy"
    assert held["detail"] == "load 1.0 of 12, 3.1 GiB free"
    assert world.run("start", "--once").rc == 0
    assert started(world) == []


def test_a_load_equal_to_the_cap_is_busy_and_below_it_a_unit_starts_ac_270_11(world, monkeypatch):  # AC-270.11
    world.policy(sources=["specs"], slots=2, host={"max_load": 12})
    specs(world, (7, ["src/a.py"]))
    world.behave(mode="wait")
    monkeypatch.setenv("CPLAT_HOST_PROBE", "12.0,18.4")
    assert cand(world.plan(), 7)["reason"] == "host busy"
    monkeypatch.setenv("CPLAT_HOST_PROBE", "11.9,18.4")
    assert world.run("start", "--once").rc == 0
    assert started(world) == ["spec-007.1"]


def test_a_busy_host_never_stops_a_running_unit_ac_270_11(world, monkeypatch):  # AC-270.11
    world.policy(sources=["specs"], slots=3, ship_slots=3, host={"max_load": 12})
    specs(world, (7, ["src/a.py"]))
    world.behave(mode="wait")
    monkeypatch.setenv("CPLAT_HOST_PROBE", "2.0,18.4")
    assert world.run("start", "--once").rc == 0 and started(world) == ["spec-007.1"]
    [running] = world.calls()
    specs(world, (8, ["src/b.py"]))
    monkeypatch.setenv("CPLAT_HOST_PROBE", "40.0,1.0")
    assert world.run("start", "--once").rc == 0
    assert world.alive(running["pid"])
    assert started(world) == ["spec-007.1"]                                          # the second spec is held, not started
    assert cand(world.plan(), 8)["reason"] == "host busy"


def test_memory_check_off_with_min_free_memory_zero_ac_270_11(world, monkeypatch):  # AC-270.11
    world.policy(sources=["specs"], slots=2, host={"max_load": 12, "min_free_memory": 0})
    specs(world, (7, ["src/a.py"]))
    world.behave(mode="wait")
    monkeypatch.setenv("CPLAT_HOST_PROBE", "1.0,0.5")
    assert world.run("start", "--once").rc == 0
    assert started(world) == ["spec-007.1"]


def test_an_unknown_free_memory_never_holds_a_start_ac_270_11(world, monkeypatch):  # AC-270.11
    world.policy(sources=["specs"], slots=2, host={"max_load": 12})
    specs(world, (7, ["src/a.py"]))
    world.behave(mode="wait")
    monkeypatch.setenv("CPLAT_HOST_PROBE", "3.2,?")
    assert "host: load 3.2 of 12, ? GiB free" in world.run("status").out.splitlines()
    assert host(world)["free_gib"] is None and host(world)["busy"] is False
    assert world.run("start", "--once").rc == 0
    assert started(world) == ["spec-007.1"]


def test_the_default_load_cap_is_the_number_of_cpu_cores_ac_270_11(world, monkeypatch):  # AC-270.11
    import os
    world.policy(sources=["specs"], slots=2)
    monkeypatch.setenv("CPLAT_HOST_PROBE", "0.5,18.4")
    r = world.run("status", "--json")
    assert r.rc == 0, r
    h = r.json().get("host")
    assert h is not None, "status --json has no host object"
    assert h["max_load"] == (os.cpu_count() or 1)
    assert h["min_free_gib"] == 4


# ---------------- AC-270.11: a fix start and a filler start are held too ----------------

def test_a_busy_host_holds_a_fix_start_too_ac_270_11(world, monkeypatch):  # AC-270.11
    world.policy(sources=["issues"], slots=2, host={"max_load": 12})
    world.issue(1, title="a plain bug", labels=["triaged", "bug"])
    world.behave(mode="wait")
    monkeypatch.setenv("CPLAT_HOST_PROBE", "14.2,18.4")
    fix = world.cand(world.plan(), "#1")
    assert fix["kind"] == "fix" and fix["verdict"] == "held" and fix["reason"] == "host busy"
    assert fix["detail"] == "load 14.2 of 12, 18.4 GiB free" and fix["slot"] is None
    assert world.run("start", "--once").rc == 0
    assert started(world) == []
    monkeypatch.setenv("CPLAT_HOST_PROBE", "3.0,18.4")                               # the hold ends with the load
    assert world.run("start", "--once").rc == 0
    assert started(world) == ["issue-1.1"]


def _filler_window(world):
    from support_210 import fresh, H
    fresh(world, five=10.0, week=60.0, week_remaining=10 * H)                        # the last 24 hours before the weekly reset


def test_a_busy_host_holds_a_filler_only_start_too_ac_270_11(world, monkeypatch):  # AC-270.11
    world.policy(sources=["issues"], slots=2, host={"max_load": 12}, budget={"mode": "plan"})
    world.issue(1, title="nice to have", labels=["triaged", "enhancement"])
    world.behave(mode="wait")
    _filler_window(world)
    monkeypatch.setenv("CPLAT_HOST_PROBE", "14.2,18.4")
    doc = world.plan()
    assert doc["plan"]["filler"] is True
    held = world.cand(doc, "#1")
    assert held["verdict"] == "held" and held["reason"] == "host busy" and held["slot"] is None
    assert held["detail"] == "load 14.2 of 12, 18.4 GiB free"
    assert world.run("start", "--once").rc == 0
    assert started(world) == []
    monkeypatch.setenv("CPLAT_HOST_PROBE", "3.0,18.4")
    assert world.run("start", "--once").rc == 0
    assert started(world) == ["issue-1.1"]


def test_a_busy_host_holds_a_filler_task_too_ac_270_11(world, monkeypatch):  # AC-270.11
    task = {"name": "bench", "command": "touch ran.marker"}
    world.policy(sources=["issues"], slots=2, host={"max_load": 12}, budget={"mode": "plan", "plan": {"filler_tasks": [task]}})
    _filler_window(world)
    monkeypatch.setenv("CPLAT_HOST_PROBE", "14.2,18.4")
    [c] = [c for c in world.plan()["candidates"] if c["item"] == "task:bench"]
    assert c["verdict"] == "held" and c["reason"] == "host busy" and c["slot"] is None
    assert world.run("start", "--once").rc == 0
    assert started(world) == []
    assert not list((world.dispatch_dir() / "worktrees").glob("*/ran.marker"))


# ---------------- AC-270.11: the status host line ----------------

def test_status_shows_the_host_line_after_the_slots_line_ac_270_11(world, monkeypatch):  # AC-270.11
    world.policy(sources=["specs"], slots=2, host={"max_load": 12})
    monkeypatch.setenv("CPLAT_HOST_PROBE", "3.2,18.4")
    lines = world.run("status").out.splitlines()
    assert "host: load 3.2 of 12, 18.4 GiB free" in lines
    slots = [i for i, ln in enumerate(lines) if ln.startswith("slots:")]
    assert slots and lines.index("host: load 3.2 of 12, 18.4 GiB free") > slots[0]


def test_status_json_has_the_host_object_ac_270_11(world, monkeypatch):  # AC-270.11
    world.policy(sources=["specs"], slots=2, host={"max_load": 9.5, "min_free_memory": 2})
    monkeypatch.setenv("CPLAT_HOST_PROBE", "3.24,18.4")
    assert host(world) == {"load": 3.2, "max_load": 9.5, "free_gib": 18.4, "min_free_gib": 2, "busy": False}
    monkeypatch.setenv("CPLAT_HOST_PROBE", "9.5,18.4")
    assert host(world)["busy"] is True


# ---------------- AC-270.11: policy keys ----------------

@pytest.mark.parametrize("host_doc,message", [
    ({"max_load": 0}, "host.max_load: 0 is not allowed (allowed: a number > 0 or null)"),
    ({"max_load": True}, "host.max_load"),
    ({"min_free_memory": -1}, "host.min_free_memory: -1 is not allowed (allowed: a number >= 0 (GiB))"),
    ({"cores": 4}, "unknown key (allowed: max_load, min_free_memory)"),
], ids=["zero-load", "bool-load", "negative-memory", "unknown-key"])
def test_bad_host_policy_values_are_refused_ac_270_11(world, host_doc, message):  # AC-270.11
    world.policy(sources=["specs"], slots=2, host=host_doc)
    r = world.run("plan")
    assert r.rc != 0
    assert message in r.out + r.err
