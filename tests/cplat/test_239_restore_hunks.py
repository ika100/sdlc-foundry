"""#1461: `cplat spec deferred restore` takes back only the change the reviewer's finding names.

A deferral can hold two changes of one frozen acceptance test file: an approved fix in one test and a looser bound in another.
The reviewer flags the looser one (DEFERRED LOOSER); restore puts back the hunks of the test or criterion the finding names,
keeps the others and records them again as a deferred approval. When the changes cannot be told apart, the whole file goes
back and the output says why. Seams: `spec.main(["deferred", ...])` on the world of support_239.py.
"""
import hashlib

from support_239 import FILE, KEPT, OLD, SPEC, world  # noqa: F401  (fixture)

LOOSER = 'assert call_hook() >= 1'
# the approved fix in test_alert (AC-007.1, assertions kept) and a looser assertion in test_hook (AC-007.2)
TWO = KEPT.replace("assert call_hook() == 1", LOOSER)
# the same looser assertion, and a change to the module-level fixture that belongs to no test
WITH_FIXTURE = OLD.replace("return Client()", "return Client(timeout=6)").replace("assert call_hook() == 1", LOOSER)


def deferred(world, text):
    """`text` committed on the feature branch and deferred by an unattended run under the system ship's answer."""
    world.unattended()
    world.with_run()
    world.ship_state()
    world.write(text)
    world.commit_push()
    rc, out, err = world.defer(FILE)
    assert rc == 0 and "deferred approval recorded (rule: answer)" in out, out + err


def restore(world, finding):
    world.unattended()
    rc, out, err = world.deferred("restore", SPEC, FILE, "--finding", finding)
    assert rc == 0, err
    return out.splitlines()


def test_the_finding_names_one_criterion_only_its_change_goes_back(world):
    deferred(world, TWO)
    finding = "AC-007.2 NOT MET: the hook check accepts any count"
    lines = restore(world, finding)
    assert (world.root / FILE).read_text() == KEPT
    assert lines[0] == f"{FILE}: put back only the flagged change (DEFERRED LOOSER: {finding})"
    assert lines[1].startswith("  put back: test_hook") and lines[2].startswith("  kept: test_alert")
    assert "rule: assertions kept" in lines[2]
    old, new = sorted(world.ledger(), key=lambda e: e["status"] != "reverted")
    assert old["status"] == "reverted" and old["settle_reason"] == finding
    assert new["status"] == "pending" and new["sha256"] == hashlib.sha256(KEPT.encode()).hexdigest()
    assert world.approvals()[world.red][FILE]["kind"] == "deferred"
    assert world.test_diff()[0] == 0                                      # the kept fix stays approved
    assert world.deferred(SPEC, "--reviewer")[1].splitlines() == [f"DEFERRED: {FILE} — assertions kept — {new['reason']}"]


def test_the_finding_names_a_test_function_only_its_change_goes_back(world):
    deferred(world, TWO)
    restore(world, "test_hook: DEFERRED LOOSER, `>= 1` passes without the hook")
    assert (world.root / FILE).read_text() == KEPT


def test_the_finding_names_every_changed_test_the_whole_file_goes_back(world):
    deferred(world, TWO)
    finding = "AC-007.1 and AC-007.2 both looser"
    assert restore(world, finding) == [f"{FILE}: restored to its last accepted content (DEFERRED LOOSER: {finding})"]
    assert (world.root / FILE).read_text() == OLD
    assert [e["status"] for e in world.ledger()] == ["reverted"]


def test_a_change_outside_every_test_puts_back_the_whole_file_and_says_so(world):
    deferred(world, WITH_FIXTURE)
    finding = "AC-007.2 NOT MET: looser"
    lines = restore(world, finding)
    assert (world.root / FILE).read_text() == OLD
    assert lines[0] == f"{FILE}: restored to its last accepted content (DEFERRED LOOSER: {finding})"
    assert lines[1].startswith("  whole file: a change outside every test")
    assert [e["status"] for e in world.ledger()] == ["reverted"]


def test_a_file_changed_after_the_deferral_goes_back_whole(world):
    deferred(world, TWO)
    world.write(TWO + "\n# later edit\n")
    lines = restore(world, "AC-007.2 looser")
    assert (world.root / FILE).read_text() == OLD
    assert lines[1] == "  whole file: the file changed after the deferral"
