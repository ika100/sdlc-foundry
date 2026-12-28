"""Spec 245 acceptance tests: the dispatcher orders ready specs by the roadmap (AC-245.7) and is unchanged without one (AC-245.9).

Driven through `cplat dispatch plan|status|prioritize|start --once` in the world of spec 167 (dispatch_world)."""
import json
import re

from dispatch_world import world  # noqa: F401  (fixture)

OLD_DEFAULT = ["label:p0", "label:bug", "label:p1", "spec-order", "oldest"]
NEW_DEFAULT = ["label:p0", "label:bug", "roadmap", "label:p1", "spec-order", "oldest"]
ROADMAP = """# Roadmap

## Now

- **build-now**: the goal being built

## Next

- **build-next**: the goal after it

## Later

- **build-later**: some day

## Done

- **build-done**: finished
"""
NOTE = "docs/roadmap.md is not used: priority has no roadmap rule"


def roadmap(world, text=ROADMAP):
    world.commit("docs/roadmap.md", text, "docs: roadmap")


def spec_on(world, number, item=None, **kw):
    """An approved, planned spec on main that names `item` (no field when None)."""
    sid = world.spec(number, f"s{number}", **kw)
    if item is not None:
        text = (world.repo / "docs" / "specs" / sid / "spec.md").read_text().replace("---\n", f"---\nroadmap: {item}\n", 1)
        world.commit(f"docs/specs/{sid}/spec.md", text, f"spec {sid} names {item}")
    return sid


def mentions(text):
    """Roadmap text in an output: a `roadmap:` tag, a `"roadmap"` key or the file name (the temp path of a test may hold the word)."""
    return re.search(r"roadmap[:\"]|docs/roadmap|\broadmap\b", text.replace("_roadmap_", "_"))


def names(doc):
    """`#<n>` for an issue, `s<n>` for a spec, in the order of the candidates."""
    out = []
    for c in doc["candidates"]:
        out.append(c["item"] if c["item"].startswith("#") else "s" + str(int(re.search(r"\d+", c["item"]).group())))
    return out


# ---------------- AC-245.7: the order ----------------

def test_pins_then_p0_then_bug_then_now_then_next_then_the_rest_ac_245_7(world):  # AC-245.7
    world.policy(sources=["issues", "specs"], slots=9)
    roadmap(world)
    world.issue(1, title="plain", labels=["triaged"], created="2026-11-01T08:00:00Z")
    world.issue(2, title="p0", labels=["triaged", "p0"], created="2026-11-04T08:00:00Z")
    world.issue(3, title="bug", labels=["triaged", "bug"], created="2026-11-03T08:00:00Z")
    spec_on(world, 10, "build-later")
    spec_on(world, 11)
    spec_on(world, 12, "build-done")
    spec_on(world, 13, "no-such-item")
    spec_on(world, 15, "build-now")           # the specs of Now and Next items have the higher numbers
    spec_on(world, 16, "build-next")
    order = names(world.plan())
    assert order[:4] == ["#2", "#3", "s15", "s16"], order
    assert set(order[4:]) == {"#1", "s10", "s11", "s12", "s13"}


def test_a_pinned_item_stays_first_ac_245_7(world):  # AC-245.7
    world.policy(sources=["issues", "specs"], slots=9)
    roadmap(world)
    world.issue(1, title="plain", labels=["triaged"], created="2026-11-01T08:00:00Z")
    spec_on(world, 5)
    spec_on(world, 10, "build-now")
    assert world.run("prioritize", "#1").rc == 0
    assert names(world.plan())[:3] == ["#1", "s10", "s5"]


def test_among_bug_specs_a_now_spec_goes_before_a_next_spec_before_the_rest_ac_245_7(world):  # AC-245.7
    world.policy(sources=["specs"], slots=9)
    roadmap(world)
    for n in (5, 6, 7):
        world.issue(n, title=f"bug {n}", labels=["triaged", "bug"], created=f"2026-11-0{n}T08:00:00Z")
    spec_on(world, 30, "build-next", tracks=(5,))
    spec_on(world, 31, None, tracks=(6,))
    spec_on(world, 32, "build-now", tracks=(7,))
    spec_on(world, 33, "build-now")
    assert [n for n in names(world.plan()) if n.startswith("s")] == ["s32", "s30", "s31", "s33"]   # a bug spec goes before a plain Now spec


def test_inside_each_group_p1_then_spec_order_decide_ac_245_7(world):  # AC-245.7
    world.policy(sources=["specs"], slots=9)
    roadmap(world)
    spec_on(world, 2, None)
    spec_on(world, 20, "build-now", priority="P2")
    spec_on(world, 21, "build-now", priority="P1")
    spec_on(world, 22, "build-now", priority="P1")
    spec_on(world, 23, "build-next", priority="P1")
    assert names(world.plan()) == ["s21", "s22", "s20", "s23", "s2"]


def test_the_default_priority_list_has_the_roadmap_rule_when_the_repo_has_a_roadmap_ac_245_7(world):  # AC-245.7
    world.policy(sources=["specs"], slots=2)
    roadmap(world)
    spec_on(world, 10, "build-now")
    doc = world.plan()
    assert doc["policy"]["values"]["priority"] == NEW_DEFAULT
    assert doc.get("roadmap") == {"file": "docs/roadmap.md", "used": True, "note": None}


