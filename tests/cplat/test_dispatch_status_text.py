"""Module-level tests of dispatch_status_text (spec 272): the status text from a hand-made `status --json` document."""
import re

import dispatch_status_text as text

PR = "https://github.com/acme/shop-api/pull/9"


def _doc(**over) -> dict:
    doc = {
        "schema": 1, "repo": "acme/shop-api", "loop": {"running": True, "pid": 4321}, "paused": None, "release_hold": None,
        "plan": None, "cost": {"used_usd": 1.2, "limit_usd": 5.0, "month_used_usd": 0, "month_limit_usd": None},
        "warnings": [], "hints": [], "starts": {"allowed": True, "why_not": None, "text": None}, "idle": None,
        "slots": {"total": 2, "units": [], "manual": []}, "queue": [], "held": [], "waiting": [], "needs_you": [], "escalated": [],
        "tokens": {"day": "2026-11-10", "used": 1234567, "limit": 20_000_000, "raised": False, "unknown": []},
        "last_cycle": "2026-11-10T11:59:00", "platform": None, "today": {"delivered": 3, "escalated": 1}}
    doc.update(over)
    return doc


def _unit(slot=1, item="#12", title="Fix the parser", **over) -> dict:
    return {"slot": slot, "unit": f"issue-{slot}.1", "item": item, "kind": "fix", "mode": "single", "phase": "running",
            "since": "2026-11-10T09:05:00", "tokens": 1500, "pid": 1, "log": f"/tmp/log{slot}", "pr": PR, "title": title, "tasks": None,
            "last_activity": "2026-11-10T09:41:10", "quiet_minutes": None, "wait": None, **over}


def _wait(n, item, reason="no-free-slot", wtext="no free slot", **over) -> dict:
    return {"position": n, "item": item, "key": "k", "kind": "fix", "title": f"title {n}", "mode": "single",
            "waits_for": {"group": "slots", "reason": reason, "text": wtext}, **over}


def _lines(doc, **kw) -> list[str]:
    return text.render(doc, **kw).splitlines()


def _cells(row: str) -> list[str]:
    return re.split(r"\s{2,}", row.strip())


def test_header_variants():
    assert _lines(_doc())[:3] == ["dispatcher: running (pid 4321)", "cost today: $1.20 of $5.00", "starts: allowed"]
    assert _lines(_doc(loop={"running": False, "pid": None}, paused="pause"))[0] == "dispatcher: not running  [pause]"
    assert "starts: paused" in _lines(_doc(starts={"allowed": False, "why_not": "paused", "text": "paused"}))
    assert "starts: draining" in _lines(_doc(starts={"allowed": False, "why_not": "drain", "text": "drain"}))
    assert "starts: held: 5-hour stop" in _lines(_doc(starts={"allowed": False, "why_not": "plan window", "text": "5-hour stop"}))


def test_release_hold_is_the_second_line():
    hold = {"version": "6.1.0", "since": "2026-11-10T10:20:00", "state": "running", "expires": None}
    lines = _lines(_doc(release_hold=hold))
    assert lines[1].startswith("release hold: 6.1.0 since ")


def test_idle_line_only_with_a_free_slot():
    idle = {"free": 1, "total": 2, "reason": "nothing-ready", "text": "nothing ready"}
    assert "idle: 1 of 2 slots free: nothing ready" in _lines(_doc(idle=idle))
    assert not [ln for ln in _lines(_doc()) if ln.startswith("idle:")]


def test_the_table_has_one_row_per_unit_and_a_remote_row():
    remote = {"claim_id": "c1", "item": "#42", "kind": "fix", "phase": "building", "title": "Retry mails", "pr": None,
              "claimed_at": "2026-11-10T10:00:00", "lease_expires_at": "2026-11-10T16:00:00"}
    doc = _doc(slots={"total": 3, "units": [_unit(), _unit(2, "spec-007", "Price alerts", kind="ship", phase="build", pr=None,
                                                          tasks={"done": 2, "total": 5})], "manual": [], "remote": [remote]})
    lines = _lines(doc)
    head = next(i for i, ln in enumerate(lines) if ln.startswith("slot  "))
    assert _cells(lines[head]) == ["slot", "item", "name", "kind", "phase", "tasks", "since", "tokens", "last activity", "pr"]
    assert _cells(lines[head + 1]) == ["1", "#12", "Fix the parser", "fix", "running", "-", "09:05", "1,500", "09:41", "#9"]
    assert _cells(lines[head + 2])[5] == "2/5" and _cells(lines[head + 2])[-1] == "-"
    assert _cells(lines[head + 3]) == ["remote", "#42", "Retry mails", "fix", "claimed", "-", "10:00", "-", "lease until 16:00", "-"]
    assert "  remote: c1 #42 (lease until 16:00)" in lines
    assert all(ln == ln.rstrip() for ln in lines)


