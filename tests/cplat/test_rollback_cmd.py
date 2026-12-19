"""Unit tests of `cplat instance rollback` (scripts/cplat/rollback.py): the JSON contract, the set-by fallbacks, the check order.

They reuse the temporary gitops repo of the acceptance tests (`World`: real pin commits; `gh`, `registry.gh` and `gitops.open_pr`
replaced) and drop the output of the fixture's setup before each call, so that stdout holds only the command's own output."""
import json

import pytest
from test_256_rollback import PR_URL, REASON, SET_BY, world  # noqa: F401  (fixtures)
from test_gitops import gh, gitops_repo  # noqa: F401  (fixtures)

import pinhistory


def run(w, *argv, **kw):
    w.capsys.readouterr()
    return w.rollback(*argv, **kw)


def test_dry_run_json_has_the_contract_keys(world):
    code, out, err = run(world, "todo-api", "--env", "staging", "--dry-run", "--json")
    assert code == 0, out + err
    doc = json.loads(out)
    row = doc["rollbacks"][0]
    assert doc["environment"] == "staging" and doc["confirm_needed"] is False and doc["warnings"] == [] and doc["reason"] is None
    assert (row["current"], row["previous"], row["digest_check"]) == ("1.2.0", "1.1.0", None)
    assert row["set_by"]["pr"] == SET_BY["number"] and len(row["set_by"]["commit"]) == 40
    assert "pr" not in doc


def test_a_real_run_json_carries_the_pr_url_and_the_undo_line(world):
    code, out, err = run(world, "todo-api", "--env", "staging", "--reason", REASON, "--json")
    assert code == 0, out + err
    doc = json.loads(out)
    assert doc["pr"] == PR_URL
    assert doc["undo"] == ["cplat instance rollback todo-api --env staging --to 1.2.0"]


def test_prod_json_digest_check_and_confirmation(world):
    code, out, err = run(world, "todo-api", "--env", "prod", "--dry-run", "--json")
    assert code == 0, out + err
    doc = json.loads(out)
    assert doc["confirm_needed"] is True and doc["rollbacks"][0]["digest_check"].startswith("not applied: 1.1.0 ran in prod from ")


def test_prod_without_confirm_json_exits_1_and_keeps_stdout_json(world):
    code, out, err = run(world, "todo-api", "--env", "prod", "--reason", REASON, "--json")
    assert code == 1
    assert json.loads(out)["confirm_needed"] is True
    assert "ABOUT TO ROLL BACK PRODUCTION: todo-api 1.2.0 → 1.1.0; re-run with --confirm prod" in err
    world.untouched()


def test_the_set_by_falls_back_to_the_number_in_the_subject_then_to_the_commit(monkeypatch):
    import rollback
    monkeypatch.setattr(rollback, "gh", lambda args: "[]")
    change = pinhistory.PinChange("a" * 40, "2026-12-01", "1.2.0", "1.1.0", "chore: pin (#7)", False)
    assert rollback._set_by("acme/x", change)["pr"] == 7
    plain = pinhistory.PinChange("b" * 40, "2026-12-01", "1.2.0", "1.1.0", "pin it", False)
    assert rollback._set_by("acme/x", plain) == {"pr": None, "title": "pin it", "commit": "b" * 40}


def test_the_database_warning_is_in_the_json(world):
    from test_256_rollback import use_database
    use_database(world)
    code, out, err = run(world, "todo-api", "--env", "staging", "--dry-run", "--json")
    assert code == 0, out + err
    assert json.loads(out)["warnings"][0].startswith("WARNING: todo-api uses orders-db: ")


def test_to_a_version_with_a_v_that_the_history_lacks_is_refused_as_written(world):
    code, out, err = run(world, "todo-api", "--env", "staging", "--to", "v9.9.9", "--dry-run")
    assert code == 1 and "--to v9.9.9: staging never ran v9.9.9 of todo-api" in err


def test_to_the_current_version_is_refused(world):
    code, out, err = run(world, "todo-api", "--env", "staging", "--to", "1.2.0", "--dry-run")
    assert code == 1 and "already runs 1.2.0" in err


def test_an_unknown_component_is_refused_before_anything_else(world):
    code, out, err = run(world, "nope", "--env", "staging", "--dry-run")
    assert code == 1 and "nope is not a component of" in err


def test_an_unknown_environment_is_refused(world):
    code, out, err = run(world, "todo-api", "--env", "qa", "--dry-run")
    assert code == 1 and "unknown environment 'qa'" in err


@pytest.mark.parametrize("argv", [["--env", "staging"], ["--env", "prod", "--confirm", "prod"]])
def test_the_reason_gate_runs_after_the_history_checks(world, argv):
    code, out, err = run(world, "todo-api", "--to", "0.9.9", "--reason", "x", *argv)
    assert code == 1 and "never ran 0.9.9" in err