def test_each_candidate_of_a_now_or_next_item_carries_the_tag_ac_245_7(world):  # AC-245.7
    world.policy(sources=["issues", "specs"], slots=9)
    roadmap(world)
    world.issue(1, title="plain", labels=["triaged"])
    spec_on(world, 10, "build-now")
    spec_on(world, 11, "build-next")
    spec_on(world, 12, "build-later")
    spec_on(world, 13)
    spec_on(world, 14, "no-such-item")
    doc = world.plan()
    tags = {n: c.get("roadmap") for n, c in zip(names(doc), doc["candidates"])}
    assert tags["s10"] == "now (build-now)" and tags["s11"] == "next (build-next)"
    assert all("roadmap" not in c for n, c in zip(names(doc), doc["candidates"]) if n in ("#1", "s12", "s13", "s14"))
    text = world.run("plan").out
    assert any("roadmap: now (build-now)" in ln for ln in text.splitlines())
    assert any("roadmap: next (build-next)" in ln for ln in text.splitlines())
    assert "roadmap: later" not in text


def test_status_tags_the_queued_spec_of_a_next_item_ac_245_7(world):  # AC-245.7
    world.policy(sources=["specs"], slots=1)
    world.behave(mode="wait")
    roadmap(world)
    spec_on(world, 10, "build-now")
    spec_on(world, 11, "build-next")
    r = world.run("start", "--once")
    assert r.rc == 0, r
    doc = world.run("status", "--json").json()
    rows = [q for q in doc["queue"] + doc["held"] if "11" in str(q["item"])]
    assert rows, doc
    assert rows[0].get("roadmap") == "next (build-next)"
    text = world.run("status").out
    assert any("roadmap: next (build-next)" in ln for ln in text.splitlines())


def test_a_policy_priority_with_the_roadmap_rule_orders_by_it_ac_245_7(world):  # AC-245.7
    world.policy(sources=["specs"], slots=9, priority=["roadmap", "spec-order"])
    roadmap(world)
    spec_on(world, 5, None)
    spec_on(world, 6, "build-next")
    spec_on(world, 10, "build-now")
    doc = world.plan()
    assert names(doc) == ["s10", "s6", "s5"]
    assert doc.get("roadmap") == {"file": "docs/roadmap.md", "used": True, "note": None}


def test_a_policy_priority_without_the_rule_gets_a_note_ac_245_7(world):  # AC-245.7
    world.policy(sources=["specs"], slots=9, priority=["label:bug", "spec-order"])
    roadmap(world)
    spec_on(world, 5, None)
    spec_on(world, 10, "build-now")
    doc = world.plan()
    assert doc.get("roadmap") == {"file": "docs/roadmap.md", "used": False, "note": NOTE}
    assert f"note: {NOTE}" in world.run("plan").out.splitlines()
    assert names(doc) == ["s5", "s10"]          # the file does not order the work


def test_the_roadmap_is_read_from_the_default_branch_ac_245_7(world):  # AC-245.7
    world.policy(sources=["specs"], slots=9)
    roadmap(world)
    spec_on(world, 5, None)
    spec_on(world, 10, "build-now")
    (world.repo / "docs" / "roadmap.md").write_text("## Later\n\n- **build-now**: moved in the working tree only\n")
    assert names(world.plan()) == ["s10", "s5"]      # origin/main says Now; the working tree is not read


# ---------------- AC-245.9 (guard): no roadmap, no change ----------------

def _items(world):
    world.issue(1, title="plain", labels=["triaged"], created="2026-11-01T08:00:00Z")
    world.issue(2, title="p1", labels=["triaged", "p1"], created="2026-11-02T08:00:00Z")
    world.issue(3, title="bug", labels=["triaged", "bug"], created="2026-11-03T08:00:00Z")
    world.issue(4, title="p0", labels=["triaged", "p0"], created="2026-11-04T08:00:00Z")


def test_plan_without_a_roadmap_has_the_old_order_the_old_rules_and_no_roadmap_text_ac_245_9(world):  # AC-245.9
    world.policy(sources=["issues", "specs"], slots=9)
    _items(world)
    spec_on(world, 7, None)
    doc = world.plan()
    assert names(doc)[:2] == ["#4", "#3"]
    assert doc["policy"]["values"]["priority"] == OLD_DEFAULT
    assert "roadmap" not in doc
    assert all("roadmap" not in c for c in doc["candidates"])
    assert not mentions(world.run("plan").out)


def test_status_without_a_roadmap_has_no_roadmap_text_ac_245_9(world):  # AC-245.9
    world.policy(sources=["specs"], slots=2)
    world.behave(mode="wait")
    spec_on(world, 10, None)
    spec_on(world, 11, None)
    assert world.run("start", "--once").rc == 0
    doc = world.run("status", "--json").json()
    assert not mentions(json.dumps(doc))
    assert not mentions(world.run("status").out)


def test_a_policy_priority_list_is_untouched_without_a_roadmap_ac_245_9(world):  # AC-245.9
    world.policy(sources=["issues"], slots=9, priority=["label:bug", "oldest"])
    _items(world)
    doc = world.plan()
    assert doc["policy"]["values"]["priority"] == ["label:bug", "oldest"]
    assert "roadmap" not in doc and not mentions(world.run("plan").out)
