"""Unit tests of the pure rollback gates (spec 256)."""
from __future__ import annotations

import rollback_gates as g

SHA_A = "sha-" + "a" * 40
SHA_B = "sha-" + "b" * 40


def test_reason_problem():
    assert g.reason_problem("dev", None, False) is None
    assert g.reason_problem("prod", None, True) is None
    assert g.reason_problem("staging", "too short", False) == "--reason needs at least three words for a staging rollback"
    assert g.reason_problem("prod", "bad deploy found", False) is None


def test_confirm_problem():
    assert g.confirm_problem("dev", None) is None
    assert g.confirm_problem("dev", "") is None
    assert g.confirm_problem("prod", "prod") is None
    msg = "--confirm prod belongs to --env prod"
    assert g.confirm_problem("staging", "prod") == msg
    assert g.confirm_problem("prod", "yes") == msg


def test_unattended():
    assert not g.unattended({})
    assert not g.unattended({"CPLAT_HEADLESS": ""})
    assert g.unattended({"CPLAT_HEADLESS": "1"})
    assert g.unattended({"CPLAT_UNIT": "1"})


def test_autonomy_problem():
    assert g.autonomy_problem("prod", {}, True, True) is None
    assert g.autonomy_problem("prod", {}, False, False) is None
    assert g.autonomy_problem("prod", {}, True, False, components=["a", "b"]) == (
        "an unattended run never rolls back production: a person runs /instance:rollback a b --env prod"
    )
    assert "<component>" in g.autonomy_problem("prod", {}, True, False)
    assert g.autonomy_problem("dev", {"a": "act"}, True, False) is None
    assert g.autonomy_problem("dev", {"a": "improve"}, True, False) is None
    assert g.autonomy_problem("staging", {"a": "propose"}, True, False) == (
        "a in staging: autonomy level propose does not let an unattended run roll back (needs act)"
    )
    assert g.autonomy_problem("staging", {"a": "observe"}, False, False) is None


def test_about_and_digest_lines():
    assert g.about_line([("a", "1.0.1", "1.0.0")]) == (
        "ABOUT TO ROLL BACK PRODUCTION: a 1.0.1 → 1.0.0; re-run with --confirm prod"
    )
    assert g.about_line([("a", SHA_A, SHA_B), ("b", "2.0.0", "1.9.0")]) == (
        f"ABOUT TO ROLL BACK PRODUCTION: a {SHA_A} → {SHA_B}, b 2.0.0 → 1.9.0; re-run with --confirm prod"
    )
    assert g.digest_line("1.0.0", "t1", "t2") == "digest check not applied: 1.0.0 ran in prod from t1 to t2"


def test_db_warnings():
    assert g.db_warnings("a", "1.0.0", [], False) == []
    one = "WARNING: a uses its database: schema changes made since 1.0.0 are not undone; check that 1.0.0 runs on the current schema"
    assert g.db_warnings("a", "1.0.0", [], True) == [one]
    assert g.db_warnings("a", "1.0.0", ["pg", "my"], True) == [one.replace("its database", "pg"), one.replace("its database", "my")]
    assert len(g.db_warnings("a", "1.0.0", ["pg"], False)) == 1


def test_title_and_branch():
    assert g.title([("a", SHA_A, SHA_B)], "dev") == "chore(rollback): a dev sha-aaaaaaa → sha-bbbbbbb"
    assert g.title([("a", "1.2.3", "1.2.2")], "prod") == "chore(rollback): a prod 1.2.3 → 1.2.2"
    assert g.title([("a", "1", "0"), ("b", "1", "0")], "staging") == "chore(rollback): a b staging"
    assert g.branch(["a"], "dev") == "rollback/a-dev"
    assert g.branch(["a", "b"], "prod") == "rollback/a-b-prod"


def test_body_full():
    out = g.body(
        [("a", "1.0.0", "1.0.1", 7, "Add thing")],
        "prod",
        reason="bad deploy found",
        digest_lines=["digest check not applied: x"],
        warnings=["WARNING: y"],
    )
    assert out == (
        "Rollback of a in prod.\n\n"
        "- a: `1.0.0` (was `1.0.1`; undoes #7 Add thing)\n\n"
        "Reason: bad deploy found\n\n"
        "digest check not applied: x\n\n"
        "WARNING: y\n\n"
        "**Production rollback — review carefully.**\n"
    )


def test_body_minimal_dev_and_fallback():
    out = g.body([("a", SHA_A, SHA_B, None, None)], "dev", dev=True)
    assert out == f"Rollback of a in dev.\n\n- a: `{SHA_A}` (was `{SHA_B}`)\n\n{g.DEV_LINE}\n"
    assert "Reason" not in out and "Production" not in out