def test_quiet_waiting_and_paused_cells():
    paused = _unit(3, "#3", "p", phase="paused", paused_at={"phase": "build", "checkpoint": "abcdef0123"})
    doc = _doc(slots={"total": 3, "units": [_unit(quiet_minutes=31), _unit(2, "#2", "w", wait="cplat ship wait 12"), paused],
                      "manual": []})
    lines = _lines(doc)
    head = next(i for i, ln in enumerate(lines) if ln.startswith("slot  "))
    assert _cells(lines[head + 1])[8] == "quiet 31 min" and lines[head + 2] == "    log: /tmp/log1"
    assert _cells(lines[head + 3])[8] == "waiting: cplat ship wait 12"
    assert _cells(lines[head + 4])[4] == "paused (phase build, checkpoint abcdef0)"


def test_the_name_is_fitted_to_the_width_and_never_below_12():
    name = "Fix the extremely long running parser crash on empty carts"
    doc = _doc(slots={"total": 1, "units": [_unit(title=name)], "manual": []})

    def row(width):
        lines = text.render(doc, width=width).splitlines()
        return lines, _cells(next(ln for ln in lines if ln.startswith("1  ")))

    assert row(None)[1][2] == name
    lines, cells = row(80)
    assert cells[2].endswith("…") and len(cells[2]) < len(name) and all(len(ln) <= 80 for ln in lines if re.match(r"1\s", ln))
    assert len(row(40)[1][2]) == 12 and row(40)[1][2].endswith("…")
    assert row(500)[1][2] == name


def test_queue_before_the_first_cycle_and_with_fourteen_or_ten_items():
    assert "queue: no cycle yet (cplat dispatch plan shows the candidates)" in _lines(_doc(last_cycle=None))
    fourteen = _doc(waiting=[_wait(i, f"#{i}") for i in range(1, 15)])
    lines = _lines(fourteen)
    assert "queue (14):" in lines and len([ln for ln in lines if re.match(r"\d+\. ", ln)]) == 10
    assert "  +4 more (cplat dispatch status --all)" in lines
    every = _lines(fourteen, all_items=True)
    assert len([ln for ln in every if re.match(r"\d+\. ", ln)]) == 14 and not [ln for ln in every if "more (" in ln]
    ten = _lines(_doc(waiting=[_wait(i, f"#{i}") for i in range(1, 11)]))
    assert "queue (10):" in ten and not [ln for ln in ten if "more (" in ln]


def test_queue_line_has_title_reason_and_roadmap_tag():
    lines = _lines(_doc(waiting=[_wait(1, "#5", "blocked", "blocked (#1 is open)", roadmap="now (build-now)")]))
    assert "1. #5  fix  title 1  waits for: blocked (#1 is open)  roadmap: now (build-now)" in lines


def test_needs_you_empty_and_full():
    assert "needs you: nothing" in _lines(_doc())
    needs = [{"item": "spec-009", "kind": "approve", "since": "2026-11-10T08:30:00", "reason": "draft  without\nquestions",
              "command": "/component:spec approve 9"}]
    lines = _lines(_doc(needs_you=needs))
    assert "needs you (1):" in lines
    assert "  spec-009  approve  since 08:30  draft without questions  → /component:spec approve 9" in lines


def test_held_splits_off_queued_and_person_reasons():
    held = [{"item": "#8", "reason": "duplicate", "detail": "PR #77"}, {"item": "#1", "reason": "hold", "detail": "vendor fix"},
            {"item": "#4", "reason": "skipped", "detail": "infra"}, {"item": "#2", "reason": "needs-decision", "detail": "x"},
            {"item": "#5", "reason": "blocked", "detail": "#1 is open"}]
    lines = _lines(_doc(held=held, waiting=[_wait(1, "#8")]))
    assert "held (3):" in lines
    assert "  #8  title 1  held: duplicate (PR #77)" in lines
    assert "  #1  -  held: vendor fix" in lines and "  #4  -  held: skipped (infra)" in lines


def test_the_tail_ends_with_the_today_line():
    doc = _doc(tokens={"day": "2026-11-10", "used": 1234567, "limit": None, "raised": True, "unknown": ["issue-2.1"]},
               warnings=["warn"], hints=["hint"])
    lines = _lines(doc)
    assert lines[-1] == "today (2026-11-10): delivered 3 · escalated 1 · tokens 1,234,567 of no limit set (raised for today)"
    assert lines.index("warn") < lines.index("hint") < lines.index("usage unknown: issue-2.1") < lines.index("last cycle: 2026-11-10T11:59:00")
    assert not [ln for ln in lines if ln.startswith("tokens today")]
