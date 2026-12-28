"""Spec 269 acceptance tests: a land with a pending correction merges nothing and waits for the person (AC-269.7), and a land with only
deferred approvals still merges (AC-269.11, guard).

Seam: `cplat component ship land` on the spec 171 world (land171_world.py: a bare repository stands for GitHub, a `gh` stub answers from
its real state, the checks are green). The ledger `<runs state dir>/spec-corrections.json` is written as design.md fixes it.
"""
import json

import pytest

import needs
import runlist
import ship
from land171_world import make_world
from support_239 import FILE
from support_239 import ledger_entry as deferred_entry
from support_239 import write_ledger as write_deferred
from support_266 import SPEC_DIR, feature_commit
from support_269 import entry, ledger, write_ledger

SHOP = "acme/shop-api"
BUILT = "007-price-alerts"
WAITING = "waiting for the person: {n} spec change(s) of 007-price-alerts need approval before the merge"


@pytest.fixture(autouse=True)
def runs_dir(tmp_path, monkeypatch):
    monkeypatch.setenv("CPLAT_RUNS_DIR", str(tmp_path / "runs-269"))
    monkeypatch.delenv("CPLAT_HEADLESS", raising=False)
    monkeypatch.delenv("CPLAT_UNIT", raising=False)
    monkeypatch.delenv("CPLAT_SYSTEM_DIR", raising=False)


@pytest.fixture()
def land_world(tmp_path, monkeypatch):
    return make_world(tmp_path, monkeypatch)


def pr_state(w):
    return json.loads((w.dir / "state.json").read_text())["pr"]["state"]


def land(w, capsys):
    capsys.readouterr()
    rc = w.land("ship")
    cap = capsys.readouterr()
    return rc, cap.out + cap.err


def policy(w, value):
    """`.platform/dispatch.yml` of the clone with `gates.approve_specs: <value>` (kept out of git status)."""
    (w.repo / ".platform").mkdir(exist_ok=True)
    (w.repo / ".platform" / "dispatch.yml").write_text(f"slots: 1\ngates:\n  approve_specs: {value}\n")
    with open(w.repo / ".git" / "info" / "exclude", "a") as f:
        f.write(".platform/\n")


def escalation_needs():
    """The `escalation` items of `cplat needs`, read from the run store (`needs._escalations` over the run list)."""
    return [i for i in needs._escalations(runlist.collect(30)["runs"], {}) if i["kind"] == "escalation"]


APPROVE_SPECS = pytest.mark.parametrize("approve_specs", ["human", "self", "land"])


def pending(*ids):
    return [entry(c, repo=SHOP, file=f"tests/test_{c.lower()}.py", reason=f"reason of {c}") for c in ids]


@APPROVE_SPECS
def test_a_pending_correction_stops_the_land_before_the_merge_unattended_ac_269_7(land_world, capsys, monkeypatch, approve_specs):  # AC-269.7
    monkeypatch.setenv("CPLAT_HEADLESS", "1")
    policy(land_world, approve_specs)
    write_ledger(pending("C1"))
    rc, out = land(land_world, capsys)
    assert rc == 5, out
    assert WAITING.format(n=1) in out.splitlines()
    assert land_world.events("merged") == [] and pr_state(land_world) == "OPEN"
    st = ship.load_state(land_world.repo)
    assert st["cause"] == "decision"
    (q,) = st["questions"]
    assert q["key"] == "C1" and q["suggested"] == "approve" and q["text"].startswith("C1: approve the change of tests/test_c1.py (design)")
    assert "reason of C1" in q["text"]
    assert [e["id"] for e in st["corrections"]] == ["C1"]
    (need,) = escalation_needs()
    assert need["cause"] == "decision" and need["reason"] == WAITING.format(n=1)


def test_one_question_per_item_each_with_its_key_ac_269_7(land_world, capsys, monkeypatch):  # AC-269.7
    monkeypatch.setenv("CPLAT_HEADLESS", "1")
    write_ledger(pending("C1", "C2") + [entry("C3", repo=SHOP, status="approved"), entry("C4", repo="other/repo")])
    rc, out = land(land_world, capsys)
    assert rc == 5 and WAITING.format(n=2) in out.splitlines()
    st = ship.load_state(land_world.repo)
    assert [q["key"] for q in st["questions"]] == ["C1", "C2"]
    for c in ("C1", "C2"):
        assert f"  {c} tests/test_{c.lower()}.py (design): " in out
    assert land_world.events("merged") == []
    (need,) = escalation_needs()
    assert need["cause"] == "decision" and need["reason"] == WAITING.format(n=2)


def test_an_attended_land_lists_the_items_and_the_commands_and_escalates_nothing_ac_269_7(land_world, capsys):  # AC-269.7
    write_ledger(pending("C1"))
    rc, out = land(land_world, capsys)
    assert rc == 5, out
    lines = out.splitlines()
    assert WAITING.format(n=1) in lines
    assert "  answer each: cplat spec corrections approve 007 C1 | reject 007 C1 --reason '<why>'" in lines
    assert land_world.events("merged") == []
    assert not (ship.load_state(land_world.repo) or {}).get("escalated")
    assert escalation_needs() == []


def test_a_correction_settled_in_a_committed_changelog_line_no_longer_waits_ac_269_7(land_world, capsys):  # AC-269.7
    write_ledger(pending("C1"))
    path = land_world.repo / SPEC_DIR / "spec.md"
    text = path.read_text() + "- 2026-12-23 correction C1 approved by the user: tests/test_c1.py (sha256 " + "b" * 64 + ")\n"
    feature_commit(land_world, {f"{SPEC_DIR}/spec.md": text}, "docs(spec): approve correction C1 of 007")
    rc, out = land(land_world, capsys)
    assert rc == 0, out
    assert len(land_world.events("merged")) == 1 and "waiting for the person" not in out
    assert [e["status"] for e in ledger()] == ["approved"]               # the land settled it from the committed line


@APPROVE_SPECS
def test_pending_deferred_approvals_still_merge_and_join_no_approval_ac_269_11(land_world, capsys, approve_specs):  # AC-269.11
    """Settled items and other repositories' items never wait either; the land merges as before."""
    policy(land_world, approve_specs)
    write_ledger([entry("C1", repo=SHOP, status="approved"), entry("C2", repo=SHOP, status="rejected"), entry("C3", repo="other/repo")])
    write_deferred([deferred_entry(FILE, repo=SHOP)])
    rc, out = land(land_world, capsys)
    assert rc == 0, out
    assert len(land_world.events("merged")) == 1 and "waiting for the person" not in out
