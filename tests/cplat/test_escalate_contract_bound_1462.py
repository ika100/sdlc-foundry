"""#1462: a unit escalated two questions (fix a broken poll in a frozen acceptance test; loosen AC-002.3's 5.0 s bound to
6.0 s) and the system ship resumed with both suggested answers, though the bound came from the system contract. A suggested
answer that loosens a bound of an acceptance test is a contract change: `ship escalate` refuses it as the suggestion, and
the system ship never resumes with it nor recommends it."""
import pytest

import ship
from test_186_system_ship import api_and_worker, next_json, w  # noqa: F401  (fixtures)
from test_ship import repo  # noqa: F401  (fixture)

LOOSENING = [
    "test_ac_002_3 failed once at 5.05 s against its 5.0 s limit. Loosen the limit? (suggested: 6 s)",
    "AC-002.3 is flaky (suggested: loosen the test's timing bound from 5.0 to 6.0 s)",
    "Raise the timeout the acceptance test asserts? (suggested: yes)",
]
DECIDING = [
    "Fix the AC-002.4 poll? (suggested: call pg_stat_clear_snapshot() before each poll, assertions unchanged)",
    "test_ac_002_3 misses its 5.0 s limit. Loosen it? (suggested: no, fix the code with a 2 s statement timeout; "
    "alternatives: 6 s (changes the contract: spec amend))",
    "Which store? (suggested: redis)",
    "Raise the pool timeout? (suggested: 3 s)",
]


@pytest.mark.parametrize("q", LOOSENING)
def test_a_loosened_bound_as_the_suggested_answer_is_refused_1462(repo, capsys, q):  # noqa: F811
    assert ship.main(["--repo", str(repo), "start", "7"]) == 0
    capsys.readouterr()
    assert ship.main(["--repo", str(repo), "escalate", "AC-002.3 red", "--cause", "decision", "--question", q]) == 2
    err = capsys.readouterr().err
    assert "contract" in err and "assertions unchanged" in err
    assert not ship.load_state(repo).get("escalated")


@pytest.mark.parametrize("q", DECIDING)
def test_a_suggestion_that_keeps_the_bound_is_recorded_1462(repo, q):  # noqa: F811
    assert ship.main(["--repo", str(repo), "start", "7"]) == 0
    assert ship.main(["--repo", str(repo), "escalate", "needs the user", "--cause", "decision", "--question", q]) == 0
    assert ship.load_state(repo)["escalated"] == "needs the user"


@pytest.mark.parametrize("env", [{}, {"CPLAT_HEADLESS": "1"}])
def test_the_system_ship_never_resumes_with_a_loosened_bound_1462(w, monkeypatch, env):  # noqa: F811
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    api_and_worker(w, questions=[{"text": "Fix the AC-002.4 poll?", "suggested": "pg_stat_clear_snapshot() before each poll"},
                                 {"text": "test_ac_002_3 failed at 5.05 s; loosen its 5.0 s limit?", "suggested": "6 s"}])
    ans = next_json(w)["answer"]
    assert ans["do"] == ("hold" if env else "ask")
    loosened = ans["questions"][1]
    assert loosened["suggested"] is None and loosened["contract_change"] == "6 s"
    assert ans["questions"][0]["suggested"]                       # the mechanics fix stays suggested


def test_the_text_form_names_the_contract_change_1462(w):  # noqa: F811
    api_and_worker(w, questions=[{"text": "Loosen the AC-002.3 bound?", "suggested": "6 s"}])
    out = w.app("next").out
    assert "changes the contract" in out and "suggested: 6 s" not in out
